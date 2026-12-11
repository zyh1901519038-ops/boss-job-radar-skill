"""岗位采集器：接口直连优先 + 浏览器兜底（卡片优先判定 + 滚动分页 + 图标字体薪资解码）。"""

from __future__ import annotations

import asyncio
import os
import random
import re
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode, urlsplit

try:
    from . import boss_api
    from .city_codes import build_search_params, resolve_job_url
    from .cleaner import RawJob
    from .stealth import (
        before_read,
        clear_cooldown,
        cooldown_remaining,
        describe_environment,
        dwell,
        ensure_temp_dir,
        launch_browser_context,
        mark_cooldown,
        playwright_factory,
        security_hit,
        warmup,
        warmup_enabled,
    )
except ImportError:
    import boss_api
    from city_codes import build_search_params, resolve_job_url
    from cleaner import RawJob
    from stealth import (
        before_read,
        clear_cooldown,
        cooldown_remaining,
        describe_environment,
        dwell,
        ensure_temp_dir,
        launch_browser_context,
        mark_cooldown,
        playwright_factory,
        security_hit,
        warmup,
        warmup_enabled,
    )

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page

SEARCH_URL = "https://www.zhipin.com/web/geek/jobs"
CARDS = ".job-card-box, .job-card-wrapper"
CARD_TITLE = ("a.job-name", ".job-name")
CARD_COMPANY = (".boss-name", ".company-name")
CARD_SALARY = (".job-salary", ".salary")
CARD_AREA = (".job-area", ".company-location")

# BOSS 网页端常用私有区图标字体（U+E031 起连续 10 个码位映射数字 0-9）。
SALARY_DIGIT_BASE = int(os.getenv("BOSS_SALARY_DIGIT_BASE", "0xE031"), 0)
_VALID_SALARY_RE = re.compile(
    r"^(?P<low>\d+(?:\.\d+)?)(?:[KkWw万])?(?:[-~—–至](?P<high>\d+(?:\.\d+)?))?"
    r"(?:(?:[KkWw万]|元)(?:/[天日月时年])?|/[天日月时年])"
    r"(?:[·・x×*]?\d{1,2}薪)?$"
)

DEFAULT_BROWSER_TARGET = 30
MAX_SCROLL_ROUNDS = 4
SCROLL_WAIT_SECONDS = 0.8

LOGIN_PATH_HINTS = ("/web/geek/guide", "/web/user/", "/login", "/web/passport/")
SECURITY_PATH_HINTS = ("/security", "/captcha", "/verify")
VERIFY_SELECTORS = (
    "#nc_1_wrapper",
    ".nc-container",
    ".geetest_panel",
    ".captcha-wrapper",
    'iframe[src*="captcha"]',
    ".login-dialog .qrcode",
    ".login-register-content .qrcode",
)
LOGIN_MESSAGE = "需要登录：请在浏览器窗口中手动扫码登录 BOSS 直聘，登录后将自动继续。"
SECURITY_MESSAGE = "命中安全验证：请在浏览器窗口中手动完成验证，或稍后重试。"


@dataclass(frozen=True)
class CollectConfig:
    city: str = "全国"
    keyword: str = "AI 应用"
    limit: int = 30


class VerificationRequired(Exception):
    pass


class CollectionError(Exception):
    pass


async def detect_verification(page: Page) -> str | None:
    """区分安全验证、登录墙与验证码控件，返回明确的人工指引。"""
    parsed = urlsplit(page.url)
    path = parsed.path.lower()
    query = parsed.query.lower()
    if any(hint in path for hint in SECURITY_PATH_HINTS) or "_security_check=" in query:
        return SECURITY_MESSAGE
    if any(hint in path for hint in LOGIN_PATH_HINTS):
        return LOGIN_MESSAGE
    for selector in VERIFY_SELECTORS:
        if await page.locator(selector).first.is_visible():
            return SECURITY_MESSAGE
    for message in (
        "请完成安全验证",
        "请完成滑块验证",
        "请先登录后查看",
        "微信扫码",
        "扫码登录",
    ):
        if await page.get_by_text(message, exact=False).first.is_visible():
            return LOGIN_MESSAGE if "登录" in message or "扫码" in message else SECURITY_MESSAGE
    return None


async def cards_ready(page: Page) -> bool:
    """岗位卡片或空结果提示已渲染即判定页面可用，优先级高于弹窗探测。"""
    try:
        if await page.locator(CARDS).first.is_visible():
            return True
    except Exception:  # noqa: BLE001
        return False
    try:
        return await page.get_by_text("暂无相关职位", exact=False).first.is_visible()
    except Exception:  # noqa: BLE001
        return False


async def wait_for_results(
    page: Page,
    on_waiting: Callable[[str], None],
    on_resumed: Callable[[], None],
    *,
    verification_seconds: float = 120,
    loading_seconds: float = 15,
    interval: float = 1,
) -> None:
    loop = asyncio.get_running_loop()
    loading_deadline = loop.time() + loading_seconds
    verification_deadline = None
    while True:
        if await cards_ready(page):
            if verification_deadline is not None:
                on_resumed()
            return
        message = await detect_verification(page)
        now = loop.time()
        if message and verification_deadline is None:
            verification_deadline = now + verification_seconds
            on_waiting(message)
        if verification_deadline is not None and now >= verification_deadline:
            raise VerificationRequired("人工验证等待超时，已中止本轮浏览器采集。")
        if verification_deadline is None and now >= loading_deadline:
            raise CollectionError("职位列表未能加载，请检查网络连接或登录态。")
        deadline = verification_deadline if verification_deadline is not None else loading_deadline
        await asyncio.sleep(min(interval, max(0, deadline - now)))


async def _text(card: Locator, selector: str) -> str:
    element = card.locator(selector).first
    return (await element.inner_text(timeout=2000)).strip() if await element.count() else ""


async def _first_text(card: Locator, selectors: tuple[str, ...]) -> str:
    for selector in selectors:
        value = await _text(card, selector)
        if value:
            return value
    return ""


def decode_salary(text: str) -> str:
    """解码私有区图标字体薪资并做语法校验，异常乱码置空避免污染入库。"""
    digits = {SALARY_DIGIT_BASE + index: str(index) for index in range(10)}
    out: list[str] = []
    for char in text:
        code = ord(char)
        if code in digits:
            out.append(digits[code])
            continue
        if 0xE000 <= code <= 0xF8FF:
            continue
        out.append(char)
    decoded = "".join(out).strip()
    if not decoded:
        return ""
    compact = re.sub(r"\s+", "", decoded)
    if re.fullmatch(r"(?:薪资)?面议", compact):
        return decoded
    match = _VALID_SALARY_RE.fullmatch(compact)
    if not match:
        return ""
    if match.group("high") and float(match.group("low")) > float(match.group("high")):
        return ""
    return decoded


async def load_more_cards(
    page: Page,
    target: int,
    *,
    max_scrolls: int = MAX_SCROLL_ROUNDS,
    wait_seconds: float = SCROLL_WAIT_SECONDS,
) -> int:
    """温和向下滚动列表以触发分页加载，连续无新增时提前停止。"""
    cards = page.locator(CARDS)
    current = await cards.count()
    if target <= 0 or current == 0 or current >= target:
        return current
    for _ in range(max(max_scrolls, 0)):
        await page.mouse.wheel(0, random.randint(680, 1080))
        if wait_seconds > 0:
            await asyncio.sleep(wait_seconds)
        next_count = await cards.count()
        if next_count <= current:
            break
        current = next_count
        if current >= target:
            break
    return current


async def read_cards(page: Page, config: CollectConfig) -> list[RawJob]:
    target = min(DEFAULT_BROWSER_TARGET, config.limit)
    await load_more_cards(page, target)
    jobs: list[RawJob] = []
    cards = page.locator(CARDS)
    for index in range(min(await cards.count(), config.limit)):
        card = cards.nth(index)
        title = await _first_text(card, CARD_TITLE)
        company = await _first_text(card, CARD_COMPANY)
        if not title or not company:
            continue
        location = await _first_text(card, CARD_AREA)
        if config.city == "全国" and location:
            parts = [
                part.strip() for part in re.split(r"[·•\-]", location, maxsplit=1) if part.strip()
            ]
            job_city = parts[0] if parts else config.city
            district = parts[1] if len(parts) > 1 else ""
        else:
            job_city = config.city or location
            district = location.removeprefix(config.city).lstrip("·•- ")
        link = card.locator('a[href*="/job_detail/"]').first
        if not await link.count():
            link = card.locator("a.job-name, a.job-card-left").first
        href = await link.get_attribute("href", timeout=2000) if await link.count() else ""
        criteria = await card.locator(".job-info .tag-list li").all_inner_texts()
        tags = await card.locator(".job-card-footer .tag-list li").all_inner_texts()
        company_parts = await card.locator(".company-tag-list li").all_inner_texts()
        jobs.append(
            RawJob(
                title=title,
                company=company,
                city=job_city,
                district=district,
                raw_salary=decode_salary(await _first_text(card, CARD_SALARY)),
                active_status=await _text(card, ".boss-active-time, .active-time"),
                experience=criteria[0] if criteria else "",
                education=criteria[1] if len(criteria) > 1 else "",
                company_scale=company_parts[-1] if company_parts else "",
                raw_tags=tags,
                source_url=resolve_job_url(href or "", title, job_city),
            )
        )
    if not jobs and await cards.count():
        raise CollectionError("未能识别职位卡片，请检查页面 DOM 结构。")
    return jobs


async def _collect_via_api(
    config: CollectConfig,
    profile: Path,
    note: Callable[[str], None],
) -> list[RawJob] | None:
    try:
        session = await boss_api.ensure_session(profile)
        items = await boss_api.search_jobs(
            build_search_params(config.city, config.keyword),
            session,
            limit=config.limit,
        )
    except boss_api.ApiError as exc:
        note(f"接口直连失败（{exc}），准备回退浏览器采集。")
        return None
    except Exception as exc:  # noqa: BLE001
        note(f"接口直连异常（{exc}），准备回退浏览器采集。")
        return None
    jobs = [boss_api.to_raw_job(item, config.city) for item in items]
    jobs = [job for job in jobs if job.title and job.company]
    if not jobs:
        note("接口未返回可用岗位，准备回退浏览器采集。")
        return None
    note(f"接口直连成功，获取 {len(jobs)} 条原始岗位。")
    return jobs


async def collect_live(
    config: CollectConfig,
    profile: Path,
    *,
    on_waiting: Callable[[str], None] | None = None,
    on_resumed: Callable[[], None] | None = None,
    on_note: Callable[[str], None] | None = None,
) -> list[RawJob]:
    def note(message: str) -> None:
        if on_note is not None:
            on_note(message)

    waiting_cb = on_waiting or (lambda msg: note(f"等待人工操作：{msg}"))
    resumed_cb = on_resumed or (lambda: note("人工验证已通过，继续采集。"))

    remaining = cooldown_remaining(profile)
    if remaining > 0:
        raise CollectionError(
            f"风控冷却中，还需 {remaining // 60} 分 {remaining % 60} 秒。"
            "请等待冷却结束或更换出口网络后再试。"
        )

    source = os.getenv("BOSS_SOURCE", "auto").strip().lower()
    if source in {"auto", "api"}:
        jobs = await _collect_via_api(config, profile, note)
        if jobs is not None:
            return jobs
        if source == "api":
            raise CollectionError("接口直连失败，且 BOSS_SOURCE=api 已禁用浏览器回退。")

    factory, engine = playwright_factory()
    note(f"启动浏览器兜底路径：{describe_environment(engine)}")

    query = urlencode(build_search_params(config.city, config.keyword))
    ensure_temp_dir(profile.parent)
    try:
        async with factory() as playwright:
            context = await launch_browser_context(playwright, profile)
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await page.bring_to_front()
                if warmup_enabled():
                    await warmup(page)
                await dwell()
                await page.goto(
                    f"{SEARCH_URL}?{query}", wait_until="domcontentloaded", timeout=30000
                )
                challenged = security_hit(page.url)
                if challenged:
                    seconds = mark_cooldown(profile)
                    note(f"命中安全验证，进入 {seconds} 秒冷却；人工验证通过后自动解除。")
                await wait_for_results(
                    page,
                    waiting_cb,
                    resumed_cb,
                    verification_seconds=float(os.getenv("BOSS_VERIFY_WAIT", "120")),
                )
                if challenged:
                    clear_cooldown(profile)
                await before_read(page)
                return await read_cards(page, config)
            finally:
                await context.close()
    except (CollectionError, VerificationRequired):
        raise
    except Exception as exc:
        traceback.print_exc()
        first_line = str(exc).strip().splitlines()[0][:180] if str(exc).strip() else ""
        detail = (
            f"浏览器采集失败（{first_line}），请检查本机 Chrome/Edge 浏览器与网络连接。"
            if first_line
            else "浏览器采集失败，请检查本机 Chrome/Edge 浏览器与网络连接。"
        )
        raise CollectionError(detail) from exc


def demo_jobs(city: str = "全国", keyword: str = "AI 应用", limit: int = 6) -> list[RawJob]:
    """内置 6 条完全脱敏的演示样本，便于零网络/零登录体验与离线 CI 测试。"""
    target_city = city.strip() or "全国"
    kw = keyword.strip() or "AI 应用"
    samples = [
        RawJob(
            title=f"高级 {kw}开发工程师",
            company="星云智算科技",
            city="上海" if target_city == "全国" else target_city,
            district="浦东新区·张江",
            raw_salary="28-45K·15薪",
            active_status="刚刚活跃",
            experience="3-5年",
            education="本科",
            company_scale="100-499人",
            raw_tags=["Python", "Agent", "RAG", "LLM"],
            source_url="https://www.zhipin.com/job_detail/demo0001.html",
        ),
        RawJob(
            title=f"{kw}产品经理（Agent 方向）",
            company="凌境未来信息",
            city="北京" if target_city == "全国" else target_city,
            district="海淀区·中关村",
            raw_salary="25-40K·14薪",
            active_status="在线",
            experience="3-5年",
            education="本科",
            company_scale="500-999人",
            raw_tags=["AI产品", "Prompt工程", "Workflow"],
            source_url="https://www.zhipin.com/job_detail/demo0002.html",
        ),
        RawJob(
            title="大模型应用架构师",
            company="云帆数科",
            city="深圳" if target_city == "全国" else target_city,
            district="南山区·科技园",
            raw_salary="42-60W/年",
            active_status="今日活跃",
            experience="5-10年",
            education="硕士",
            company_scale="1000-9999人",
            raw_tags=["LangGraph", "微服务", "分布式系统"],
            source_url="https://www.zhipin.com/job_detail/demo0003.html",
        ),
        RawJob(
            title=f"{kw}全栈工程师",
            company="极光协作软件",
            city="杭州" if target_city == "全国" else target_city,
            district="余杭区·未来科技城",
            raw_salary="20-32K",
            active_status="在线",
            experience="1-3年",
            education="本科",
            company_scale="100-499人",
            raw_tags=["TypeScript", "FastAPI", "React"],
            source_url="https://www.zhipin.com/job_detail/demo0004.html",
        ),
        RawJob(
            title="AI 评测与数据工程实习生",
            company="启明智能研究院",
            city="南京" if target_city == "全国" else target_city,
            district="建邺区·河西",
            raw_salary="300-400元/天",
            active_status="本周活跃",
            experience="在校/应届",
            education="硕士",
            company_scale="500-999人",
            raw_tags=["Python", "Eval", "数据分析"],
            source_url="https://www.zhipin.com/job_detail/demo0005.html",
        ),
        RawJob(
            title="企业级智能体解决方案专家",
            company="数联智造",
            city="苏州" if target_city == "全国" else target_city,
            district="工业园区·湖东",
            raw_salary="薪资面议",
            active_status="今日活跃",
            experience="5-10年",
            education="本科",
            company_scale="1000-9999人",
            raw_tags=["解决方案", "B端SaaS", "大模型落地"],
            source_url="https://www.zhipin.com/job_detail/demo0006.html",
        ),
    ]
    return samples[: max(1, limit)]
