"""BOSS 直聘岗位雷达统一 CLI 入口。

支持直接运行，无需手动设置 PYTHONPATH：
    python skills/boss-job-radar/scripts/boss_radar.py collect --demo
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

try:
    from . import boss_api, collector
    from .city_codes import resolve_city, search_cities
    from .cleaner import JobRecord, clean_jobs, format_salary_display
    from .collector import CollectConfig, CollectionError, VerificationRequired
    from .storage import Storage
except ImportError:
    import boss_api
    import collector
    from city_codes import resolve_city, search_cities
    from cleaner import JobRecord, clean_jobs, format_salary_display
    from collector import CollectConfig, CollectionError, VerificationRequired
    from storage import Storage


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def resolve_data_dir(cli_value: str | None = None) -> Path:
    """解析数据目录：--data-dir > BOSS_SKILL_DATA_DIR > ~/.boss-job-radar-skill。"""
    raw = (cli_value or os.getenv("BOSS_SKILL_DATA_DIR", "")).strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return (Path.home() / ".boss-job-radar-skill").resolve()


def _escape_md(value: str) -> str:
    return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def render_markdown(
    jobs: list[JobRecord],
    *,
    title: str = "BOSS 直聘岗位雷达清单",
    summary: str = "",
) -> str:
    lines: list[str] = [f"## {title}"]
    if summary:
        lines.append("")
        lines.append(summary)
    lines.append("")
    if not jobs:
        lines.append("暂无符合条件的岗位记录。")
        return "\n".join(lines)

    lines.append(
        "| 新增标记 | 岗位名称 | 公司与区域 | 薪资（12 薪标准 / 原始） | 经验 / 学历 | "
        "HR 活跃度 / 首次发现 | 核心技能 |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for job in jobs:
        badge = "🆕 今日新增" if job.is_new_today else "历史"
        title_cell = f"[{_escape_md(job.title)}]({job.source_url})"
        area = f"{job.city}·{job.district}" if job.district else job.city
        company_cell = _escape_md(f"{job.company}（{area}）")
        salary_cell = _escape_md(format_salary_display(job))
        req_parts = [p for p in (job.experience, job.education) if p]
        req_cell = _escape_md(" / ".join(req_parts) or "不限")
        seen_date = job.first_seen_at[:16]
        active_part = job.active_status or "未知"
        hr_cell = _escape_md(f"{active_part} / {seen_date}")
        skills_cell = _escape_md(" / ".join(job.ai_skills))
        lines.append(
            f"| {badge} | {title_cell} | {company_cell} | {salary_cell} | "
            f"{req_cell} | {hr_cell} | {skills_cell} |"
        )
    return "\n".join(lines)


def render_json(jobs: list[JobRecord], *, meta: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "total": len(jobs),
        "items": [job.model_dump() for job in jobs],
    }
    if meta:
        payload["meta"] = meta
    return json.dumps(payload, ensure_ascii=False, indent=2)


def render_csv(jobs: list[JobRecord]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "今日新增",
            "岗位名称",
            "公司",
            "城市",
            "区域",
            "原始薪资",
            "标准月薪下限(K)",
            "标准月薪上限(K)",
            "薪资说明",
            "经验",
            "学历",
            "公司规模",
            "HR活跃度",
            "核心技能",
            "摘要",
            "清洗模式",
            "首次发现时间",
            "最近更新",
            "岗位链接",
        ]
    )
    for job in jobs:
        writer.writerow(
            [
                "是" if job.is_new_today else "否",
                job.title,
                job.company,
                job.city,
                job.district,
                job.raw_salary,
                "" if job.salary_min_k is None else f"{job.salary_min_k:.1f}",
                "" if job.salary_max_k is None else f"{job.salary_max_k:.1f}",
                job.salary_note,
                job.experience,
                job.education,
                job.company_scale,
                job.active_status,
                " / ".join(job.ai_skills),
                job.ai_summary,
                job.clean_mode,
                job.first_seen_at,
                job.last_seen_at,
                job.source_url,
            ]
        )
    return buffer.getvalue()


def _render(
    jobs: list[JobRecord],
    fmt: str,
    *,
    title: str,
    summary: str = "",
    meta: dict[str, Any] | None = None,
) -> str:
    if fmt == "json":
        return render_json(jobs, meta=meta)
    if fmt == "csv":
        return render_csv(jobs)
    return render_markdown(jobs, title=title, summary=summary)


def _emit(text: str, output_path: str | None = None) -> None:
    if output_path and output_path != "-":
        dest = Path(output_path).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        print(f"已写入文件：{dest}", file=sys.stderr)
    else:
        print(text)


async def _cmd_collect(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args.data_dir)
    profile = data_dir / "browser_profile"
    storage = Storage(data_dir / "jobs.db")
    storage.initialize()

    city_name, city_code, is_known = resolve_city(args.city)
    keyword = args.keyword.strip() or "AI 应用"
    limit = max(1, min(100, int(args.limit)))

    if args.demo:
        source = "demo"
        raw_jobs = collector.demo_jobs(city=city_name, keyword=keyword, limit=limit)
    else:
        source = "live"
        config = CollectConfig(city=city_name, keyword=keyword, limit=limit)
        try:
            raw_jobs = await collector.collect_live(
                config,
                profile,
                on_note=lambda msg: print(f"[采集] {msg}", file=sys.stderr, flush=True),
            )
        except (CollectionError, VerificationRequired) as exc:
            print(f"[错误] {exc}", file=sys.stderr)
            return 1

    cleaned = await clean_jobs(raw_jobs, source=source)
    pairs = [(job, raw.model_dump()) for job, raw in zip(cleaned, raw_jobs, strict=True)]
    new_count, updated_count = storage.upsert_jobs(pairs)
    records = storage.get_by_keys([job.job_key for job in cleaned])

    city_note = f"{city_name}（{city_code}）" if is_known else f"{city_name}（回退全国联合检索）"
    mode_label = "离线演示模式" if args.demo else "实时采集模式"
    summary = (
        f"- 检索条件：**{city_note}** · 关键词 **`{keyword}`** · {mode_label}\n"
        f"- 本轮结果：获取 **{len(records)}** 条"
        f"（新增 **{new_count}** 条，更新 **{updated_count}** 条）"
    )
    rendered = _render(
        records,
        args.format,
        title=f"BOSS 直聘岗位雷达（{city_name} · {keyword}）",
        summary=summary,
        meta={
            "city": city_name,
            "city_code": city_code,
            "keyword": keyword,
            "mode": source,
            "fetched": len(records),
            "new_count": new_count,
            "updated_count": updated_count,
            "data_dir": str(data_dir),
        },
    )
    _emit(rendered, args.output)
    return 0


async def _cmd_login(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args.data_dir)
    profile = data_dir / "browser_profile"
    ok, message = await boss_api.login_interactive(profile, wait_seconds=args.wait)
    stream = sys.stdout if ok else sys.stderr
    print(message, file=stream)
    return 0 if ok else 1


async def _cmd_check_session(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args.data_dir)
    profile = data_dir / "browser_profile"
    status = await boss_api.probe_session(profile, allow_refresh=not args.no_refresh)
    if args.format == "json":
        print(
            json.dumps(
                {
                    "checked_at": status.checked_at,
                    "ok": status.ok,
                    "stage": status.stage,
                    "code": status.code,
                    "message": status.message,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"[{status.stage}] {status.message}（检查时间：{status.checked_at}）")

    if status.stage in {"cached", "refreshed"}:
        return 0
    if status.stage == "skipped":
        return 2
    return 1


def _cmd_list(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args.data_dir)
    storage = Storage(data_dir / "jobs.db")
    storage.initialize()
    records = storage.query_jobs(
        city=args.city,
        keyword=args.keyword,
        only_new=args.only_new,
        min_salary=args.min_salary,
        max_salary=args.max_salary,
        skill=args.skill,
        sort=args.sort,
        limit=args.limit,
    )
    summary = f"- 本地历史库共 **{storage.count()}** 条，当前筛选命中 **{len(records)}** 条。"
    rendered = _render(
        records,
        args.format,
        title="BOSS 直聘历史岗位清单",
        summary=summary,
        meta={"total_in_db": storage.count(), "matched": len(records)},
    )
    _emit(rendered, getattr(args, "output", None))
    return 0


def _cmd_cities(args: argparse.Namespace) -> int:
    matches = search_cities(args.query or "")
    if args.format == "json":
        print(
            json.dumps(
                {
                    "total": len(matches),
                    "cities": [{"city": c, "code": code} for c, code in matches],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    lines = [f"内置城市编码列表（共 {len(matches)} 项）：", "", "| 城市 | 编码 |", "| --- | --- |"]
    for name, code in matches:
        lines.append(f"| {name} | `{code}` |")
    print("\n".join(lines))
    return 0


def _add_filter_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--city", default=None, help="按城市筛选（默认不限）")
    parser.add_argument("--keyword", default=None, help="按岗位/公司/标签关键词筛选")
    parser.add_argument("--only-new", action="store_true", help="仅查看今日首次发现的新增岗位")
    parser.add_argument("--min-salary", type=float, default=None, help="最低标准月薪下限（单位 K）")
    parser.add_argument("--max-salary", type=float, default=None, help="最高标准月薪下限（单位 K）")
    parser.add_argument("--skill", default=None, help="按核心技能标签筛选")
    parser.add_argument(
        "--sort",
        choices=("newest", "salary_desc", "salary_asc"),
        default="newest",
        help="排序方式：newest（默认）/ salary_desc / salary_asc",
    )
    parser.add_argument("--limit", type=int, default=None, help="最多输出条数")
    parser.add_argument("--data-dir", default=None, help="数据目录（默认 ~/.boss-job-radar-skill）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="boss_radar",
        description="BOSS 直聘岗位雷达 Agent Skill CLI：采集、清洗、历史去重与多格式输出。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_collect = subparsers.add_parser("collect", help="执行岗位采集、清洗、入库并输出结果")
    p_collect.add_argument("--city", default="全国", help="目标城市或区县（默认：全国）")
    p_collect.add_argument("--keyword", default="AI 应用", help="搜索关键词（默认：AI 应用）")
    p_collect.add_argument("--limit", type=int, default=30, help="采集上限，1-100（默认：30）")
    p_collect.add_argument(
        "--format",
        choices=("markdown", "json", "csv"),
        default="markdown",
        help="输出格式：markdown（默认）/ json / csv",
    )
    p_collect.add_argument("--demo", action="store_true", help="使用内置 6 条脱敏演示样本离线运行")
    p_collect.add_argument("--output", default=None, help="可选：写入指定文件路径")
    p_collect.add_argument(
        "--data-dir", default=None, help="数据目录（默认 ~/.boss-job-radar-skill）"
    )

    p_login = subparsers.add_parser("login", help="打开持久化浏览器手动扫码登录 BOSS 直聘")
    p_login.add_argument("--wait", type=float, default=None, help="最长等待登录秒数（默认 300）")
    p_login.add_argument(
        "--data-dir", default=None, help="数据目录（默认 ~/.boss-job-radar-skill）"
    )

    p_check = subparsers.add_parser("check-session", help="检查当前 BOSS 登录态是否有效")
    p_check.add_argument(
        "--no-refresh",
        action="store_true",
        help="仅检查磁盘 .session.json 缓存，不启动浏览器刷新",
    )
    p_check.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式：text（默认）/ json",
    )
    p_check.add_argument(
        "--data-dir", default=None, help="数据目录（默认 ~/.boss-job-radar-skill）"
    )

    p_list = subparsers.add_parser("list", help="查询并筛选本地历史 SQLite 岗位清单")
    _add_filter_args(p_list)
    p_list.add_argument(
        "--format",
        choices=("markdown", "json", "csv"),
        default="markdown",
        help="输出格式：markdown（默认）/ json / csv",
    )

    p_export = subparsers.add_parser("export", help="将本地历史岗位导出为 CSV / JSON / Markdown")
    _add_filter_args(p_export)
    p_export.add_argument(
        "--format",
        choices=("csv", "json", "markdown"),
        default="csv",
        help="导出格式：csv（默认）/ json / markdown",
    )
    p_export.add_argument("--output", default="-", help="输出文件路径（默认 - 输出到标准输出）")

    p_cities = subparsers.add_parser("cities", help="查询内置全国 122 城 BOSS 编码列表")
    p_cities.add_argument("--query", default="", help="按城市名或编码子串过滤")
    p_cities.add_argument(
        "--format",
        choices=("table", "json"),
        default="table",
        help="输出格式：table（默认）/ json",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "collect":
        return asyncio.run(_cmd_collect(args))
    if args.command == "login":
        return asyncio.run(_cmd_login(args))
    if args.command == "check-session":
        return asyncio.run(_cmd_check_session(args))
    if args.command in {"list", "export"}:
        return _cmd_list(args)
    if args.command == "cities":
        return _cmd_cities(args)
    parser.error(f"未知子命令：{args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
