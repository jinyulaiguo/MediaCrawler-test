# -*- coding: utf-8 -*-
"""SQLite task persistence for multi-platform crawler queue."""

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_TASKS_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "tasks.db"


class TaskStore:
    """Lightweight SQLite store for crawler tasks (no auto-resume on restart)."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_TASKS_DB_PATH
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        """Create schema and mark any leftover active tasks as stopped on startup."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crawler_tasks (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    engine TEXT NOT NULL DEFAULT 'native',
                    crawler_type TEXT NOT NULL,
                    keywords TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    error_message TEXT
                )
                """
            )
            # Never auto-resume tasks after service restart; require manual start.
            now = datetime.now().isoformat()
            conn.execute(
                """
                UPDATE crawler_tasks
                SET status = 'stopped',
                    finished_at = COALESCE(finished_at, ?),
                    error_message = COALESCE(error_message, '服务重启中断，需手动启动')
                WHERE status IN ('queued', 'running', 'stopping')
                """,
                (now,),
            )
            conn.commit()

    def create_task(
        self,
        *,
        platform: str,
        engine: str,
        crawler_type: str,
        keywords: str,
        config: Dict[str, Any],
        status: str = "queued",
    ) -> Dict[str, Any]:
        task_id = uuid.uuid4().hex[:12]
        created_at = datetime.now().isoformat()
        config_json = json.dumps(config, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO crawler_tasks (
                    id, platform, engine, crawler_type, keywords,
                    status, config_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, platform, engine, crawler_type, keywords, status, config_json, created_at),
            )
            conn.commit()
        return self.get_task(task_id)  # type: ignore[return-value]

    def update_task(self, task_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        allowed = {"status", "started_at", "finished_at", "error_message", "config_json"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_task(task_id)

        set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
        values = list(updates.values()) + [task_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE crawler_tasks SET {set_clause} WHERE id = ?", values)
            conn.commit()
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM crawler_tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_tasks(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM crawler_tasks ORDER BY created_at DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def delete_task(self, task_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM crawler_tasks WHERE id = ? AND status NOT IN ('running', 'stopping', 'queued')",
                (task_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        try:
            data["config"] = json.loads(data.pop("config_json") or "{}")
        except json.JSONDecodeError:
            data["config"] = {}
        return data
