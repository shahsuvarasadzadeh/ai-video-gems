import os
import sqlite3
from datetime import datetime, timezone
from typing import Optional

DB_PATH = os.getenv("DATABASE_PATH", "app.db")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15.0, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL UNIQUE,
                username TEXT NOT NULL,
                full_name TEXT NOT NULL DEFAULT '',
                gems_balance INTEGER NOT NULL DEFAULT 0 CHECK (gems_balance >= 0),
                created_at TEXT NOT NULL
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gem_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                type TEXT NOT NULL CHECK (type IN ('purchase', 'spend', 'refund')),
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS video_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                image_url TEXT,
                model TEXT NOT NULL DEFAULT 'standard',
                duration INTEGER NOT NULL DEFAULT 5,
                gems_cost INTEGER NOT NULL CHECK (gems_cost > 0),
                status TEXT NOT NULL CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
                video_url TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )
    finally:
        conn.close()


def get_or_create_user(telegram_id: int, username: str, full_name: str) -> dict:
    """
    Hər Telegram istifadəçisini öz telegram_id-si ilə bazada tapır və ya ilk girişdə
    30 almaz xoş gəldin bonusu ilə avtomatik yaradır.
    """
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ).fetchone()

        if row:
            conn.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE id = ?",
                (username, full_name, row["id"]),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            conn.execute("COMMIT")
            return dict(updated)

        now = utc_now()
        cur = conn.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, gems_balance, created_at)
            VALUES (?, ?, ?, 30, ?)
            """,
            (telegram_id, username, full_name, now),
        )
        new_user_id = cur.lastrowid

        conn.execute(
            """
            INSERT INTO gem_transactions (user_id, amount, type, reason, created_at)
            VALUES (?, 30, 'purchase', 'Xoş gəldin bonusu (30 almaz)', ?)
            """,
            (new_user_id, now),
        )

        created = conn.execute("SELECT * FROM users WHERE id = ?", (new_user_id,)).fetchone()
        conn.execute("COMMIT")
        return dict(created)
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def get_user_by_id(user_id: int) -> Optional[dict]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def add_gems(user_id: int, amount: int, reason: str = "Almaz alışı (simulyasiya)") -> dict:
    if amount <= 0:
        raise ValueError("Almaz miqdarı müsbət olmalıdır.")

    conn = get_connection()
    try:
        now = utc_now()
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "UPDATE users SET gems_balance = gems_balance + ? WHERE id = ?",
            (amount, user_id),
        )
        if cur.rowcount == 0:
            conn.execute("ROLLBACK")
            raise ValueError("USER_NOT_FOUND")

        conn.execute(
            """
            INSERT INTO gem_transactions (user_id, amount, type, reason, created_at)
            VALUES (?, ?, 'purchase', ?, ?)
            """,
            (user_id, amount, reason, now),
        )
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.execute("COMMIT")
        return dict(user)
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def deduct_gems_and_create_job(
    user_id: int,
    prompt: str,
    image_url: Optional[str],
    model: str,
    duration: int,
    gems_cost: int,
) -> dict:
    conn = get_connection()
    try:
        now = utc_now()
        conn.execute("BEGIN IMMEDIATE")

        cur = conn.execute(
            """
            UPDATE users
            SET gems_balance = gems_balance - ?
            WHERE id = ? AND gems_balance >= ?
            """,
            (gems_cost, user_id, gems_cost),
        )
        if cur.rowcount == 0:
            user_exists = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
            conn.execute("ROLLBACK")
            if not user_exists:
                raise ValueError("USER_NOT_FOUND")
            raise ValueError("INSUFFICIENT_GEMS")

        job_cur = conn.execute(
            """
            INSERT INTO video_jobs (
                user_id, prompt, image_url, model, duration, gems_cost,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)
            """,
            (user_id, prompt, image_url, model, duration, gems_cost, now, now),
        )
        job_id = job_cur.lastrowid

        conn.execute(
            """
            INSERT INTO gem_transactions (user_id, amount, type, reason, created_at)
            VALUES (?, ?, 'spend', ?, ?)
            """,
            (user_id, -gems_cost, f"Video generasiyası (#{job_id} - {model}, {duration}s)", now),
        )

        job = conn.execute("SELECT * FROM video_jobs WHERE id = ?", (job_id,)).fetchone()
        conn.execute("COMMIT")
        return dict(job)
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def mark_job_processing(job_id: int) -> None:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE video_jobs
            SET status = 'processing', updated_at = ?
            WHERE id = ? AND status = 'queued'
            """,
            (utc_now(), job_id),
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def complete_job(job_id: int, video_url: str) -> None:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE video_jobs
            SET status = 'completed', video_url = ?, error_message = NULL, updated_at = ?
            WHERE id = ? AND status IN ('queued', 'processing')
            """,
            (video_url, utc_now(), job_id),
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def fail_job_and_refund(job_id: int, error_message: str) -> bool:
    conn = get_connection()
    try:
        now = utc_now()
        conn.execute("BEGIN IMMEDIATE")
        job = conn.execute(
            "SELECT user_id, gems_cost, status FROM video_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()

        if not job or job["status"] in ("completed", "failed"):
            conn.execute("ROLLBACK")
            return False

        conn.execute(
            """
            UPDATE video_jobs
            SET status = 'failed', error_message = ?, updated_at = ?
            WHERE id = ?
            """,
            (error_message[:500], now, job_id),
        )

        conn.execute(
            "UPDATE users SET gems_balance = gems_balance + ? WHERE id = ?",
            (job["gems_cost"], job["user_id"]),
        )

        conn.execute(
            """
            INSERT INTO gem_transactions (user_id, amount, type, reason, created_at)
            VALUES (?, ?, 'refund', ?, ?)
            """,
            (
                job["user_id"],
                job["gems_cost"],
                f"Xəta səbəbindən geri qaytarma (Video #{job_id})",
                now,
            ),
        )
        conn.execute("COMMIT")
        return True
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def get_job(job_id: int, user_id: int) -> Optional[dict]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM video_jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_jobs(user_id: int, limit: int = 25) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM video_jobs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_transactions(user_id: int, limit: int = 30) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM gem_transactions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
