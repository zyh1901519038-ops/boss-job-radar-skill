"""BOSS 直聘搜索接口直连采集、会话缓存（.session.json）、登录引导与健康检查。

核心原理：
1. 页面 /web/geek/jobs 在未完善简历时常跳转引导页，但数据接口
   /wapi/zpgeek/search/joblist.json 在登录态有效时可直接返回结构化 zpData.jobList；
2. 首次或缓存过期时打开持久化浏览器访问首页提取 UA + cookies，写入 .session.json，
   默认 15 分钟（BOSS_SESSION_TTL=900）内纯 httpx 复用，不反复弹浏览器；
3. 接口报错时抛 ApiError，由 collector 决定是否回退浏览器采集路径。
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx

try:
    from .city_codes import NATIONWIDE_CITY_CODE, resolve_job_url
    from .cleaner import RawJob
    from .stealth import ensure_temp_dir, launch_browser_context, playwright_factory
    from .storage import now_text
except ImportError:
    from city_codes import NATIONWIDE_CITY_CODE, resolve_job_url
    from cleaner import RawJob
    from stealth import ensure_temp_dir, launch_browser_context, playwright_factory
    from storage import now_text

API_HOST = "https://www.zhipin.com"
JOBLIST_API = f"{API_HOST}/wapi/zpgeek/search/joblist.json"
HOME_URL = f"{API_HOST}/"
LOGIN_URL = f"{API_HOST}/web/user/?ka=header-login"
SESSION_FILE = ".session.json"
PAGE_SIZE = 30

PROBE_PARAMS: dict[str, str] = {"city": NATIONWIDE_CITY_CODE, "query": "运营"}
PROBE_JS = """
async (url) => {
  try {
    const res = await fetch(url, { credentials: 'include' });
    const data = await res.json();
    return {
      status: res.status,
      code: data.code,
      count: ((data.zpData || {}).jobList || []).length
    };
  } catch (e) {
    return { error: String(e) };
  }
}
"""

SessionStage = Literal["cached", "refreshed", "expired", "skipped"]


class ApiError(Exception):
    """接口层失败：会话失效、被拦或返回异常结构。"""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Session:
    user_agent: str
    cookies: dict[str, str]
    captured_at: float

    def fresh(self, ttl: float) -> bool:
        return bool(self.user_agent) and bool(self.cookies) and time.time() - self.captured_at < ttl


@dataclass(frozen=True)
class SessionStatus:
    checked_at: str
    ok: bool
    stage: SessionStage
    code: int | None = None
    message: str = ""


def _session_path(profile: Path) -> Path:
    return profile.parent / SESSION_FILE


def load_cached_session(profile: Path) -> Session | None:
    try:
        data = json.loads(_session_path(profile).read_text(encoding="utf-8"))
        return Session(
            user_agent=str(data["user_agent"]),
            cookies={str(k): str(v) for k, v in dict(data["cookies"]).items()},
            captured_at=float(data["captured_at"]),
        )
    except (OSError, KeyError, TypeError, ValueError):
        return None


def save_session(profile: Path, session: Session) -> None:
    path = _session_path(profile)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "user_agent": session.user_agent,
            "cookies": session.cookies,
            "captured_at": session.captured_at,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


async def capture_session(profile: Path) -> Session:
    """打开持久化浏览器首页提取 UA 与 cookies 后立刻关闭。"""
    ensure_temp_dir(profile.parent)
    factory, _engine = playwright_factory()
    profile.mkdir(parents=True, exist_ok=True)

    async with factory() as playwright:
        context = await launch_browser_context(playwright, profile)
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1800)
            user_agent = str(await page.evaluate("() => navigator.userAgent"))
            cookies = await context.cookies(API_HOST)
        finally:
            await context.close()

    jar = {str(c["name"]): str(c["value"]) for c in cookies if c.get("name")}
    if not jar:
        raise ApiError("未能从浏览器读取 cookie，可能未登录或浏览器启动失败。")
    session = Session(user_agent=user_agent, cookies=jar, captured_at=time.time())
    save_session(profile, session)
    return session


def session_ttl() -> float:
    try:
        return float(os.getenv("BOSS_SESSION_TTL", "900"))
    except ValueError:
        return 900.0


async def ensure_session(profile: Path, *, force: bool = False) -> Session:
    cached = None if force else load_cached_session(profile)
    if cached is not None and cached.fresh(session_ttl()):
        return cached
    return await capture_session(profile)


def request_headers(session: Session) -> dict[str, str]:
    return {
        "User-Agent": session.user_agent,
        "Referer": f"{API_HOST}/web/geek/jobs",
        "Accept": "application/json, text/plain, */*",
        "x-requested-with": "XMLHttpRequest",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }


async def search_jobs(
    params: dict[str, str],
    session: Session,
    *,
    limit: int,
    page_size: int = PAGE_SIZE,
) -> list[dict[str, Any]]:
    """分页拉取 joblist.json，最多返回 limit 条原始记录。"""
    collected: list[dict[str, Any]] = []
    page = 1
    async with httpx.AsyncClient(
        headers=request_headers(session),
        cookies=session.cookies,
        timeout=15,
        follow_redirects=False,
    ) as client:
        while len(collected) < limit:
            size = min(page_size, limit - len(collected))
            query = {**params, "scene": "1", "page": str(page), "pageSize": str(size)}
            response = await client.get(JOBLIST_API, params=query)
            if response.status_code != 200:
                raise ApiError(f"joblist 返回 HTTP {response.status_code}")
            try:
                data = response.json()
            except ValueError as exc:
                raise ApiError("joblist 返回非 JSON，可能被风控拦截。") from exc
            code = data.get("code")
            if code != 0:
                message = str(data.get("message") or "").strip()
                raise ApiError(
                    f"joblist 业务码 {code}：{message or '未知错误'}",
                    code=int(code) if isinstance(code, int) else None,
                )
            payload = data.get("zpData") or {}
            batch = payload.get("jobList") or []
            if not batch:
                break
            collected.extend(batch)
            if not payload.get("hasMore") or len(batch) < size:
                break
            page += 1
            await asyncio.sleep(random.uniform(0.3, 0.9))
    return collected[:limit]


async def probe_session(profile: Path, *, allow_refresh: bool = True) -> SessionStatus:
    """探测当前登录态是否有效。

    - 优先复用 .session.json 直连探测，零浏览器开销；
    - 缓存不可用且 allow_refresh=True 时，开一次首页刷新会话再探测；
    - 返回 SessionStatus（stage: cached / refreshed / expired / skipped）。
    """
    checked_at = now_text()
    cached = load_cached_session(profile)
    if cached is not None:
        try:
            await search_jobs(PROBE_PARAMS, cached, limit=1, page_size=1)
        except ApiError:
            pass
        except Exception:  # noqa: BLE001
            return SessionStatus(
                checked_at=checked_at,
                ok=True,
                stage="skipped",
                message="网络异常，本轮登录态探测跳过。",
            )
        else:
            return SessionStatus(
                checked_at=checked_at,
                ok=True,
                stage="cached",
                message="登录态有效（复用本地缓存会话）。",
            )

    if not allow_refresh:
        return SessionStatus(
            checked_at=checked_at,
            ok=False,
            stage="skipped",
            message="未找到可用的本地会话缓存（已跳过浏览器刷新）。",
        )

    try:
        session = await capture_session(profile)
    except ApiError as exc:
        return SessionStatus(
            checked_at=checked_at,
            ok=False,
            stage="expired",
            code=exc.code,
            message=f"无法建立会话：{exc}",
        )
    except Exception as exc:  # noqa: BLE001
        return SessionStatus(
            checked_at=checked_at,
            ok=False,
            stage="expired",
            message=f"浏览器启动失败：{exc}",
        )

    try:
        await search_jobs(PROBE_PARAMS, session, limit=1, page_size=1)
    except ApiError as exc:
        suffix = f"（业务码 {exc.code}）" if exc.code is not None else ""
        return SessionStatus(
            checked_at=checked_at,
            ok=False,
            stage="expired",
            code=exc.code,
            message=f"BOSS 登录态已失效{suffix}，请运行 login 命令重新扫码登录。",
        )
    return SessionStatus(
        checked_at=checked_at,
        ok=True,
        stage="refreshed",
        message="登录态有效（已从本地浏览器刷新会话缓存）。",
    )


async def login_interactive(
    profile: Path,
    *,
    wait_seconds: float | None = None,
) -> tuple[bool, str]:
    """弹出持久化浏览器引导用户手动扫码登录，并验证写入 .session.json。"""
    ensure_temp_dir(profile.parent)
    timeout = (
        wait_seconds if wait_seconds is not None else float(os.getenv("BOSS_LOGIN_WAIT", "300"))
    )
    factory, engine = playwright_factory()
    probe_url = (
        f"/wapi/zpgeek/search/joblist.json?scene=1&query=Python&city={NATIONWIDE_CITY_CODE}"
        "&page=1&pageSize=1"
    )
    print(f"[login] 浏览器引擎={engine}，持久化目录={profile}", flush=True)

    async with factory() as playwright:
        context = await launch_browser_context(playwright, profile)
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.bring_to_front()
            await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
            print("\n请在弹出的浏览器窗口中手动扫码或手机号登录 BOSS 直聘。", flush=True)
            print("登录完成后脚本将自动验证接口并保存会话缓存（无需完成简历引导）。", flush=True)
            print(f"最多等待 {timeout:.0f} 秒……\n", flush=True)

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    result = await page.evaluate(PROBE_JS, probe_url)
                except Exception:  # noqa: BLE001
                    result = {}
                if isinstance(result, dict) and result.get("code") == 0:
                    user_agent = str(await page.evaluate("() => navigator.userAgent"))
                    cookies = await context.cookies(API_HOST)
                    jar = {str(c["name"]): str(c["value"]) for c in cookies if c.get("name")}
                    if jar:
                        save_session(
                            profile,
                            Session(user_agent=user_agent, cookies=jar, captured_at=time.time()),
                        )
                    return (
                        True,
                        f"登录态验证通过（示例返回 {result.get('count', 0)} 条），"
                        f"已写入 {_session_path(profile)}。",
                    )
                await asyncio.sleep(3)
            return False, "等待登录超时，未检测到有效登录态，请重新运行 login 命令。"
        finally:
            await context.close()


def _district(item: dict[str, Any]) -> str:
    area = str(item.get("areaDistrict") or "").strip()
    business = str(item.get("businessDistrict") or "").strip()
    if business and business != area:
        return f"{area}·{business}" if area else business
    return area


def _tags(item: dict[str, Any]) -> list[str]:
    skills = [str(s).strip() for s in item.get("skills") or [] if str(s).strip()]
    if skills:
        return skills[:10]
    return [str(t).strip() for t in item.get("jobLabels") or [] if str(t).strip()][:10]


def _detail_url(item: dict[str, Any], title: str, city: str) -> str:
    job_id = str(item.get("encryptJobId") or "").strip()
    security_id = str(item.get("securityId") or "").strip()
    if job_id:
        suffix = f"?securityId={security_id}" if security_id else ""
        return f"{API_HOST}/job_detail/{job_id}.html{suffix}"
    return resolve_job_url("", title, city)


def to_raw_job(item: dict[str, Any], default_city: str) -> RawJob:
    title = str(item.get("jobName") or "").strip()
    company = str(item.get("brandName") or "").strip()
    city = str(item.get("cityName") or default_city).strip()
    return RawJob(
        title=title,
        company=company,
        city=city,
        district=_district(item),
        raw_salary=str(item.get("salaryDesc") or "").strip(),
        active_status="在线" if item.get("bossOnline") else "",
        experience=str(item.get("jobExperience") or "").strip(),
        education=str(item.get("jobDegree") or "").strip(),
        company_scale=str(item.get("brandScaleName") or "").strip(),
        raw_tags=_tags(item),
        source_url=_detail_url(item, title, city),
    )
