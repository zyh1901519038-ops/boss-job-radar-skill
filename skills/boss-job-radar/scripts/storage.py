"""轻量 SQLite 岗位存储：历史去重、首次发现时间保留与今日新增打标。"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    from .cleaner import CleanedJob, JobRecord
except ImportError:
    from cleaner import CleanedJob, JobRecord

try:
    CHINA_TZ = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    CHINA_TZ = timezone(timedelta(hours=8))

JobSort = Literal["newest", "salary_desc", "salary_asc"]


def now_text() -> str:
    return datetime.now(CHINA_TZ).strftime("%Y-%m-%d %H:%M:%S")


class Storage:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    job_key TEXT PRIMARY KEY,
                    item TEXT NOT NULL,
                    raw_payload TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                )
            """)

    def count(self) -> int:
        with self.connect() as db:
            row = db.execute("SELECT count(*) FROM jobs").fetchone()
        return int(row[0]) if row is not None else 0

    def upsert_jobs(
        self,
        jobs: list[tuple[CleanedJob, dict]],
        *,
        timestamp: str | None = None,
    ) -> tuple[int, int]:
        """写入或更新岗位记录，返回 (本次新增数, 历史更新数)。"""
        if not jobs:
            return 0, 0
        ts = timestamp or now_text()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            distinct_keys = list(dict.fromkeys(job.job_key for job, _ in jobs))
            existing = sum(
                db.execute("SELECT 1 FROM jobs WHERE job_key = ?", (key,)).fetchone() is not None
                for key in distinct_keys
            )
            new_count = len(distinct_keys) - existing
            db.executemany(
                """
                INSERT INTO jobs (job_key, item, raw_payload, first_seen_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(job_key) DO UPDATE SET
                    item = excluded.item,
                    raw_payload = excluded.raw_payload,
                    last_seen_at = max(jobs.last_seen_at, excluded.last_seen_at)
                """,
                [
                    (
                        job.job_key,
                        job.model_dump_json(),
                        json.dumps(raw_payload, ensure_ascii=False),
                        ts,
                        ts,
                    )
                    for job, raw_payload in jobs
                ],
            )
        return new_count, existing

    @staticmethod
    def _to_record(row: sqlite3.Row, today: str) -> JobRecord:
        return JobRecord(
            **json.loads(row["item"]),
            first_seen_at=row["first_seen_at"],
            last_seen_at=row["last_seen_at"],
            is_new_today=row["first_seen_at"][:10] == today,
        )

    def get_by_keys(self, keys: list[str], *, today: str | None = None) -> list[JobRecord]:
        """按给定 job_key 顺序读取持久化后的完整岗位记录。"""
        if not keys:
            return []
        today_str = today or now_text()[:10]
        placeholders = ",".join("?" for _ in keys)
        with self.connect() as db:
            rows = db.execute(
                f"SELECT * FROM jobs WHERE job_key IN ({placeholders})",
                keys,
            ).fetchall()
        by_key = {row["job_key"]: self._to_record(row, today_str) for row in rows}
        return [by_key[key] for key in keys if key in by_key]

    def query_jobs(
        self,
        *,
        city: str | None = None,
        keyword: str | None = None,
        only_new: bool = False,
        min_salary: float | None = None,
        max_salary: float | None = None,
        skill: str | None = None,
        sort: JobSort = "newest",
        limit: int | None = None,
        today: str | None = None,
    ) -> list[JobRecord]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM jobs ORDER BY first_seen_at DESC, rowid DESC"
            ).fetchall()
        today_str = today or now_text()[:10]
        records = [self._to_record(row, today_str) for row in rows]
        filtered = [
            job
            for job in records
            if self._matches(
                job,
                city=city,
                keyword=keyword,
                only_new=only_new,
                min_salary=min_salary,
                max_salary=max_salary,
                skill=skill,
            )
        ]
        if sort == "salary_desc":
            filtered.sort(
                key=lambda job: (
                    -(job.salary_max_k or 0.0) if job.salary_max_k is not None else float("inf")
                )
            )
        elif sort == "salary_asc":
            filtered.sort(
                key=lambda job: job.salary_min_k if job.salary_min_k is not None else float("inf")
            )
        if limit is not None and limit > 0:
            return filtered[:limit]
        return filtered

    @staticmethod
    def _matches(
        job: JobRecord,
        *,
        city: str | None,
        keyword: str | None,
        only_new: bool,
        min_salary: float | None,
        max_salary: float | None,
        skill: str | None,
    ) -> bool:
        if city and city.strip() and city.strip() != "全国":
            target_city = city.strip().rstrip("市")
            if job.city.rstrip("市") != target_city:
                return False
        if only_new and not job.is_new_today:
            return False
        if min_salary is not None:
            if job.salary_min_k is None or job.salary_min_k < min_salary:
                return False
        if max_salary is not None:
            if job.salary_min_k is None or job.salary_min_k > max_salary:
                return False
        if keyword and keyword.strip():
            q = keyword.strip().casefold()
            fields = [
                job.title,
                job.company,
                job.city,
                job.district,
                job.ai_summary,
                *job.raw_tags,
                *job.ai_skills,
            ]
            if not any(q in field.casefold() for field in fields):
                return False
        if skill and skill.strip():
            term = skill.strip().casefold()
            if not any(term in tag.casefold() for tag in (*job.ai_skills, *job.raw_tags)):
                return False
        return True
