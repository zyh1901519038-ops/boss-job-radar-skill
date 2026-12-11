"""反自动化环境加固与持久化浏览器启动器。

核心策略：
1. 优先使用 patchright 取代原生 playwright，降低 CDP 自动化特征暴露；
2. 优先复用本机已安装的 Chrome / Edge + 持久化 profile，保留真实登录态；
3. 补齐 locale / timezone / color-scheme；
4. 默认直连（可通过 BOSS_DIRECT / BOSS_PROXY 调整），避免共享系统代理出口污染；
5. 提供首页预热、贝塞尔鼠标轨迹、随机停顿与风控冷却机制。
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from playwright.async_api import Page

BOSS_HOME = "https://www.zhipin.com/"

SECURITY_PATH_HINTS = (
    "/web/passport/zp/security",
    "/security.html",
    "/security/",
    "/captcha",
    "/verify",
    "/web/user/",
)

CHROME_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-infobars",
    "--start-maximized",
]


def _truthy(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _num(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def ensure_temp_dir(data_dir: Path) -> Path:
    """将浏览器临时目录重定向至 <data_dir>/.tmp，规避 Windows 系统 Temp 权限限制。"""
    tmp_dir = data_dir / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = str(tmp_dir)
    os.environ["TMP"] = str(tmp_dir)
    return tmp_dir


def playwright_factory():
    """优先返回 patchright 的 async_playwright 工厂，未安装时回退原生 playwright。"""
    try:
        from patchright.async_api import async_playwright  # type: ignore[import-not-found]

        return async_playwright, "patchright"
    except ImportError:
        from playwright.async_api import async_playwright

        return async_playwright, "playwright"


def proxy_payload() -> dict[str, str] | None:
    """解析 BOSS_PROXY（如 http://user:pass@host:port 或 socks5://host:port）。"""
    raw = os.getenv("BOSS_PROXY", "").strip()
    if not raw:
        return None
    session = os.getenv("BOSS_PROXY_SESSION", "").strip()
    if session:
        raw = raw.replace("{session}", session)
    parts = urlsplit(raw if "://" in raw else f"http://{raw}")
    if not parts.hostname:
        return None
    server = f"{parts.scheme}://{parts.hostname}"
    if parts.port:
        server = f"{server}:{parts.port}"
    payload = {"server": server}
    if parts.username:
        payload["username"] = parts.username
    if parts.password:
        payload["password"] = parts.password
    return payload


def launch_options() -> dict[str, Any]:
    """统一构造 launch_persistent_context 参数。"""
    options: dict[str, Any] = {
        "headless": _truthy("BOSS_HEADLESS", False),
        "no_viewport": True,
        "locale": os.getenv("BOSS_LOCALE", "zh-CN"),
        "timezone_id": os.getenv("BOSS_TIMEZONE", "Asia/Shanghai"),
        "color_scheme": "light",
        "java_script_enabled": True,
        "args": list(CHROME_ARGS),
    }
    proxy = proxy_payload()
    if proxy is not None:
        options["proxy"] = proxy
    elif _truthy("BOSS_DIRECT", True):
        # 默认直连，绕开本地系统代理的共享出口，避免 IP 信誉被污染。
        options["args"] = [*options["args"], "--no-proxy-server"]
    return options


def warmup_enabled() -> bool:
    return _truthy("BOSS_WARMUP", True)


_SANDBOX_OK: bool | None = None


def sandbox_candidates() -> list[bool]:
    return [_SANDBOX_OK] if _SANDBOX_OK is not None else [True, False]


def remember_sandbox(ok: bool) -> None:
    global _SANDBOX_OK
    _SANDBOX_OK = ok


async def launch_persistent(
    playwright: Any,
    profile_dir: Path,
    *,
    channel: str | None = "chrome",
    **extra: Any,
) -> Any:
    """统一启动持久化上下文，支持沙箱不可用时自动降级。"""
    profile_dir = Path(profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    base = launch_options()
    base.update(extra)
    if channel:
        base["channel"] = channel
    last_error: Exception | None = None
    for sandbox in sandbox_candidates():
        try:
            context = await playwright.chromium.launch_persistent_context(
                profile_dir, chromium_sandbox=sandbox, **base
            )
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
        remember_sandbox(sandbox)
        return context
    raise last_error or RuntimeError("浏览器启动失败。")


def windows_browser_executables() -> list[Path]:
    """探测 Windows 常见 Chrome / Edge 安装路径，优先复用本机浏览器。"""
    if os.name != "nt":
        return []
    candidates: list[Path] = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(
            Path(local_app_data) / "Google" / "Chrome" / "Application" / "chrome.exe"
        )
    candidates.extend(
        [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ]
    )
    return [p for p in candidates if p.exists()]


async def launch_browser_context(playwright: Any, profile: Path) -> Any:
    """真 Chrome 优先，逐级降级至 Edge 与内置 Chromium。"""
    last_error: Exception | None = None
    attempts: list[tuple[str, dict[str, object]]] = [
        ("chrome", {"channel": "chrome"}),
        ("msedge", {"channel": "msedge"}),
        *[
            (
                "edge_exe" if "edge" in exe.name.lower() else "chrome_exe",
                {"channel": None, "executable_path": str(exe)},
            )
            for exe in windows_browser_executables()
        ],
        ("chromium", {"channel": None}),
    ]
    for subdir, extra in attempts:
        try:
            return await launch_persistent(playwright, profile / subdir, **extra)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise last_error or RuntimeError("未找到可用的 Chrome / Edge / Chromium 浏览器。")


def describe_environment(engine: str) -> str:
    proxy = proxy_payload()
    if proxy is not None:
        hop = "自定义代理 " + proxy["server"]
    elif _truthy("BOSS_DIRECT", True):
        hop = "直连（已禁用系统代理）"
    else:
        hop = "跟随系统代理"
    warm = "开" if warmup_enabled() else "关"
    headless = "无头" if _truthy("BOSS_HEADLESS", False) else "可见窗口"
    return f"引擎={engine} · 出口={hop} · 预热={warm} · 模式={headless}"


async def dwell(lo: float = 0.6, hi: float = 1.8) -> None:
    await asyncio.sleep(random.uniform(lo, hi))


async def _window_size(page: Page) -> tuple[int, int]:
    try:
        size = await page.evaluate("() => ({ w: window.innerWidth, h: window.innerHeight })")
    except Exception:  # noqa: BLE001
        return 1440, 900
    width = int(size["w"]) if isinstance(size, dict) else 0
    height = int(size["h"]) if isinstance(size, dict) else 0
    if width > 320 and height > 240:
        return width, height
    return 1440, 900


async def drift_mouse(page: Page, moves: int = 2) -> None:
    """二次贝塞尔鼠标轨迹，避免瞬移特征。"""
    width, height = await _window_size(page)
    for _ in range(max(moves, 1)):
        x1 = random.randint(60, width - 60)
        y1 = random.randint(60, height - 60)
        x2 = random.randint(60, width - 60)
        y2 = random.randint(60, height - 60)
        cx = (x1 + x2) / 2 + random.uniform(-120, 120)
        cy = (y1 + y2) / 2 + random.uniform(-90, 90)
        steps = random.randint(18, 32)
        for index in range(steps + 1):
            t = index / steps
            x = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t * t * x2
            y = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t * t * y2
            await page.mouse.move(x, y)
            await asyncio.sleep(random.uniform(0.008, 0.024))
        await dwell(0.12, 0.45)


async def scroll(page: Page, times: int = 2) -> None:
    for _ in range(max(times, 0)):
        await page.mouse.wheel(0, random.randint(240, 780))
        await dwell(0.3, 1.0)


async def warmup(page: Page, home: str = BOSS_HOME) -> bool:
    """先访问首页建立正常 referer 与 cookie，再进入深链搜索页。"""
    try:
        await page.goto(home, wait_until="domcontentloaded", timeout=25000)
    except Exception:  # noqa: BLE001
        return False
    await dwell(1.2, 2.6)
    await drift_mouse(page, moves=random.randint(1, 2))
    await scroll(page, times=random.randint(1, 2))
    await dwell(0.8, 1.9)
    return True


async def before_read(page: Page) -> None:
    """读取列表前轻微滚动，降低瞬时整屏抓取特征。"""
    await drift_mouse(page, moves=1)
    await scroll(page, times=random.randint(1, 2))
    await dwell(0.4, 1.2)


def security_hit(url: str) -> bool:
    parts = urlsplit(url)
    path = parts.path.lower()
    query = parts.query.lower()
    if "_security_check=" in query:
        return True
    return any(hint in path for hint in SECURITY_PATH_HINTS)


_COOLDOWN_FILE = ".risk-cooldown.json"


def cooldown_seconds() -> int:
    return int(_num("BOSS_COOLDOWN_SECONDS", 1800))


def cooldown_remaining(profile: Path) -> int:
    """命中安全验证后强制冷却，避免同 IP 连续重试加重风控。"""
    path = profile.parent / _COOLDOWN_FILE
    try:
        until = float(json.loads(path.read_text(encoding="utf-8")).get("until", 0))
    except (OSError, ValueError, TypeError):
        return 0
    return max(0, int(until - time.time()))


def mark_cooldown(profile: Path) -> int:
    seconds = cooldown_seconds()
    path = profile.parent / _COOLDOWN_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"until": time.time() + seconds, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass
    return seconds


def clear_cooldown(profile: Path) -> None:
    (profile.parent / _COOLDOWN_FILE).unlink(missing_ok=True)
