"""SQLite 持久化：project/sample/image_pair/run/run_item/response_version/
review_revision/audit_event/export_record。API Key 永不入库。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS config (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sample (
  sample_id TEXT PRIMARY KEY,
  scene_id TEXT,
  building_name TEXT,
  in_manifest INTEGER NOT NULL DEFAULT 0,
  run_state TEXT NOT NULL DEFAULT 'none',
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS image_pair (
  sample_id TEXT PRIMARY KEY,
  clean_path TEXT NOT NULL,
  boundary_path TEXT NOT NULL,
  clean_sha256 TEXT NOT NULL,
  boundary_sha256 TEXT NOT NULL,
  clean_width INTEGER, clean_height INTEGER,
  boundary_width INTEGER, boundary_height INTEGER
);
CREATE TABLE IF NOT EXISTS run (
  run_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  params_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  finished_at TEXT,
  note TEXT
);
CREATE TABLE IF NOT EXISTS run_item (
  run_id TEXT NOT NULL,
  sample_id TEXT NOT NULL,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  cache_key TEXT,
  version_id INTEGER,
  stage TEXT,
  stage_started_at TEXT,
  PRIMARY KEY (run_id, sample_id)
);
CREATE TABLE IF NOT EXISTS response_version (
  version_id INTEGER PRIMARY KEY AUTOINCREMENT,
  sample_id TEXT NOT NULL,
  run_id TEXT,
  is_mock INTEGER NOT NULL DEFAULT 0,
  cache_key TEXT,
  request_json TEXT NOT NULL,
  response_meta_json TEXT NOT NULL,
  model_response_json TEXT NOT NULL,
  validation_json TEXT NOT NULL,
  raw_file TEXT,
  raw_sha256 TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_revision (
  sample_id TEXT PRIMARY KEY,
  revision INTEGER NOT NULL,
  reviewer TEXT,
  sample_review_status TEXT NOT NULL DEFAULT 'pending',
  status_reason TEXT,
  draft INTEGER NOT NULL DEFAULT 0,
  items_json TEXT NOT NULL,
  source_version_id INTEGER,
  source TEXT NOT NULL DEFAULT 'local',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_event (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  sample_id TEXT,
  run_id TEXT,
  kind TEXT NOT NULL,
  detail_json TEXT NOT NULL,
  actor TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS export_record (
  export_id TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  formats_json TEXT NOT NULL,
  files_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_batch (
  batch_id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  sample_ids_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_response_sample ON response_version(sample_id, version_id);
CREATE INDEX IF NOT EXISTS idx_audit_sample ON audit_event(sample_id);
CREATE INDEX IF NOT EXISTS idx_audit_run ON audit_event(run_id);
CREATE TABLE IF NOT EXISTS review_history (
  history_id INTEGER PRIMARY KEY AUTOINCREMENT,
  sample_id TEXT NOT NULL, revision INTEGER NOT NULL,
  source_version_id INTEGER, payload_json TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + f".{int((time.time()%1)*1000):03d}Z"


class DB:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._in_transaction = False
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        existing = {r[0] for r in self._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'response_version' in existing:
            marker = self._conn.execute("SELECT value FROM config WHERE key='recognition_generation'").fetchone() if 'config' in existing else None
            if (not marker or json.loads(marker[0]) != 'v2-otarv') and self._conn.execute('SELECT 1 FROM response_version LIMIT 1').fetchone():
                self._conn.close()
                raise RuntimeError('检测到未初始化的旧识别库；请使用完整新版data目录或先按旧记录清空方案处理，禁止混用同号异义结果')
        # Every automatic stage-schema migration is backed up before any write.
        if 'review_revision' in existing and 'review_stage' not in {r[1] for r in self._conn.execute('PRAGMA table_info(review_revision)')}:
            folder=path.parent/'maintenance';folder.mkdir(exist_ok=True)
            with sqlite3.connect(str(folder/('before_stage_schema_'+str(time.time_ns())+'.sqlite'))) as snapshot:
                self._conn.backup(snapshot)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        with self._conn:
            self._conn.executescript(_SCHEMA)
            self._conn.execute("INSERT OR IGNORE INTO config(key,value) VALUES('recognition_generation','\"v2-otarv\"')")
            # 轻量迁移：2.2 起 review_revision 增加 source（local/imported）
            cols = [r[1] for r in self._conn.execute("PRAGMA table_info(review_revision)")]
            if "source" not in cols:
                self._conn.execute(
                    "ALTER TABLE review_revision ADD COLUMN source TEXT NOT NULL DEFAULT 'local'")
            for name,definition in {
                'review_stage':"TEXT NOT NULL DEFAULT 'first_reviewed'",
                'first_reviewed_by':"TEXT NOT NULL DEFAULT ''",
                'first_reviewed_at':"TEXT NOT NULL DEFAULT ''",
                'second_reviewed_by':"TEXT NOT NULL DEFAULT ''",
                'second_reviewed_at':"TEXT NOT NULL DEFAULT ''",
            }.items():
                if name not in cols:self._conn.execute(f'ALTER TABLE review_revision ADD COLUMN {name} {definition}')
            item_cols = {r[1] for r in self._conn.execute('PRAGMA table_info(run_item)')}
            for name in ('stage', 'stage_started_at'):
                if name not in item_cols:
                    self._conn.execute(f'ALTER TABLE run_item ADD COLUMN {name} TEXT')

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            if not self._in_transaction:
                self._conn.commit()
            return cur

    @contextmanager
    def transaction(self):
        with self._lock:
            if self._in_transaction:
                yield
                return
            self._in_transaction = True
            try:
                self._conn.execute('BEGIN IMMEDIATE')
                yield
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            finally:
                self._in_transaction = False

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def backup_to(self, target: Path) -> None:
        """SQLite在线一致性快照；不复制WAL文件，不接触私密目录。"""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if self._in_transaction or target.exists():
                raise ValueError('备份必须在事务外写入新文件')
            with sqlite3.connect(str(target)) as destination:
                self._conn.backup(destination)

    # ---- config（仅非密钥配置） ----
    FORBIDDEN_CONFIG_KEYS = {"api_key", "authorization", "password", "secret", "token"}

    def get_config(self) -> dict[str, Any]:
        rows = self.query("SELECT key, value FROM config")
        out: dict[str, Any] = {}
        for r in rows:
            try:
                out[r["key"]] = json.loads(r["value"])
            except Exception:
                out[r["key"]] = r["value"]
        return out

    def set_config(self, updates: dict[str, Any]) -> None:
        for k, v in updates.items():
            if k.lower() in self.FORBIDDEN_CONFIG_KEYS:
                continue  # 密钥类字段绝不落盘
            self.execute(
                "INSERT INTO config(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, json.dumps(v, ensure_ascii=False)),
            )

    # ---- audit ----
    def audit(self, kind: str, detail: dict[str, Any], sample_id: str | None = None,
              run_id: str | None = None, actor: str | None = None) -> None:
        from .security import redact
        self.execute(
            "INSERT INTO audit_event(sample_id,run_id,kind,detail_json,actor,created_at) VALUES(?,?,?,?,?,?)",
            (sample_id, run_id, kind, redact(json.dumps(detail, ensure_ascii=False)), actor, utc_now()),
        )


_db: DB | None = None


def get_db() -> DB:
    global _db
    if _db is None:
        from .paths import DB_PATH, ensure_results_dirs
        ensure_results_dirs()
        _db = DB(DB_PATH)
    return _db


def reset_db_for_tests(path: Path) -> DB:
    global _db
    _db = DB(path)
    return _db
