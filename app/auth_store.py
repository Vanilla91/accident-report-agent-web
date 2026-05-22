"""Local account and report history store."""
from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.config import BASE_DIR

DB_PATH = BASE_DIR / "app_data.sqlite3"
ROLES = {"super_admin", "admin", "user"}
SUPER_ADMIN_USERNAME = "yifan_he"
SUPER_ADMIN_PASSWORD = "kingstorm1！"


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _db(db_path: Path | None = None):
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    expected = hash_password(password, bytes.fromhex(salt_hex)).split("$", 2)[2]
    return hmac.compare_digest(expected, digest_hex)


def init_db(db_path: Path | None = None) -> None:
    with _db(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                report_title TEXT NOT NULL DEFAULT '',
                generated_by TEXT NOT NULL,
                template_filename TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shared_templates (
                filename TEXT PRIMARY KEY,
                uploaded_by TEXT NOT NULL DEFAULT '',
                uploaded_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS accident_records (
                report_filename TEXT PRIMARY KEY,
                report_title TEXT NOT NULL DEFAULT '',
                generated_by TEXT NOT NULL DEFAULT '',
                template_filename TEXT NOT NULL DEFAULT '',
                disassembly_time TEXT NOT NULL DEFAULT '',
                fault_line TEXT NOT NULL DEFAULT '',
                fault_time TEXT NOT NULL DEFAULT '',
                commissioning_time TEXT NOT NULL DEFAULT '',
                line_fault_count TEXT NOT NULL DEFAULT '',
                cable_environment TEXT NOT NULL DEFAULT '',
                fault_cause TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(reports)").fetchall()
        }
        if "report_title" not in columns:
            conn.execute("ALTER TABLE reports ADD COLUMN report_title TEXT NOT NULL DEFAULT ''")
        row = conn.execute(
            "SELECT username FROM users WHERE username = ?",
            (SUPER_ADMIN_USERNAME,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, is_active, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (
                    SUPER_ADMIN_USERNAME,
                    hash_password(SUPER_ADMIN_PASSWORD),
                    "super_admin",
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )


def authenticate(username: str, password: str, db_path: Path | None = None) -> dict | None:
    init_db(db_path)
    with _db(db_path) as conn:
        row = conn.execute(
            "SELECT username, password_hash, role, is_active FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()
    if row is None or not row["is_active"]:
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return {"username": row["username"], "role": row["role"]}


def create_user(
    username: str,
    password: str,
    role: str,
    creator_role: str,
    db_path: Path | None = None,
) -> tuple[bool, str]:
    init_db(db_path)
    username = username.strip()
    if not username:
        return False, "用户名不能为空"
    if len(password) < 6:
        return False, "密码长度至少 6 位"
    if role not in ROLES:
        return False, "角色无效"
    if creator_role == "admin" and role != "user":
        return False, "管理员只能新建普通账号"
    if creator_role not in {"super_admin", "admin"}:
        return False, "无权新建账号"

    try:
        with _db(db_path) as conn:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, is_active, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (
                    username,
                    hash_password(password),
                    role,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
        return True, "账号创建成功"
    except sqlite3.IntegrityError:
        return False, "用户名已存在"


def list_users(db_path: Path | None = None) -> list[dict]:
    init_db(db_path)
    with _db(db_path) as conn:
        rows = conn.execute(
            "SELECT username, role, is_active, created_at FROM users ORDER BY created_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def update_user_role(username: str, role: str, db_path: Path | None = None) -> tuple[bool, str]:
    init_db(db_path)
    if role not in {"admin", "user"}:
        return False, "只能设置为管理员或普通账号"
    if username == SUPER_ADMIN_USERNAME:
        return False, "不能修改超管权限"
    with _db(db_path) as conn:
        conn.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
    return True, "权限已更新"


def set_user_active(username: str, is_active: bool, db_path: Path | None = None) -> tuple[bool, str]:
    init_db(db_path)
    if username == SUPER_ADMIN_USERNAME:
        return False, "不能停用超管账号"
    with _db(db_path) as conn:
        conn.execute(
            "UPDATE users SET is_active = ? WHERE username = ?",
            (1 if is_active else 0, username),
        )
    return True, "账号状态已更新"


def record_report(
    filename: str,
    generated_by: str,
    template_filename: str = "",
    report_title: str = "",
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with _db(db_path) as conn:
        if report_title:
            conn.execute("DELETE FROM reports WHERE report_title = ?", (report_title,))
        conn.execute(
            """
            INSERT INTO reports (filename, report_title, generated_by, template_filename, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                filename,
                report_title,
                generated_by or "unknown",
                template_filename,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )


def list_reports(db_path: Path | None = None) -> list[dict]:
    init_db(db_path)
    with _db(db_path) as conn:
        rows = conn.execute(
            """
                SELECT id, filename, report_title, generated_by, template_filename, created_at
            FROM reports
            ORDER BY created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def record_shared_template(
    filename: str,
    uploaded_by: str,
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with _db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO shared_templates (filename, uploaded_by, uploaded_at)
            VALUES (?, ?, ?)
            ON CONFLICT(filename) DO UPDATE SET
                uploaded_by = excluded.uploaded_by,
                uploaded_at = excluded.uploaded_at
            """,
            (
                filename,
                uploaded_by or "unknown",
                datetime.now().isoformat(timespec="seconds"),
            ),
        )


def list_shared_templates(db_path: Path | None = None) -> list[dict]:
    init_db(db_path)
    with _db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT filename, uploaded_by, uploaded_at
            FROM shared_templates
            ORDER BY uploaded_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def delete_shared_template_record(filename: str, db_path: Path | None = None) -> None:
    init_db(db_path)
    with _db(db_path) as conn:
        conn.execute("DELETE FROM shared_templates WHERE filename = ?", (filename,))


def record_accident_metadata(
    report_filename: str,
    report_title: str,
    generated_by: str,
    template_filename: str,
    metadata: dict[str, str],
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with _db(db_path) as conn:
        if report_title:
            conn.execute(
                "DELETE FROM accident_records WHERE report_title = ? AND report_filename != ?",
                (report_title, report_filename),
            )
        conn.execute(
            """
            INSERT INTO accident_records (
                report_filename,
                report_title,
                generated_by,
                template_filename,
                disassembly_time,
                fault_line,
                fault_time,
                commissioning_time,
                line_fault_count,
                cable_environment,
                fault_cause,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_filename) DO UPDATE SET
                report_title = excluded.report_title,
                generated_by = excluded.generated_by,
                template_filename = excluded.template_filename,
                disassembly_time = excluded.disassembly_time,
                fault_line = excluded.fault_line,
                fault_time = excluded.fault_time,
                commissioning_time = excluded.commissioning_time,
                line_fault_count = excluded.line_fault_count,
                cable_environment = excluded.cable_environment,
                fault_cause = excluded.fault_cause,
                created_at = excluded.created_at
            """,
            (
                report_filename,
                report_title,
                generated_by or "unknown",
                template_filename,
                metadata.get("解体时间", ""),
                metadata.get("故障线路", ""),
                metadata.get("故障时间", ""),
                metadata.get("投运时间", ""),
                metadata.get("所属线路故障次数", ""),
                metadata.get("电缆运行环境", ""),
                metadata.get("电缆故障原因", ""),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )


def list_accident_metadata(db_path: Path | None = None) -> list[dict]:
    init_db(db_path)
    with _db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                report_filename,
                report_title,
                generated_by,
                template_filename,
                disassembly_time,
                fault_line,
                fault_time,
                commissioning_time,
                line_fault_count,
                cable_environment,
                fault_cause,
                created_at
            FROM accident_records
            ORDER BY created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


init_db()
