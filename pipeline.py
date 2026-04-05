"""
ZeroType — Step 3: Core Pipeline
=================================
Voice → Whisper (speech-to-text) → Qwen2.5 3B (intent) → SQLite (storage) → pyttsx3 (speech reply)

Install: pip install openai-whisper pyttsx3 transformers peft torch dateparser
"""

import datetime
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
import dateparser
import smtplib
import whisper
import pyttsx3
import torch
from email.mime.text import MIMEText
from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import PeftModel

# ─────────────────────────────────────────
# 1. DATABASE — SQLite (local, no cloud)
# ─────────────────────────────────────────

class TaskDB:
    """
    Stores all tasks in a local SQLite file (zerotype.db).
    SQLite = a tiny database that lives in a single file on your laptop.
    No server, no connection string, just a file.
    """
    def __init__(self, db_path: str | None = None):
        db_path = db_path or os.getenv("ZEROTYPE_DB_PATH", "zerotype.db")
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._create_tables()

    def _create_tables(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email  TEXT DEFAULT 'demo@zerotype.ai',
                task        TEXT NOT NULL,
                deadline    TEXT,
                deadline_dt TEXT,          -- ISO datetime for sorting
                category    TEXT DEFAULT 'general',
                done        INTEGER DEFAULT 0,
                created_at  TEXT DEFAULT (datetime('now'))
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT DEFAULT 'demo@zerotype.ai',
                note       TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS business_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT DEFAULT 'demo@zerotype.ai',
                intent TEXT NOT NULL,
                raw_text TEXT,
                summary TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                dispatch_target TEXT DEFAULT 'local',
                status TEXT DEFAULT 'pending',
                requires_confirmation INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS action_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT DEFAULT 'demo@zerotype.ai',
                draft_id INTEGER,
                event_type TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                detail_json TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT DEFAULT 'demo@zerotype.ai',
                name TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'email',
                value TEXT NOT NULL,
                label TEXT DEFAULT 'primary',
                is_default INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS delivery_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id INTEGER NOT NULL,
                user_email TEXT DEFAULT 'demo@zerotype.ai',
                adapter TEXT NOT NULL,
                status TEXT NOT NULL,
                attempt_number INTEGER DEFAULT 1,
                request_json TEXT,
                response_json TEXT,
                error_text TEXT,
                next_retry_at TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
        """)
        self._ensure_column("tasks", "user_email", "TEXT DEFAULT 'demo@zerotype.ai'")
        self._ensure_column("notes", "user_email", "TEXT DEFAULT 'demo@zerotype.ai'")
        self._ensure_column("business_drafts", "user_email", "TEXT DEFAULT 'demo@zerotype.ai'")
        self._ensure_column("action_logs", "user_email", "TEXT DEFAULT 'demo@zerotype.ai'")
        self._ensure_column("contacts", "user_email", "TEXT DEFAULT 'demo@zerotype.ai'")
        self._ensure_column("delivery_attempts", "user_email", "TEXT DEFAULT 'demo@zerotype.ai'")
        self._ensure_column("business_drafts", "delivery_status", "TEXT DEFAULT 'draft'")
        self._ensure_column("business_drafts", "delivery_error", "TEXT")
        self._ensure_column("business_drafts", "delivery_target", "TEXT")
        self._ensure_column("business_drafts", "resolved_recipient", "TEXT")
        self._ensure_column("business_drafts", "retry_count", "INTEGER DEFAULT 0")
        self._ensure_column("business_drafts", "last_attempt_at", "TEXT")
        self._ensure_column("business_drafts", "sent_at", "TEXT")
        self._ensure_column("business_drafts", "final_payload_json", "TEXT")
        self._ensure_column("business_drafts", "requires_resolution", "INTEGER DEFAULT 0")
        self._ensure_column("business_drafts", "channel", "TEXT")
        self._seed_demo_contacts()
        self.conn.commit()

    def _ensure_column(self, table_name: str, column_name: str, column_def: str):
        columns = {
            row[1]
            for row in self.conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        }
        if column_name not in columns:
            self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_def}")

    def _seed_demo_contacts(self):
        existing = self.conn.execute(
            "SELECT COUNT(*) FROM contacts WHERE user_email='demo@zerotype.ai'"
        ).fetchone()
        if existing and existing[0]:
            return
        demo_contacts = [
            ("demo@zerotype.ai", "Priya", "email", "priya@example.com", "primary", 1),
            ("demo@zerotype.ai", "Leadership", "email", "leadership@example.com", "team", 1),
            ("demo@zerotype.ai", "Client Team", "email", "client-team@example.com", "shared", 1),
        ]
        self.conn.executemany(
            """
            INSERT INTO contacts (user_email, name, channel, value, label, is_default)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            demo_contacts,
        )

    @staticmethod
    def normalize_deadline(deadline: str | None) -> str | None:
        if not deadline:
            return None

        cleaned = re.sub(r"\s+", " ", deadline).strip(" .,")
        cleaned = re.sub(r"(?i)\bby\s+(\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?))\s+(\w+)", r"\2 \1", cleaned)
        cleaned = re.sub(r"(?i)\bat\s+(\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?))\s+by\s+(\w+)", r"\2 \1", cleaned)
        cleaned = re.sub(r"(?i)\bby\s+", "", cleaned)
        cleaned = re.sub(r"(?i)\bat\s+", "", cleaned)
        return cleaned.strip(" ,.") if cleaned else None

    def add_task(self, task: str, deadline: str = None, category: str = "general", user_email: str = "demo@zerotype.ai") -> str:
        deadline = self.normalize_deadline(deadline)
        deadline_dt = None
        if deadline:
            parsed = dateparser.parse(deadline, settings={"PREFER_DATES_FROM": "future"})
            if parsed:
                deadline_dt = parsed.isoformat()

        conflict_count = 0
        if deadline_dt:
            same_time = self.conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE done=0 AND user_email=? AND deadline_dt=? AND lower(task)<>lower(?)",
                (user_email, deadline_dt, task),
            ).fetchone()
            conflict_count = same_time[0] if same_time else 0

        existing = self.conn.execute(
            "SELECT id, deadline FROM tasks WHERE done=0 AND user_email=? AND lower(task)=lower(?) LIMIT 1",
            (user_email, task),
        ).fetchone()
        if existing:
            self.conn.execute(
                "UPDATE tasks SET deadline=?, deadline_dt=?, category=? WHERE id=?",
                (deadline, deadline_dt, category, existing[0]),
            )
            self.conn.commit()
            message = f"Updated task: '{task}'" + (f" — due {deadline}" if deadline else "")
            if conflict_count:
                message += f". Heads up: you already have {conflict_count} other task" + ("s" if conflict_count != 1 else "") + " at that time."
            return message

        self.conn.execute(
            "INSERT INTO tasks (user_email, task, deadline, deadline_dt, category) VALUES (?, ?, ?, ?, ?)",
            (user_email, task, deadline, deadline_dt, category)
        )
        self.conn.commit()
        message = f"Task added: '{task}'" + (f" — due {deadline}" if deadline else "")
        if conflict_count:
            message += f". Saved both; you already had {conflict_count} other task" + ("s" if conflict_count != 1 else "") + " at that time."
        return message

    def get_tasks(self, filter_by: str = "all", user_email: str = "demo@zerotype.ai") -> list:
        now = datetime.datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
        tomorrow_start = today_start + datetime.timedelta(days=1)
        tomorrow_end = today_end + datetime.timedelta(days=1)
        week_end = today_end + datetime.timedelta(days=7)
        weekday_names = [
            "monday", "tuesday", "wednesday", "thursday",
            "friday", "saturday", "sunday",
        ]

        if filter_by == "today":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
            rows = [row for row in rows if row[3] and today_start <= datetime.datetime.fromisoformat(row[3]) <= today_end]
        elif filter_by == "tomorrow":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
            rows = [row for row in rows if row[3] and tomorrow_start <= datetime.datetime.fromisoformat(row[3]) <= tomorrow_end]
        elif filter_by == "this_week":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
            rows = [row for row in rows if row[3] and today_start <= datetime.datetime.fromisoformat(row[3]) <= week_end]
        elif filter_by == "urgent":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
            rows = [
                row for row in rows
                if row[3] and datetime.datetime.fromisoformat(row[3]) <= (datetime.datetime.now() + datetime.timedelta(hours=24))
            ]
        elif filter_by == "overdue":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
            rows = [
                row for row in rows
                if row[3] and datetime.datetime.fromisoformat(row[3]) < datetime.datetime.now()
            ]
        elif filter_by == "academic":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? AND category='academic' ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,)
            ).fetchall()
        elif filter_by == "personal":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? AND category='personal' ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,)
            ).fetchall()
        elif filter_by == "reminders":
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? AND category='reminder' ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
        elif filter_by in weekday_names:
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()
            target_weekday = weekday_names.index(filter_by)
            rows = [
                row for row in rows
                if row[3] and datetime.datetime.fromisoformat(row[3]).weekday() == target_weekday
            ]
        else:
            rows = self.conn.execute(
                "SELECT task, deadline, category, deadline_dt FROM tasks WHERE done=0 AND user_email=? ORDER BY deadline_dt NULLS LAST, created_at",
                (user_email,),
            ).fetchall()

        deduped = {}
        for row in rows:
            deduped[row[0].lower()] = {"task": row[0], "deadline": row[1], "category": row[2], "deadline_dt": row[3]}
        return list(deduped.values())

    def get_completed_tasks(self, limit: int = 10, user_email: str = "demo@zerotype.ai") -> list:
        rows = self.conn.execute(
            "SELECT task, deadline, category, created_at FROM tasks WHERE done=1 AND user_email=? ORDER BY created_at DESC LIMIT ?",
            (user_email, limit),
        ).fetchall()
        return [
            {"task": row[0], "deadline": row[1], "category": row[2], "completed_at": row[3]}
            for row in rows
        ]

    def get_notes(self, limit: int = 10, user_email: str = "demo@zerotype.ai") -> list:
        rows = self.conn.execute(
            "SELECT note, created_at FROM notes WHERE user_email=? ORDER BY created_at DESC LIMIT ?",
            (user_email, limit),
        ).fetchall()
        return [{"note": row[0], "created_at": row[1]} for row in rows]

    def mark_complete(self, task_keyword: str, user_email: str = "demo@zerotype.ai") -> str:
        cursor = self.conn.execute(
            "UPDATE tasks SET done=1 WHERE done=0 AND user_email=? AND task LIKE ?",
            (user_email, f"%{task_keyword}%")
        )
        self.conn.commit()
        if cursor.rowcount:
            return f"Marked complete: tasks matching '{task_keyword}'"
        return f"No pending task found matching '{task_keyword}'"

    def delete_task(self, task_keyword: str, user_email: str = "demo@zerotype.ai") -> str:
        cursor = self.conn.execute(
            "DELETE FROM tasks WHERE user_email=? AND task LIKE ?",
            (user_email, f"%{task_keyword}%")
        )
        self.conn.commit()
        return f"Deleted tasks matching '{task_keyword}'" if cursor.rowcount else "No task found"

    def add_note(self, note: str, user_email: str = "demo@zerotype.ai") -> str:
        self.conn.execute("INSERT INTO notes (user_email, note) VALUES (?, ?)", (user_email, note))
        self.conn.commit()
        return f"Note saved: '{note}'"

    def create_draft(
        self,
        intent: str,
        summary: str,
        payload: dict,
        raw_text: str,
        dispatch_target: str = "local",
        requires_confirmation: bool = True,
        user_email: str = "demo@zerotype.ai",
    ) -> dict:
        cursor = self.conn.execute(
            """
            INSERT INTO business_drafts (
                user_email, intent, raw_text, summary, payload_json,
                dispatch_target, status, requires_confirmation, updated_at,
                delivery_status, delivery_target, resolved_recipient, final_payload_json,
                requires_resolution, channel
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, datetime('now'), 'draft', ?, ?, ?, ?, ?)
            """,
            (
                user_email,
                intent,
                raw_text,
                summary,
                json.dumps(payload),
                dispatch_target,
                1 if requires_confirmation else 0,
                dispatch_target,
                payload.get("resolved_recipient"),
                json.dumps(payload),
                1 if payload.get("requires_resolution") else 0,
                payload.get("channel"),
            ),
        )
        self.conn.commit()
        draft = self.get_draft(cursor.lastrowid, user_email=user_email)
        if draft:
            return draft
        raise RuntimeError("Draft was created but could not be loaded")

    def get_draft(self, draft_id: int, user_email: str = "demo@zerotype.ai") -> dict | None:
        row = self.conn.execute(
            """
            SELECT id, intent, raw_text, summary, payload_json, dispatch_target,
                   status, requires_confirmation, created_at, updated_at,
                   delivery_status, delivery_error, delivery_target, resolved_recipient,
                   retry_count, last_attempt_at, sent_at, final_payload_json, requires_resolution, channel
            FROM business_drafts
            WHERE id=? AND user_email=?
            """,
            (draft_id, user_email),
        ).fetchone()
        return self._draft_row_to_dict(row)

    def get_pending_drafts(self, user_email: str = "demo@zerotype.ai", limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT id, intent, raw_text, summary, payload_json, dispatch_target,
                   status, requires_confirmation, created_at, updated_at,
                   delivery_status, delivery_error, delivery_target, resolved_recipient,
                   retry_count, last_attempt_at, sent_at, final_payload_json, requires_resolution, channel
            FROM business_drafts
            WHERE user_email=? AND status='pending'
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_email, limit),
        ).fetchall()
        return [draft for row in rows if (draft := self._draft_row_to_dict(row))]

    def get_recent_drafts(self, user_email: str = "demo@zerotype.ai", limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT id, intent, raw_text, summary, payload_json, dispatch_target,
                   status, requires_confirmation, created_at, updated_at,
                   delivery_status, delivery_error, delivery_target, resolved_recipient,
                   retry_count, last_attempt_at, sent_at, final_payload_json, requires_resolution, channel
            FROM business_drafts
            WHERE user_email=?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_email, limit),
        ).fetchall()
        return [draft for row in rows if (draft := self._draft_row_to_dict(row))]

    def update_draft_status(self, draft_id: int, status: str, user_email: str = "demo@zerotype.ai") -> dict | None:
        self.conn.execute(
            """
            UPDATE business_drafts
            SET status=?, updated_at=datetime('now')
            WHERE id=? AND user_email=?
            """,
            (status, draft_id, user_email),
        )
        self.conn.commit()
        return self.get_draft(draft_id, user_email=user_email)

    def update_draft_delivery(
        self,
        draft_id: int,
        delivery_status: str,
        user_email: str = "demo@zerotype.ai",
        *,
        delivery_error: str | None = None,
        delivery_target: str | None = None,
        resolved_recipient: str | None = None,
        final_payload: dict | None = None,
        increment_retry: bool = False,
        mark_sent: bool = False,
    ) -> dict | None:
        current = self.get_draft(draft_id, user_email=user_email)
        retry_count = (current or {}).get("retry_count", 0) + (1 if increment_retry else 0)
        sent_at_expr = "datetime('now')" if mark_sent else "sent_at"
        self.conn.execute(
            f"""
            UPDATE business_drafts
            SET delivery_status=?,
                delivery_error=?,
                delivery_target=COALESCE(?, delivery_target),
                resolved_recipient=COALESCE(?, resolved_recipient),
                final_payload_json=COALESCE(?, final_payload_json),
                retry_count=?,
                last_attempt_at=datetime('now'),
                sent_at={sent_at_expr},
                updated_at=datetime('now')
            WHERE id=? AND user_email=?
            """,
            (
                delivery_status,
                delivery_error,
                delivery_target,
                resolved_recipient,
                json.dumps(final_payload) if final_payload is not None else None,
                retry_count,
                draft_id,
                user_email,
            ),
        )
        self.conn.commit()
        return self.get_draft(draft_id, user_email=user_email)

    def create_delivery_attempt(
        self,
        draft_id: int,
        adapter: str,
        status: str,
        request_payload: dict,
        user_email: str = "demo@zerotype.ai",
        response_payload: dict | None = None,
        error_text: str | None = None,
        next_retry_at: str | None = None,
    ) -> dict:
        attempt_number_row = self.conn.execute(
            "SELECT COALESCE(MAX(attempt_number), 0) + 1 FROM delivery_attempts WHERE draft_id=? AND user_email=?",
            (draft_id, user_email),
        ).fetchone()
        attempt_number = attempt_number_row[0] if attempt_number_row else 1
        cursor = self.conn.execute(
            """
            INSERT INTO delivery_attempts (
                draft_id, user_email, adapter, status, attempt_number,
                request_json, response_json, error_text, next_retry_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
            """,
            (
                draft_id,
                user_email,
                adapter,
                status,
                attempt_number,
                json.dumps(request_payload),
                json.dumps(response_payload) if response_payload is not None else None,
                error_text,
                next_retry_at,
            ),
        )
        self.conn.commit()
        return self.get_delivery_attempt(cursor.lastrowid, user_email=user_email)

    def get_delivery_attempt(self, attempt_id: int, user_email: str = "demo@zerotype.ai") -> dict | None:
        row = self.conn.execute(
            """
            SELECT id, draft_id, adapter, status, attempt_number, request_json,
                   response_json, error_text, next_retry_at, created_at, updated_at
            FROM delivery_attempts
            WHERE id=? AND user_email=?
            """,
            (attempt_id, user_email),
        ).fetchone()
        if not row:
            return None
        return self._attempt_row_to_dict(row)

    def get_delivery_attempts(self, draft_id: int | None = None, user_email: str = "demo@zerotype.ai", limit: int = 20) -> list[dict]:
        if draft_id is None:
            rows = self.conn.execute(
                """
                SELECT id, draft_id, adapter, status, attempt_number, request_json,
                       response_json, error_text, next_retry_at, created_at, updated_at
                FROM delivery_attempts
                WHERE user_email=?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (user_email, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT id, draft_id, adapter, status, attempt_number, request_json,
                       response_json, error_text, next_retry_at, created_at, updated_at
                FROM delivery_attempts
                WHERE user_email=? AND draft_id=?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (user_email, draft_id, limit),
            ).fetchall()
        return [self._attempt_row_to_dict(row) for row in rows]

    def add_contact(
        self,
        name: str,
        value: str,
        channel: str = "email",
        label: str = "primary",
        user_email: str = "demo@zerotype.ai",
        is_default: bool = True,
    ) -> dict:
        existing = self.conn.execute(
            """
            SELECT id FROM contacts
            WHERE user_email=? AND lower(name)=lower(?) AND channel=? AND lower(value)=lower(?)
            LIMIT 1
            """,
            (user_email, name, channel, value),
        ).fetchone()
        if existing:
            return self.get_contact(existing[0], user_email=user_email)
        cursor = self.conn.execute(
            """
            INSERT INTO contacts (user_email, name, channel, value, label, is_default, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            """,
            (user_email, name, channel, value, label, 1 if is_default else 0),
        )
        self.conn.commit()
        return self.get_contact(cursor.lastrowid, user_email=user_email)

    def get_contact(self, contact_id: int, user_email: str = "demo@zerotype.ai") -> dict | None:
        row = self.conn.execute(
            """
            SELECT id, name, channel, value, label, is_default, created_at, updated_at
            FROM contacts
            WHERE id=? AND user_email=?
            """,
            (contact_id, user_email),
        ).fetchone()
        return self._contact_row_to_dict(row)

    def get_contacts(self, user_email: str = "demo@zerotype.ai", channel: str | None = None, limit: int = 50) -> list[dict]:
        if channel:
            rows = self.conn.execute(
                """
                SELECT id, name, channel, value, label, is_default, created_at, updated_at
                FROM contacts
                WHERE user_email=? AND channel=?
                ORDER BY lower(name), id DESC
                LIMIT ?
                """,
                (user_email, channel, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT id, name, channel, value, label, is_default, created_at, updated_at
                FROM contacts
                WHERE user_email=?
                ORDER BY lower(name), id DESC
                LIMIT ?
                """,
                (user_email, limit),
            ).fetchall()
        return [self._contact_row_to_dict(row) for row in rows if row]

    def resolve_contact(self, name_or_value: str, channel: str = "email", user_email: str = "demo@zerotype.ai") -> dict | None:
        value = (name_or_value or "").strip()
        if not value:
            return None
        rows = self.conn.execute(
            """
            SELECT id, name, channel, value, label, is_default, created_at, updated_at
            FROM contacts
            WHERE user_email=? AND channel=? AND (
                lower(name)=lower(?) OR lower(value)=lower(?) OR lower(name) LIKE lower(?) OR lower(value) LIKE lower(?)
            )
            ORDER BY is_default DESC, id DESC
            LIMIT 1
            """,
            (user_email, channel, value, value, f"{value}%", f"{value}%"),
        ).fetchone()
        return self._contact_row_to_dict(rows)

    def log_action(
        self,
        event_type: str,
        status: str,
        message: str,
        user_email: str = "demo@zerotype.ai",
        draft_id: int | None = None,
        detail: dict | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO action_logs (user_email, draft_id, event_type, status, message, detail_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_email,
                draft_id,
                event_type,
                status,
                message,
                json.dumps(detail) if detail is not None else None,
            ),
        )
        self.conn.commit()

    def get_action_logs(self, user_email: str = "demo@zerotype.ai", limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT id, draft_id, event_type, status, message, detail_json, created_at
            FROM action_logs
            WHERE user_email=?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_email, limit),
        ).fetchall()
        logs = []
        for row in rows:
            details = {}
            if row[5]:
                try:
                    details = json.loads(row[5])
                except json.JSONDecodeError:
                    details = {"raw": row[5]}
            logs.append(
                {
                    "id": row[0],
                    "draft_id": row[1],
                    "event_type": row[2],
                    "status": row[3],
                    "message": row[4],
                    "details": details,
                    "created_at": row[6],
                }
            )
        return logs

    @staticmethod
    def _draft_row_to_dict(row) -> dict | None:
        if not row:
            return None
        payload = {}
        if row[4]:
            try:
                payload = json.loads(row[4])
            except json.JSONDecodeError:
                payload = {"raw": row[4]}
        final_payload = {}
        if len(row) > 17 and row[17]:
            try:
                final_payload = json.loads(row[17])
            except json.JSONDecodeError:
                final_payload = {"raw": row[17]}
        return {
            "id": row[0],
            "intent": row[1],
            "raw_text": row[2],
            "summary": row[3],
            "payload": payload,
            "dispatch_target": row[5],
            "status": row[6],
            "requires_confirmation": bool(row[7]),
            "created_at": row[8],
            "updated_at": row[9],
            "delivery_status": row[10] if len(row) > 10 else "draft",
            "delivery_error": row[11] if len(row) > 11 else None,
            "delivery_target": row[12] if len(row) > 12 else None,
            "resolved_recipient": row[13] if len(row) > 13 else None,
            "retry_count": row[14] if len(row) > 14 else 0,
            "last_attempt_at": row[15] if len(row) > 15 else None,
            "sent_at": row[16] if len(row) > 16 else None,
            "final_payload": final_payload,
            "requires_resolution": bool(row[18]) if len(row) > 18 else False,
            "channel": row[19] if len(row) > 19 else None,
        }

    @staticmethod
    def _contact_row_to_dict(row) -> dict | None:
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "channel": row[2],
            "value": row[3],
            "label": row[4],
            "is_default": bool(row[5]),
            "created_at": row[6],
            "updated_at": row[7],
        }

    @staticmethod
    def _attempt_row_to_dict(row) -> dict:
        request_payload = {}
        response_payload = {}
        if row[5]:
            try:
                request_payload = json.loads(row[5])
            except json.JSONDecodeError:
                request_payload = {"raw": row[5]}
        if row[6]:
            try:
                response_payload = json.loads(row[6])
            except json.JSONDecodeError:
                response_payload = {"raw": row[6]}
        return {
            "id": row[0],
            "draft_id": row[1],
            "adapter": row[2],
            "status": row[3],
            "attempt_number": row[4],
            "request": request_payload,
            "response": response_payload,
            "error_text": row[7],
            "next_retry_at": row[8],
            "created_at": row[9],
            "updated_at": row[10],
        }


# ─────────────────────────────────────────
# 2. SLM — Qwen2.5 3B (intent extraction)
# ─────────────────────────────────────────

class ZeroTypeSLM:
    """
    Loads Qwen2.5-3B-Instruct with your LoRA adapter.
    If adapter not found, falls back to base model (still works, just not fine-tuned).

    CONCEPT: The model takes your voice text and outputs JSON.
    We use a strict system prompt to force JSON-only output.
    """

    SYSTEM_PROMPT = """You are ZeroType, a student voice assistant.
Extract the intent from the user's voice command and output ONLY valid JSON.
No explanation. No markdown. No extra text. JSON only.

Possible intents: add_task, view_tasks, mark_complete, delete_task, add_note, set_reminder, suggest, morning_briefing, send_email, generate_report

Examples:
Input: "Add task submit ML report by Friday 11pm"
Output: {"intent":"add_task","task":"Submit ML report","deadline":"Friday 11PM","category":"academic"}

Input: "What are my tasks for today?"
Output: {"intent":"view_tasks","filter":"today"}

Input: "What are my tasks for tomorrow?"
Output: {"intent":"view_tasks","filter":"tomorrow"}

Input: "Mark complete OS assignment"
Output: {"intent":"mark_complete","task":"OS assignment"}

Input: "What should I focus on next?"
Output: {"intent":"suggest"}

Input: "Email Priya about tomorrow's client review"
Output: {"intent":"send_email","recipient":"Priya","subject":"Tomorrow's client review","body":"Please review the client update before tomorrow.","channel":"email"}

Input: "Prepare a weekly report for leadership"
Output: {"intent":"generate_report","report_type":"weekly","audience":"leadership","topic":"team update"}"""

    def __init__(self, base_model="Qwen/Qwen2.5-3B-Instruct", adapter_path="./zerotype-adapter"):
        local_only = os.getenv("ZEROTYPE_ALLOW_DOWNLOADS", "0") != "1"
        print("Loading tokenizer...")
        self.tokenizer = AutoTokenizer.from_pretrained(
            base_model,
            trust_remote_code=True,
            local_files_only=local_only,
        )

        print("Loading base model... (~6GB download first time)")
        self.model = AutoModelForCausalLM.from_pretrained(
            base_model,
            torch_dtype=torch.bfloat16,
            device_map="auto",
            trust_remote_code=True,
            local_files_only=local_only,
        )

        # Load fine-tuned LoRA adapter if available
        try:
            self.model = PeftModel.from_pretrained(self.model, adapter_path, local_files_only=local_only)
            print(f"[ok] Fine-tuned adapter loaded from {adapter_path}")
        except Exception:
            print("[warn] No fine-tuned adapter found - using base model")

        self.model.eval()

    @staticmethod
    def fallback_extract_intent(voice_text: str) -> dict:
        """Cheap deterministic parser so the demo works before the full model is ready."""
        text = voice_text.strip()
        lowered = text.lower()

        def clean_task(value: str) -> str:
            value = re.sub(r"^(to\s+)?(task\s+)?", "", value.strip(), flags=re.IGNORECASE)
            return value[:1].upper() + value[1:] if value else "Unnamed task"

        def infer_category(task_text: str) -> str:
            academic_keywords = [
                "assignment", "exam", "quiz", "lab", "report", "lecture",
                "study", "project", "mid sem", "notes", "pull request",
            ]
            if any(keyword in task_text.lower() for keyword in academic_keywords):
                return "academic"
            return "personal"

        def extract_report_type() -> str:
            if "weekly" in lowered:
                return "weekly"
            if "monthly" in lowered:
                return "monthly"
            if "daily" in lowered:
                return "daily"
            return "status"

        def extract_audience() -> str:
            if "leadership" in lowered or "leaders" in lowered:
                return "leadership"
            if "client" in lowered or "customer" in lowered:
                return "clients"
            if "team" in lowered:
                return "team"
            return "stakeholders"

        def extract_topic() -> str:
            topic_match = re.search(r"\b(?:about|on|for)\s+(.+)", text, flags=re.IGNORECASE)
            if topic_match:
                return topic_match.group(1).strip(" .")
            return "business operations"

        if any(phrase in lowered for phrase in ["what are my tasks", "show me", "list", "what do i have", "what's on my schedule"]):
            for weekday in ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]:
                if weekday in lowered:
                    return {"intent": "view_tasks", "filter": weekday}
            if "tomorrow" in lowered:
                return {"intent": "view_tasks", "filter": "tomorrow"}
            if "urgent" in lowered:
                return {"intent": "view_tasks", "filter": "urgent"}
            if "today" in lowered:
                return {"intent": "view_tasks", "filter": "today"}
            if "week" in lowered:
                return {"intent": "view_tasks", "filter": "this_week"}
            if "overdue" in lowered:
                return {"intent": "view_tasks", "filter": "overdue"}
            if "academic" in lowered:
                return {"intent": "view_tasks", "filter": "academic"}
            return {"intent": "view_tasks", "filter": "all"}

        if any(phrase in lowered for phrase in ["mark complete", "done with", "i finished", "check off"]):
            task_text = re.sub(r"^(mark complete|done with|i finished|check off)\s*", "", text, flags=re.IGNORECASE)
            return {"intent": "mark_complete", "task": clean_task(task_text)}

        if any(phrase in lowered for phrase in ["delete", "remove", "cancel"]):
            task_text = re.sub(r"^(delete task|delete|remove|cancel)\s*", "", text, flags=re.IGNORECASE)
            return {"intent": "delete_task", "task": clean_task(task_text)}

        if any(phrase in lowered for phrase in ["quick note", "add note", "note"]):
            note_text = re.sub(r"^(quick note\s*[-:]\s*|add note\s*|note\s*[-:]\s*)", "", text, flags=re.IGNORECASE)
            return {"intent": "add_note", "note": note_text.strip()}

        if "remind me" in lowered and re.search(r"\b(at|by|tomorrow|today|tonight|next\s+\w+|this\s+\w+)\b", lowered):
            task_text = re.sub(r"^remind me to?\s*", "", text, flags=re.IGNORECASE)
            deadline_match = re.search(
                r"\b(at|by|on|tomorrow|today|tonight|next\s+\w+|this\s+\w+)\b.*$",
                task_text,
                flags=re.IGNORECASE,
            )
            deadline = deadline_match.group().strip() if deadline_match else None
            message_text = task_text[:deadline_match.start()].strip() if deadline_match else task_text.strip()
            return {
                "intent": "set_reminder",
                "message": clean_task(message_text),
                "time": deadline,
            }

        if "morning briefing" in lowered:
            return {"intent": "morning_briefing"}

        if any(phrase in lowered for phrase in ["focus on", "what's next", "what should i focus on"]):
            return {"intent": "suggest"}

        if any(phrase in lowered for phrase in ["report", "summary", "status update"]) and any(
            phrase in lowered for phrase in ["prepare", "generate", "create", "draft", "build", "write"]
        ):
            return {
                "intent": "generate_report",
                "report_type": extract_report_type(),
                "audience": extract_audience(),
                "topic": extract_topic(),
                "format": "markdown",
            }

        email_command = lowered.startswith("email ") or lowered.startswith("send email") or lowered.startswith("draft email")
        email_with_recipient = re.search(r"\b(?:email|mail)\s+\w+", lowered) is not None
        email_with_to = re.search(r"\b(?:email|mail)\s+to\b", lowered) is not None or "send to" in lowered
        if email_command or email_with_recipient or email_with_to:
            email_text = re.sub(r"^(send email|draft email|email|mail)\s+", "", text, flags=re.IGNORECASE).strip()
            recipient = "team"
            subject = "Business update"
            body = "Please review the latest business update."

            about_match = re.search(r"\bto\s+(?P<recipient>.+?)\s+about\s+(?P<subject>.+)", email_text, flags=re.IGNORECASE)
            if about_match:
                recipient = about_match.group("recipient").strip(" .")
                subject = about_match.group("subject").strip(" .")
                body = f"Hi {recipient},\n\nSharing an update about {subject}.\n\nBest,\nZeroType"
            else:
                recipient_match = re.match(r"(?P<recipient>[\w .@-]+?)\s+about\s+(?P<subject>.+)", email_text, flags=re.IGNORECASE)
                if recipient_match:
                    recipient = recipient_match.group("recipient").strip(" .")
                    subject = recipient_match.group("subject").strip(" .")
                    body = f"Hi {recipient},\n\nSharing an update about {subject}.\n\nBest,\nZeroType"
                elif email_text:
                    subject = email_text.strip(" .")[:120]
                    body = f"Hi {recipient},\n\nSharing an update about {subject}.\n\nBest,\nZeroType"

            return {
                "intent": "send_email",
                "recipient": recipient,
                "subject": subject[:120],
                "body": body.strip(),
                "channel": "email",
            }

        add_task_starters = [
            "remind me", "add task", "schedule", "i need to", "i have a", "add ",
            "submit ", "review ", "study ", "prepare ", "call ", "buy ", "complete ",
            "finish ", "work on ", "revise ", "plan ",
        ]
        if any(phrase in lowered for phrase in add_task_starters):
            deadline = None
            deadline_match = re.search(
                r"\b(by|at|on|tomorrow|today|tonight|next\s+\w+|this\s+\w+)\b.*$",
                text,
                flags=re.IGNORECASE,
            )
            if deadline_match:
                deadline = deadline_match.group().strip()
                task_text = text[:deadline_match.start()].strip()
            else:
                task_text = text

            task_text = re.sub(
                r"^(remind me to|add task|schedule|i need to|i have a|add|submit|review|study|prepare|call|buy|complete|finish|work on|revise|plan)\s*",
                "",
                task_text,
                flags=re.IGNORECASE,
            )
            if lowered.startswith("submit "):
                task_text = "Submit " + task_text
            elif lowered.startswith("review "):
                task_text = "Review " + task_text
            elif lowered.startswith("study "):
                task_text = "Study " + task_text
            elif lowered.startswith("prepare "):
                task_text = "Prepare " + task_text
            elif lowered.startswith("call "):
                task_text = "Call " + task_text
            elif lowered.startswith("buy "):
                task_text = "Buy " + task_text
            elif lowered.startswith("complete "):
                task_text = "Complete " + task_text
            elif lowered.startswith("finish "):
                task_text = "Finish " + task_text
            elif lowered.startswith("work on "):
                task_text = "Work on " + task_text
            elif lowered.startswith("revise "):
                task_text = "Revise " + task_text
            elif lowered.startswith("plan "):
                task_text = "Plan " + task_text
            task_text = clean_task(task_text)
            return {
                "intent": "add_task",
                "task": task_text,
                "deadline": deadline,
                "category": infer_category(task_text),
            }

        return {"intent": "unknown", "raw": text}

    def extract_intent(self, voice_text: str) -> dict:
        """
        Takes voice text → returns parsed intent dict.
        CONCEPT: we format it as a chat message and ask the model to complete it.
        """
        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user", "content": voice_text}
        ]

        # Apply the model's chat template (converts to token IDs)
        text = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True
        )
        inputs = self.tokenizer(text, return_tensors="pt").to(self.model.device)

        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=150,          # JSON is short — cap at 150 tokens
                temperature=0.1,             # Low temp = deterministic JSON output
                do_sample=False,             # Greedy decoding for reliability
                pad_token_id=self.tokenizer.eos_token_id
            )

        # Decode only the NEW tokens (not the input)
        new_tokens = outputs[0][inputs["input_ids"].shape[1]:]
        response = self.tokenizer.decode(new_tokens, skip_special_tokens=True).strip()

        # Parse JSON
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # Fallback: try to find JSON in the response
            import re
            match = re.search(r'\{.*\}', response, re.DOTALL)
            if match:
                return json.loads(match.group())
            return {"intent": "unknown", "raw": response}

    def get_suggestion(self, tasks: list) -> str:
        """Use the same model in suggestion mode."""
        task_summary = "\n".join(
            [f"- {t['task']} | due: {t.get('deadline','unknown')} | {t['category']}" for t in tasks[:10]]
        ) or "No tasks found."

        prompt = f"Here are my current tasks:\n{task_summary}\n\nWhat should I focus on next? Give me one clear action."
        messages = [
            {"role": "system", "content": "You are ZeroType. Be brief, direct, spoken-word style. 1-2 sentences max."},
            {"role": "user", "content": prompt}
        ]

        text = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tokenizer(text, return_tensors="pt").to(self.model.device)
        with torch.no_grad():
            outputs = self.model.generate(**inputs, max_new_tokens=80, temperature=0.7, do_sample=True)
        new_tokens = outputs[0][inputs["input_ids"].shape[1]:]
        return self.tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


# ─────────────────────────────────────────
# 3. SPEECH — Whisper STT + pyttsx3 TTS
# ─────────────────────────────────────────

class SpeechEngine:
    """
    Whisper = converts audio file (your voice) → text
    pyttsx3 = converts text → spoken audio (offline, no API)
    """
    def __init__(self):
        print("Loading Whisper small model...")
        self.whisper_model = whisper.load_model("small")   # ~460MB, fast enough

        self.tts = pyttsx3.init()
        self.tts.setProperty("rate", 165)      # Speaking speed (words per minute)
        self.tts.setProperty("volume", 0.9)

    def transcribe(self, audio_path: str) -> str:
        """Convert audio file → text using Whisper."""
        result = self.whisper_model.transcribe(audio_path, language="en")
        return result["text"].strip()

    def speak(self, text: str):
        """Speak text aloud using pyttsx3 (fully offline)."""
        print(f"[speak] {text}")
        self.tts.say(text)
        self.tts.runAndWait()


# ─────────────────────────────────────────
# 4. ZEROTYPE CORE — ties everything together
# ─────────────────────────────────────────

class ZeroType:
    def __init__(self):
        self.db = TaskDB()
        self.speech = None
        self.slm = None
        self.slm_disabled = os.getenv("ZEROTYPE_ENABLE_SLM", "0") != "1"
        print("[ok] ZeroType ready.")

    def _ensure_speech(self):
        if self.speech is None:
            self.speech = SpeechEngine()
        return self.speech

    def _ensure_slm(self):
        if self.slm_disabled:
            raise RuntimeError("SLM loading is disabled for this session")
        if self.slm is None:
            try:
                self.slm = ZeroTypeSLM()
            except Exception:
                self.slm_disabled = True
                raise
        return self.slm

    def _extract_intent(self, text: str) -> dict:
        try:
            return self._ensure_slm().extract_intent(text)
        except Exception as exc:
            print(f"[warn] Falling back to rule-based intent parsing: {exc}")
            return ZeroTypeSLM.fallback_extract_intent(text)

    def process_voice(self, audio_path: str, user_email: str = "demo@zerotype.ai") -> str:
        """Full pipeline: audio file → spoken response."""

        # Step 1: Speech → Text
        text = self._ensure_speech().transcribe(audio_path)
        print(f"[heard] {text}")

        # Step 2: Text → Intent JSON
        intent = self._extract_intent(text)
        print(f"[intent] {intent}")

        # Step 3: Execute intent → get reply string
        reply = self._handle_intent(intent, user_email)

        # Step 4: Speak reply
        self._ensure_speech().speak(reply)
        return reply

    def process_text(self, text: str, user_email: str = "demo@zerotype.ai") -> str:
        """For testing without microphone."""
        intent = self._extract_intent(text)
        print(f"[intent] {intent}")
        reply = self._handle_intent(intent, user_email)
        print(f"[reply] {reply}")
        return reply

    @staticmethod
    def _format_filter_name(filter_by: str) -> str:
        return filter_by.replace("_", " ")

    @staticmethod
    def _summarize_tasks(tasks: list[dict], limit: int = 3) -> str:
        snippets = []
        for task in tasks[:limit]:
            if task.get("deadline"):
                snippets.append(f"{task['task']} by {task['deadline']}")
            else:
                snippets.append(task["task"])
        return "; ".join(snippets)

    @staticmethod
    def _rank_task(task: dict) -> tuple:
        category_priority = {"academic": 0, "reminder": 1, "schedule": 2, "personal": 3, "general": 4}
        deadline_dt = task.get("deadline_dt")
        if deadline_dt:
            try:
                dt_value = datetime.datetime.fromisoformat(deadline_dt)
            except ValueError:
                dt_value = datetime.datetime.max
        else:
            dt_value = datetime.datetime.max
        return (dt_value, category_priority.get(task.get("category", "general"), 5), task.get("task", "").lower())

    def _handle_intent(self, intent: dict, user_email: str = "demo@zerotype.ai") -> str:
        action = intent.get("intent", "unknown")

        if action == "add_task":
            return self.db.add_task(
                task=intent.get("task", "Unnamed task"),
                deadline=intent.get("deadline"),
                category=intent.get("category", "general"),
                user_email=user_email,
            )

        elif action == "set_reminder":
            message = intent.get("message") or intent.get("task") or "Reminder"
            return self.db.add_task(
                task=message,
                deadline=intent.get("time"),
                category="reminder",
                user_email=user_email,
            )

        elif action == "view_tasks":
            filter_by = intent.get("filter", "all")
            tasks = self.db.get_tasks(filter_by, user_email=user_email)
            if not tasks:
                if filter_by == "all":
                    return "You have no pending tasks. Great work!"
                return f"You have no tasks for {self._format_filter_name(filter_by)}."
            items = self._summarize_tasks(tasks)
            count_label = "task" if len(tasks) == 1 else "tasks"
            if filter_by == "all":
                return f"You have {len(tasks)} {count_label}: {items}."
            return f"You have {len(tasks)} {count_label} for {self._format_filter_name(filter_by)}: {items}."

        elif action == "mark_complete":
            return self.db.mark_complete(intent.get("task", ""), user_email=user_email)

        elif action == "delete_task":
            return self.db.delete_task(intent.get("task", ""), user_email=user_email)

        elif action == "add_note":
            return self.db.add_note(intent.get("note", ""), user_email=user_email)

        elif action == "suggest":
            tasks = self.db.get_tasks("all", user_email=user_email)
            if self.slm is not None:
                try:
                    return self.slm.get_suggestion(tasks)
                except Exception as exc:
                    print(f"[warn] Suggestion model unavailable: {exc}")
            if not tasks:
                return "You're all clear right now. Nice work."
            next_task = sorted(tasks, key=self._rank_task)[0]
            return f"Focus on {next_task['task']} next." + (
                f" It's due {next_task['deadline']}." if next_task.get("deadline") else ""
            )

        elif action == "morning_briefing":
            tasks = self.db.get_tasks("urgent", user_email=user_email)
            if tasks:
                if self.slm is not None:
                    try:
                        return f"Good morning! {self.slm.get_suggestion(tasks)}"
                    except Exception as exc:
                        print(f"[warn] Morning briefing model unavailable: {exc}")
                first_task = tasks[0]
                return f"Good morning! Start with {first_task['task']}" + (
                    f" by {first_task['deadline']}." if first_task.get("deadline") else "."
                )
            return "Good morning! You're all clear today!"

        else:
            return f"I didn't understand that. You said: {intent.get('raw', 'unknown')}"


# ─────────────────────────────────────────
# QUICK TEST (text mode, no mic needed)
# ─────────────────────────────────────────

class BusinessZeroType(ZeroType):
    def __init__(self):
        super().__init__()
        self.n8n_webhook_url = os.getenv("ZEROTYPE_N8N_WEBHOOK_URL", "").strip()
        self.smtp_host = os.getenv("ZEROTYPE_SMTP_HOST", "").strip()
        self.smtp_port = int(os.getenv("ZEROTYPE_SMTP_PORT", "465") or "465")
        self.smtp_user = os.getenv("ZEROTYPE_SMTP_USER", "").strip()
        self.smtp_password = os.getenv("ZEROTYPE_SMTP_PASSWORD", "").strip()
        self.smtp_from = os.getenv("ZEROTYPE_SMTP_FROM", self.smtp_user).strip()
        self.smtp_tls = os.getenv("ZEROTYPE_SMTP_TLS", "0") == "1"
        requested_mode = os.getenv("ZEROTYPE_DELIVERY_MODE", "auto").strip().lower()
        if requested_mode in {"n8n", "smtp", "local"}:
            self.dispatch_mode = requested_mode
        elif self.n8n_webhook_url:
            self.dispatch_mode = "n8n"
        elif self.smtp_host and self.smtp_from:
            self.dispatch_mode = "smtp"
        else:
            self.dispatch_mode = "local"

    @staticmethod
    def _result(
        reply: str,
        status: str = "completed",
        draft: dict | None = None,
        dispatched: dict | None = None,
    ) -> dict:
        return {
            "reply": reply,
            "status": status,
            "draft": draft,
            "dispatched": dispatched,
        }

    def process_voice(self, audio_path: str, user_email: str = "demo@zerotype.ai") -> str:
        text = self._ensure_speech().transcribe(audio_path)
        print(f"[heard] {text}")
        result = self.process_text_rich(text, user_email=user_email)
        self._ensure_speech().speak(result["reply"])
        return result["reply"]

    def process_text(self, text: str, user_email: str = "demo@zerotype.ai") -> str:
        return self.process_text_rich(text, user_email=user_email)["reply"]

    def process_text_rich(self, text: str, user_email: str = "demo@zerotype.ai") -> dict:
        intent = self._extract_intent(text)
        print(f"[intent] {intent}")
        result = self._handle_intent(intent, text=text, user_email=user_email)
        print(f"[reply] {result['reply']}")
        return result

    @staticmethod
    def _clip_text(value: str, limit: int = 220) -> str:
        compact = re.sub(r"\s+", " ", value or "").strip()
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3].rstrip() + "..."

    def _build_email_preview(self, payload: dict) -> str:
        recipient = payload.get("resolved_recipient") or payload.get("recipient", "team")
        subject = payload.get("subject", "Business update")
        body = payload.get("body", "Please review the latest business update.")
        return (
            f"To: {recipient}\n"
            f"Subject: {subject}\n\n"
            f"{body}"
        )

    def _resolve_recipient(self, recipient: str, channel: str, user_email: str) -> tuple[str | None, dict | None]:
        recipient = (recipient or "").strip()
        if not recipient:
            return None, None
        if channel == "email" and "@" in recipient:
            return recipient, None
        contact = self.db.resolve_contact(recipient, channel=channel, user_email=user_email)
        if contact:
            return contact["value"], contact
        return None, None

    @staticmethod
    def _compute_next_retry(retry_count: int) -> str:
        minutes = min(30, 2 ** max(retry_count, 0))
        return (datetime.datetime.now() + datetime.timedelta(minutes=minutes)).isoformat()

    def _draft_status_reply(self, draft: dict) -> str:
        if draft.get("requires_resolution"):
            return (
                f"Draft {draft['id']} is waiting for a contact mapping for "
                f"{draft['payload'].get('recipient', 'the recipient')}. Add a contact, then retry or approve again."
            )
        return f"Draft {draft['id']} ready: {draft['summary']}. Review it and approve before dispatch."

    def _build_report_preview(self, payload: dict, user_email: str) -> str:
        report_type = payload.get("report_type", "status").title()
        audience = payload.get("audience", "stakeholders")
        topic = payload.get("topic", "business operations")
        tasks = self.db.get_tasks("all", user_email=user_email)[:3]
        notes = self.db.get_notes(3, user_email=user_email)
        task_lines = "\n".join(
            f"- {task['task']}" + (f" due {task['deadline']}" if task.get("deadline") else "")
            for task in tasks
        ) or "- No open tasks captured."
        note_lines = "\n".join(f"- {note['note']}" for note in notes) or "- No recent notes."
        return (
            f"# {report_type} Report\n\n"
            f"Audience: {audience}\n"
            f"Topic: {topic}\n\n"
            "## Highlights\n"
            f"- Primary focus area: {topic}\n"
            f"- Generated from current ZeroType workspace for {user_email}\n\n"
            "## Open Tasks\n"
            f"{task_lines}\n\n"
            "## Notes\n"
            f"{note_lines}\n"
        )

    def approve_draft(self, draft_id: int, user_email: str = "demo@zerotype.ai") -> dict:
        draft = self.db.get_draft(draft_id, user_email=user_email)
        if not draft:
            return self._result("That draft no longer exists.", status="not_found")
        if draft["status"] != "pending":
            return self._result(f"Draft {draft_id} is already {draft['status']}.", status=draft["status"], draft=draft)

        self.db.update_draft_status(draft_id, "approved", user_email=user_email)
        self.db.update_draft_delivery(draft_id, "approved", user_email=user_email)
        self.db.log_action(
            event_type=draft["intent"],
            status="approved",
            message=f"Draft {draft_id} approved.",
            user_email=user_email,
            draft_id=draft_id,
            detail=draft["payload"],
        )
        dispatched = self._dispatch_business_action(draft, user_email=user_email)
        return self._result(dispatched["message"], status=dispatched["status"], draft=dispatched["draft"], dispatched=dispatched)

    def reject_draft(self, draft_id: int, user_email: str = "demo@zerotype.ai") -> dict:
        draft = self.db.get_draft(draft_id, user_email=user_email)
        if not draft:
            return self._result("That draft no longer exists.", status="not_found")
        if draft["status"] != "pending":
            return self._result(f"Draft {draft_id} is already {draft['status']}.", status=draft["status"], draft=draft)

        rejected = self.db.update_draft_status(draft_id, "rejected", user_email=user_email)
        self.db.log_action(
            event_type=draft["intent"],
            status="rejected",
            message=f"Draft {draft_id} rejected by user.",
            user_email=user_email,
            draft_id=draft_id,
            detail=draft["payload"],
        )
        return self._result(f"Draft {draft_id} rejected. Nothing was dispatched.", status="rejected", draft=rejected)

    def retry_draft(self, draft_id: int, user_email: str = "demo@zerotype.ai") -> dict:
        draft = self.db.get_draft(draft_id, user_email=user_email)
        if not draft:
            return self._result("That draft no longer exists.", status="not_found")
        if draft["intent"] not in {"send_email", "generate_report"}:
            return self._result("Only business delivery drafts can be retried.", status="invalid")
        dispatched = self._dispatch_business_action(draft, user_email=user_email)
        return self._result(dispatched["message"], status=dispatched["status"], draft=dispatched["draft"], dispatched=dispatched)

    def _build_business_draft(self, intent: dict, raw_text: str, user_email: str) -> dict:
        action = intent.get("intent", "unknown")
        if action == "send_email":
            recipient = intent.get("recipient", "team")
            channel = intent.get("channel", "email")
            resolved_recipient, contact = self._resolve_recipient(recipient, channel, user_email)
            subject = intent.get("subject", "Business update")
            body = intent.get("body") or f"Sharing an update about {subject}."
            preview = self._build_email_preview({
                "recipient": recipient,
                "resolved_recipient": resolved_recipient,
                "subject": subject,
                "body": body,
            })
            payload = {
                "channel": channel,
                "recipient": recipient,
                "resolved_recipient": resolved_recipient,
                "contact": contact,
                "subject": subject,
                "body": body,
                "preview": preview,
                "requires_resolution": resolved_recipient is None,
            }
            summary = f"Email draft to {recipient}: {subject}"
        elif action == "generate_report":
            report_type = intent.get("report_type", "status")
            audience = intent.get("audience", "stakeholders")
            topic = intent.get("topic", "business operations")
            preview = self._build_report_preview(
                {"report_type": report_type, "audience": audience, "topic": topic, "format": intent.get("format", "markdown")},
                user_email=user_email,
            )
            payload = {
                "report_type": report_type,
                "audience": audience,
                "topic": topic,
                "format": intent.get("format", "markdown"),
                "preview": preview,
                "requires_resolution": False,
                "channel": "report",
            }
            summary = f"{report_type.title()} report for {audience} on {topic}"
        else:
            raise ValueError(f"Unsupported business intent: {action}")

        draft = self.db.create_draft(
            intent=action,
            summary=summary,
            payload=payload,
            raw_text=raw_text,
            dispatch_target=self.dispatch_mode,
            requires_confirmation=True,
            user_email=user_email,
        )
        self.db.log_action(
            event_type=action,
            status="drafted",
            message=f"Draft {draft['id']} created and awaiting approval.",
            user_email=user_email,
            draft_id=draft["id"],
            detail=payload,
        )
        return draft

    def _dispatch_business_action(self, draft: dict, user_email: str = "demo@zerotype.ai") -> dict:
        preview = draft["payload"].get("preview", "")
        payload = {
            "draft_id": draft["id"],
            "intent": draft["intent"],
            "summary": draft["summary"],
            "payload": draft.get("final_payload") or draft["payload"],
            "user_email": user_email,
            "source": "zerotype",
            "created_at": draft["created_at"],
        }
        adapter = draft.get("delivery_target") or draft.get("dispatch_target") or self.dispatch_mode
        if draft["intent"] == "generate_report" and adapter == "smtp":
            adapter = "n8n" if self.n8n_webhook_url else "local"
        final_payload = payload["payload"]
        if draft["intent"] == "send_email":
            resolved_recipient = final_payload.get("resolved_recipient")
            if not resolved_recipient:
                resolved_recipient, contact = self._resolve_recipient(final_payload.get("recipient", ""), final_payload.get("channel", "email"), user_email)
                final_payload = {
                    **final_payload,
                    "resolved_recipient": resolved_recipient,
                    "contact": contact,
                    "requires_resolution": resolved_recipient is None,
                }
                payload["payload"] = final_payload
            if final_payload.get("requires_resolution"):
                updated = self.db.update_draft_delivery(
                    draft["id"],
                    "resolution_required",
                    user_email=user_email,
                    delivery_error="Recipient could not be resolved to a real delivery address.",
                    final_payload=final_payload,
                    delivery_target=adapter,
                )
                self.db.create_delivery_attempt(
                    draft["id"],
                    adapter,
                    "resolution_required",
                    payload,
                    user_email=user_email,
                    error_text="Recipient resolution failed",
                )
                self.db.log_action(
                    event_type=draft["intent"],
                    status="resolution_required",
                    message=f"Draft {draft['id']} needs a contact mapping before delivery.",
                    user_email=user_email,
                    draft_id=draft["id"],
                    detail=final_payload,
                )
                return {
                    "status": "resolution_required",
                    "target": adapter,
                    "message": f"Draft {draft['id']} needs a contact mapping before it can be sent.",
                    "draft": updated,
                    "preview": self._clip_text(preview),
                }
        self.db.log_action(
            event_type=draft["intent"],
            status="dispatching",
            message=f"Dispatching draft {draft['id']} via {adapter}.",
            user_email=user_email,
            draft_id=draft["id"],
            detail=payload,
        )
        self.db.update_draft_delivery(
            draft["id"],
            "dispatching",
            user_email=user_email,
            delivery_target=adapter,
            resolved_recipient=final_payload.get("resolved_recipient"),
            final_payload=final_payload,
        )

        if adapter == "n8n" and self.n8n_webhook_url:
            request = urllib.request.Request(
                self.n8n_webhook_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=8) as response:
                    response_text = response.read().decode("utf-8", errors="ignore")
                self.db.create_delivery_attempt(
                    draft["id"],
                    adapter,
                    "sent",
                    payload,
                    user_email=user_email,
                    response_payload={"response": response_text[:500]},
                )
                updated = self.db.update_draft_delivery(
                    draft["id"],
                    "sent",
                    user_email=user_email,
                    delivery_target=adapter,
                    resolved_recipient=final_payload.get("resolved_recipient"),
                    final_payload=final_payload,
                    mark_sent=True,
                )
                updated = self.db.update_draft_status(draft["id"], "dispatched", user_email=user_email)
                self.db.log_action(
                    event_type=draft["intent"],
                    status="sent",
                    message=f"Draft {draft['id']} handed to n8n.",
                    user_email=user_email,
                    draft_id=draft["id"],
                    detail={"response": response_text[:500]},
                )
                return {
                    "status": "dispatched",
                    "target": "n8n",
                    "message": f"Approved and sent to n8n for execution: {draft['summary']}.",
                    "draft": updated,
                    "preview": self._clip_text(preview),
                }
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                next_retry_at = self._compute_next_retry(draft.get("retry_count", 0) + 1)
                self.db.create_delivery_attempt(
                    draft["id"],
                    adapter,
                    "failed",
                    payload,
                    user_email=user_email,
                    error_text=str(exc),
                    next_retry_at=next_retry_at,
                )
                self.db.update_draft_status(draft["id"], "failed", user_email=user_email)
                updated = self.db.update_draft_delivery(
                    draft["id"],
                    "failed",
                    user_email=user_email,
                    delivery_error=str(exc),
                    delivery_target=adapter,
                    resolved_recipient=final_payload.get("resolved_recipient"),
                    final_payload=final_payload,
                    increment_retry=True,
                )
                self.db.log_action(
                    event_type=draft["intent"],
                    status="failed",
                    message=f"n8n dispatch failed for draft {draft['id']}: {exc}",
                    user_email=user_email,
                    draft_id=draft["id"],
                    detail=payload,
                )
                return {
                    "status": "failed",
                    "target": "n8n",
                    "message": f"Approval saved, but n8n dispatch failed for draft {draft['id']}: {exc}",
                    "draft": updated,
                    "preview": self._clip_text(preview),
                }

        if adapter == "smtp":
            try:
                msg = MIMEText(final_payload.get("body", ""), "plain", "utf-8")
                msg["Subject"] = final_payload.get("subject", "Business update")
                msg["From"] = self.smtp_from
                msg["To"] = final_payload.get("resolved_recipient") or final_payload.get("recipient", "")
                if not all([self.smtp_host, self.smtp_from, self.smtp_user, self.smtp_password, msg["To"]]):
                    raise RuntimeError("SMTP is selected but SMTP configuration or recipient is incomplete.")
                if self.smtp_tls:
                    server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=10)
                    server.starttls()
                else:
                    server = smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=10)
                with server:
                    server.login(self.smtp_user, self.smtp_password)
                    server.send_message(msg)
                self.db.create_delivery_attempt(
                    draft["id"],
                    adapter,
                    "sent",
                    payload,
                    user_email=user_email,
                    response_payload={"recipient": msg["To"]},
                )
                self.db.update_draft_status(draft["id"], "dispatched", user_email=user_email)
                updated = self.db.update_draft_delivery(
                    draft["id"],
                    "sent",
                    user_email=user_email,
                    delivery_target=adapter,
                    resolved_recipient=msg["To"],
                    final_payload=final_payload,
                    mark_sent=True,
                )
                self.db.log_action(
                    event_type=draft["intent"],
                    status="sent",
                    message=f"Draft {draft['id']} sent via SMTP to {msg['To']}.",
                    user_email=user_email,
                    draft_id=draft["id"],
                    detail={"recipient": msg["To"], "subject": msg["Subject"]},
                )
                return {
                    "status": "sent",
                    "target": adapter,
                    "message": f"Draft {draft['id']} sent to {msg['To']}.",
                    "draft": updated,
                    "preview": self._clip_text(preview),
                }
            except (OSError, smtplib.SMTPException, RuntimeError) as exc:
                next_retry_at = self._compute_next_retry(draft.get("retry_count", 0) + 1)
                self.db.create_delivery_attempt(
                    draft["id"],
                    adapter,
                    "failed",
                    payload,
                    user_email=user_email,
                    error_text=str(exc),
                    next_retry_at=next_retry_at,
                )
                self.db.update_draft_status(draft["id"], "failed", user_email=user_email)
                updated = self.db.update_draft_delivery(
                    draft["id"],
                    "failed",
                    user_email=user_email,
                    delivery_error=str(exc),
                    delivery_target=adapter,
                    resolved_recipient=final_payload.get("resolved_recipient"),
                    final_payload=final_payload,
                    increment_retry=True,
                )
                self.db.log_action(
                    event_type=draft["intent"],
                    status="failed",
                    message=f"SMTP delivery failed for draft {draft['id']}: {exc}",
                    user_email=user_email,
                    draft_id=draft["id"],
                    detail=payload,
                )
                return {
                    "status": "failed",
                    "target": adapter,
                    "message": f"SMTP delivery failed for draft {draft['id']}: {exc}",
                    "draft": updated,
                    "preview": self._clip_text(preview),
                }

        updated = self.db.update_draft_status(draft["id"], "executed_local", user_email=user_email)
        self.db.create_delivery_attempt(
            draft["id"],
            adapter,
            "executed_local",
            payload,
            user_email=user_email,
            response_payload={"preview": self._clip_text(preview)},
        )
        local_message = (
            f"Local email ready for {final_payload.get('resolved_recipient') or final_payload.get('recipient', 'team')}."
            if draft["intent"] == "send_email"
            else f"Local {final_payload.get('report_type', 'status')} report generated."
        )
        updated = self.db.update_draft_delivery(
            draft["id"],
            "executed_local",
            user_email=user_email,
            delivery_target=adapter,
            resolved_recipient=final_payload.get("resolved_recipient"),
            final_payload=final_payload,
            mark_sent=True,
        )
        self.db.log_action(
            event_type=draft["intent"],
            status="executed_local",
            message=f"Draft {draft['id']} executed in local dispatcher mode.",
            user_email=user_email,
            draft_id=draft["id"],
            detail={**payload, "preview": preview, "local_message": local_message},
        )
        return {
            "status": "executed_local",
            "target": "local",
            "message": f"Approved and routed locally: {draft['summary']}. {local_message}",
            "draft": updated,
            "preview": self._clip_text(preview),
        }

    def _handle_intent(self, intent: dict, text: str = "", user_email: str = "demo@zerotype.ai") -> dict:
        action = intent.get("intent", "unknown")

        if action == "add_task":
            message = self.db.add_task(
                task=intent.get("task", "Unnamed task"),
                deadline=intent.get("deadline"),
                category=intent.get("category", "general"),
                user_email=user_email,
            )
            self.db.log_action("add_task", "completed", message, user_email=user_email, detail=intent)
            return self._result(message)

        if action == "set_reminder":
            message = self.db.add_task(
                task=intent.get("message") or intent.get("task") or "Reminder",
                deadline=intent.get("time"),
                category="reminder",
                user_email=user_email,
            )
            self.db.log_action("set_reminder", "completed", message, user_email=user_email, detail=intent)
            return self._result(message)

        if action == "view_tasks":
            filter_by = intent.get("filter", "all")
            tasks = self.db.get_tasks(filter_by, user_email=user_email)
            if not tasks:
                if filter_by == "all":
                    return self._result("You have no pending tasks. Great work!")
                return self._result(f"You have no tasks for {self._format_filter_name(filter_by)}.")
            items = self._summarize_tasks(tasks)
            count_label = "task" if len(tasks) == 1 else "tasks"
            if filter_by == "all":
                return self._result(f"You have {len(tasks)} {count_label}: {items}.")
            return self._result(f"You have {len(tasks)} {count_label} for {self._format_filter_name(filter_by)}: {items}.")

        if action == "mark_complete":
            message = self.db.mark_complete(intent.get("task", ""), user_email=user_email)
            self.db.log_action("mark_complete", "completed", message, user_email=user_email, detail=intent)
            return self._result(message)

        if action == "delete_task":
            message = self.db.delete_task(intent.get("task", ""), user_email=user_email)
            self.db.log_action("delete_task", "completed", message, user_email=user_email, detail=intent)
            return self._result(message)

        if action == "add_note":
            message = self.db.add_note(intent.get("note", ""), user_email=user_email)
            self.db.log_action("add_note", "completed", message, user_email=user_email, detail=intent)
            return self._result(message)

        if action in {"send_email", "generate_report"}:
            draft = self._build_business_draft(intent, raw_text=text, user_email=user_email)
            return self._result(
                self._draft_status_reply(draft),
                status="resolution_required" if draft.get("requires_resolution") else "awaiting_confirmation",
                draft=draft,
            )

        if action == "suggest":
            tasks = self.db.get_tasks("all", user_email=user_email)
            if self.slm is not None:
                try:
                    return self._result(self.slm.get_suggestion(tasks))
                except Exception as exc:
                    print(f"[warn] Suggestion model unavailable: {exc}")
            if not tasks:
                return self._result("You're all clear right now. Nice work.")
            next_task = sorted(tasks, key=self._rank_task)[0]
            return self._result(
                f"Focus on {next_task['task']} next." + (
                    f" It's due {next_task['deadline']}." if next_task.get("deadline") else ""
                )
            )

        if action == "morning_briefing":
            tasks = self.db.get_tasks("urgent", user_email=user_email)
            if tasks:
                if self.slm is not None:
                    try:
                        return self._result(f"Good morning! {self.slm.get_suggestion(tasks)}")
                    except Exception as exc:
                        print(f"[warn] Morning briefing model unavailable: {exc}")
                first_task = tasks[0]
                return self._result(
                    f"Good morning! Start with {first_task['task']}" + (
                        f" by {first_task['deadline']}." if first_task.get("deadline") else "."
                    )
                )
            return self._result("Good morning! You're all clear today!")

        return self._result(f"I didn't understand that. You said: {intent.get('raw', 'unknown')}", status="unknown")


ZeroType = BusinessZeroType


if __name__ == "__main__":
    print("=== ZeroType CLI Test ===")
    print("(Testing intent extraction without loading the full model)\n")

    # Test the DB independently
    db = TaskDB(":memory:")   # In-memory DB for testing
    print(db.add_task("Submit ML report", "Friday 11PM", "academic"))
    print(db.add_task("Team sync meeting", "today 3PM", "schedule"))
    print(db.get_tasks("all"))
    print(db.mark_complete("ML report"))
    print("[ok] Database working\n")

    print("To run the full pipeline:")
    print("  zt = ZeroType()")
    print("  zt.process_text('Add task submit ML report by Friday')")
