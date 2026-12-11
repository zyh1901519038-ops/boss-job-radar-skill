"""boss-job-radar-skill 全面离线单元测试（不依赖外网与真实浏览器）。"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import boss_api
import boss_radar
import city_codes
import cleaner
import collector
import pytest
import stealth
from storage import Storage

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "boss-job-radar"
SKILL_MD = SKILL_DIR / "SKILL.md"
CLI_SCRIPT = SKILL_DIR / "scripts" / "boss_radar.py"


# ── 1. 城市编码与自定义区县回退 ──────────────────────────────────────────────


def test_city_codes_catalog_and_resolution():
    assert len(city_codes.CITY_CODES) == 122
    assert city_codes.CITY_CODES["全国"] == "100010000"
    assert city_codes.resolve_city("") == ("全国", "100010000", True)
    assert city_codes.resolve_city("北京市") == ("北京", "101010100", True)
    assert city_codes.resolve_city("昆山") == ("昆山", "100010000", False)

    known_params = city_codes.build_search_params("杭州", "AI 应用")
    assert known_params == {"city": "101210100", "query": "AI 应用"}

    fallback_params = city_codes.build_search_params("昆山", "AI 应用")
    assert fallback_params == {"city": "100010000", "query": "昆山 AI 应用"}

    # 关键词已包含自定义区县时不重复拼接
    dedup_params = city_codes.build_search_params("昆山", "昆山 自动化")
    assert dedup_params == {"city": "100010000", "query": "昆山 自动化"}

    matches = city_codes.search_cities("杭州")
    assert ("杭州", "101210100") in matches


def test_resolve_job_url_detail_and_fallback():
    detail = city_codes.resolve_job_url("/job_detail/abc123.html?securityId=xyz", "开发", "上海")
    assert detail == "https://www.zhipin.com/job_detail/abc123.html?securityId=xyz"

    fallback = city_codes.resolve_job_url("", "AI 工程师", "昆山")
    assert fallback.startswith("https://www.zhipin.com/web/geek/jobs?")
    assert "city=100010000" in fallback
    assert "%E6%98%86%E5%B1%B1" in fallback


# ── 2. 薪资 12 薪标准化与私有区图标字体解码 ────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected_min", "expected_max", "expected_months", "note_part"),
    [
        ("20-30K", 20.0, 30.0, 12, ""),
        ("24-36K·15薪", 30.0, 45.0, 15, "含15薪折算"),
        ("36-48W/年", 30.0, 40.0, 12, "年薪折算月薪"),
        ("300-400元/天", 6.6, 8.8, 12, "按22天日薪折算"),
        ("薪资面议", None, None, None, "薪资面议"),
        ("无效乱码@@@", None, None, None, "暂无可折算薪资"),
        ("40-20K", None, None, None, "暂无可折算薪资"),
    ],
)
def test_parse_salary_normalization(raw, expected_min, expected_max, expected_months, note_part):
    salary = cleaner.parse_salary(raw)
    assert salary.salary_min_k == expected_min
    assert salary.salary_max_k == expected_max
    assert salary.salary_months == expected_months
    assert note_part in salary.salary_note


def test_decode_salary_pua_digits_and_garbled_rejection():
    base = collector.SALARY_DIGIT_BASE
    encoded = (
        f"{chr(base + 2)}{chr(base + 5)}-{chr(base + 4)}{chr(base + 0)}K·"
        f"{chr(base + 1)}{chr(base + 5)}薪"
    )
    assert collector.decode_salary(encoded) == "25-40K·15薪"

    # 夹杂无关私有区字符可清除并保留合法薪资
    with_noise = f"{chr(0xE888)}{chr(base + 1)}{chr(base + 8)}-{chr(base + 2)}{chr(base + 8)}K"
    assert collector.decode_salary(with_noise) == "18-28K"

    # 乱码与倒挂区间直接置空，避免污染入库
    assert collector.decode_salary("???乱码") == ""
    assert collector.decode_salary("50-20K") == ""
    assert collector.decode_salary("薪资面议") == "薪资面议"


# ── 3. SQLite 去重、今日新增打标与筛选查询 ────────────────────────────────────


def test_storage_deduplication_new_today_and_filters(tmp_path: Path):
    storage = Storage(tmp_path / "jobs.db")
    storage.initialize()

    raw_list = collector.demo_jobs(limit=3)
    cleaned = asyncio.run(
        cleaner.clean_jobs(raw_list, source="demo", llm_config=cleaner.LLMConfig())
    )
    pairs = [(job, raw.model_dump()) for job, raw in zip(cleaned, raw_list, strict=True)]

    # 昨日首次入库
    new_1, upd_1 = storage.upsert_jobs(pairs[:2], timestamp="2026-12-10 09:00:00")
    assert (new_1, upd_1) == (2, 0)

    # 今日再次入库（2 条重复 + 1 条新增）
    new_2, upd_2 = storage.upsert_jobs(pairs, timestamp="2026-12-11 09:00:00")
    assert (new_2, upd_2) == (1, 2)
    assert storage.count() == 3

    all_today = storage.query_jobs(today="2026-12-11")
    new_only = storage.query_jobs(only_new=True, today="2026-12-11")
    assert len(all_today) == 3
    assert len(new_only) == 1
    assert new_only[0].job_key == cleaned[2].job_key
    assert new_only[0].is_new_today is True

    # 历史记录保留昨日 first_seen_at 且更新 last_seen_at
    old_records = storage.get_by_keys([cleaned[0].job_key], today="2026-12-11")
    assert old_records[0].first_seen_at == "2026-12-10 09:00:00"
    assert old_records[0].last_seen_at == "2026-12-11 09:00:00"
    assert old_records[0].is_new_today is False

    # 城市、薪资与技能过滤
    by_city = storage.query_jobs(city="上海", today="2026-12-11")
    assert len(by_city) == 1 and by_city[0].city == "上海"

    by_salary = storage.query_jobs(min_salary=30.0, sort="salary_desc", today="2026-12-11")
    assert all((j.salary_min_k or 0) >= 30.0 for j in by_salary)

    by_skill = storage.query_jobs(skill="rag", today="2026-12-11")
    assert len(by_skill) == 1


# ── 4. Markdown / JSON / CSV 渲染 ─────────────────────────────────────────────


def test_renderers_markdown_json_csv(tmp_path: Path):
    storage = Storage(tmp_path / "render.db")
    storage.initialize()
    raw = collector.RawJob(
        title="AI | Agent 架构师",
        company="示例科技",
        city="上海",
        district="浦东新区",
        raw_salary="30-45K·15薪",
        active_status="刚刚活跃",
        experience="3-5年",
        education="本科",
        raw_tags=["Python", "Agent", "RAG"],
        source_url="https://www.zhipin.com/job_detail/test999.html",
    )
    cleaned = asyncio.run(cleaner.clean_jobs([raw], source="live", llm_config=cleaner.LLMConfig()))
    storage.upsert_jobs([(cleaned[0], raw.model_dump())], timestamp="2026-12-11 10:00:00")
    records = storage.get_by_keys([cleaned[0].job_key], today="2026-12-11")

    md = boss_radar.render_markdown(records)
    assert "🆕 今日新增" in md
    assert "[AI \\| Agent 架构师](https://www.zhipin.com/job_detail/test999.html)" in md
    assert "示例科技（上海·浦东新区）" in md
    assert "Python / Agent / RAG" in md

    parsed_json = json.loads(boss_radar.render_json(records, meta={"mode": "demo"}))
    assert parsed_json["total"] == 1
    assert parsed_json["meta"]["mode"] == "demo"

    csv_text = boss_radar.render_csv(records)
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert len(rows) == 2
    assert rows[0][0] == "今日新增"
    assert rows[1][0] == "是"
    assert rows[1][1] == "AI | Agent 架构师"


# ── 5. 端到端 CLI 运行（无需 PYTHONPATH） ─────────────────────────────────────


def test_cli_collect_demo_end_to_end_subprocess(tmp_path: Path):
    data_dir = tmp_path / "skill_data"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONIOENCODING"] = "utf-8"

    proc = subprocess.run(
        [
            sys.executable,
            str(CLI_SCRIPT),
            "collect",
            "--demo",
            "--city",
            "全国",
            "--keyword",
            "AI 应用",
            "--limit",
            "6",
            "--format",
            "markdown",
            "--data-dir",
            str(data_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "BOSS 直聘岗位雷达" in proc.stdout
    assert "🆕 今日新增" in proc.stdout
    assert (data_dir / "jobs.db").exists()

    # list 与 export 子命令验证
    export_csv = tmp_path / "out.csv"
    rc_export = boss_radar.main(
        [
            "export",
            "--format",
            "csv",
            "--output",
            str(export_csv),
            "--only-new",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert rc_export == 0
    assert export_csv.exists()
    assert "岗位名称" in export_csv.read_text(encoding="utf-8")

    # check-session --no-refresh 在无缓存时返回退出码 2（skipped）
    rc_check = boss_radar.main(["check-session", "--no-refresh", "--data-dir", str(data_dir)])
    assert rc_check == 2

    # cities 子命令验证
    rc_cities = boss_radar.main(["cities", "--query", "深圳", "--format", "json"])
    assert rc_cities == 0


# ── 6. 会话缓存、冷却机制与临时目录重定向 ──────────────────────────────────────


def test_session_cache_cooldown_and_temp_dir(tmp_path: Path):
    profile = tmp_path / "browser_profile"
    session = boss_api.Session(
        user_agent="Mozilla/5.0 Test",
        cookies={"zp_at": "token_value"},
        captured_at=time.time(),
    )
    boss_api.save_session(profile, session)
    loaded = boss_api.load_cached_session(profile)
    assert loaded is not None
    assert loaded.fresh(900)
    assert loaded.cookies["zp_at"] == "token_value"

    assert stealth.cooldown_remaining(profile) == 0
    stealth.mark_cooldown(profile)
    assert stealth.cooldown_remaining(profile) > 0
    stealth.clear_cooldown(profile)
    assert stealth.cooldown_remaining(profile) == 0

    tmp_dir = stealth.ensure_temp_dir(tmp_path)
    assert tmp_dir == tmp_path / ".tmp"
    assert tmp_dir.is_dir()


# ── 7. SKILL.md YAML frontmatter 合法性校验 ───────────────────────────────────


def test_skill_md_frontmatter_valid():
    content = SKILL_MD.read_text(encoding="utf-8")
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", content, flags=re.DOTALL)
    assert match is not None, "SKILL.md 必须以标准 YAML frontmatter 开头"
    frontmatter = match.group(1)
    assert re.search(r"^name:\s*boss-job-radar\s*$", frontmatter, flags=re.MULTILINE)
    assert re.search(r"^description:\s*\S+", frontmatter, flags=re.MULTILINE)
    assert "check-session" in content
    assert "login" in content
    assert "collect" in content
    assert "合规" in content


# ── 8. 中文 PRD 与公网交互展示页资产与隐私合规校验 ────────────────────────────


def test_prd_and_showcase_page_exist_with_core_elements():
    prd_path = REPO_ROOT / "README_PRD.md"
    page_path = REPO_ROOT / "docs" / "index.html"
    assert prd_path.is_file(), "缺少正式中文 PRD：README_PRD.md"
    assert page_path.is_file(), "缺少公网交互展示页：docs/index.html"

    prd_text = prd_path.read_text(encoding="utf-8")
    for heading in ("第一章", "第二章", "第三章", "第四章", "第五章", "第六章"):
        assert heading in prd_text

    page_text = page_path.read_text(encoding="utf-8")
    assert "BOSS 岗位智能监控 Skill" in page_text
    assert "交互式 Agent Skill 演练台" in page_text
    assert "npx skills add zyh1901519038-ops/boss-job-radar-skill" in page_text
    assert "查看需求文档 (PRD)" in page_text


def test_docs_and_prd_no_personal_privacy_leaks():
    forbidden_patterns = (
        re.compile(r"[A-Za-z]:\\" + "DSH", re.IGNORECASE),
        re.compile(r"[A-Za-z]:\\Users\\\d{4,}", re.IGNORECASE),
        re.compile("\u5468\u4eea\u5f18"),
        re.compile("\u9ed8\u8ba4.*\u6210\u90fd"),
        re.compile("\u6210\u90fd\u00b7\u5168\u6808"),
    )
    sensitive_digits = "190" + "15"
    for rel in ("README.md", "README_PRD.md", "docs/index.html"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        # 剔除合法公开 GitHub 仓库账号前缀后再检查独立个人数字标识
        sanitized = text.replace("zyh1901519038-ops", "")
        assert sensitive_digits not in sanitized, f"{rel} 存在未脱敏的数字标识残留"
        for pattern in forbidden_patterns:
            assert pattern.search(text) is None, f"{rel} 命中禁止的隐私残留规则：{pattern.pattern}"

