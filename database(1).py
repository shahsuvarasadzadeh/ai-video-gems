import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

DB_PATH = os.getenv("DATABASE_PATH", "app.db")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    parent = Path(DB_PATH).parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20.0, isolation_level=None, check_same_thread=False)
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
                type TEXT NOT NULL CHECK (type IN ('purchase', 'spend', 'refund', 'bonus', 'admin')),
                reason TEXT NOT NULL,
                order_code TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS generation_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                job_type TEXT NOT NULL DEFAULT 'image' CHECK (job_type IN ('image', 'video')),
                template_id TEXT NOT NULL DEFAULT 'custom_image',
                template_title TEXT NOT NULL DEFAULT 'Sərbəst Prompt',
                prompt TEXT NOT NULL,
                quality TEXT NOT NULL DEFAULT 'standard',
                aspect_ratio TEXT NOT NULL DEFAULT '1:1',
                has_input_photo INTEGER NOT NULL DEFAULT 0,
                model_used TEXT NOT NULL DEFAULT 'gemini',
                gems_cost INTEGER NOT NULL CHECK (gems_cost > 0),
                status TEXT NOT NULL CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
                result_url TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS payment_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_code TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                pack_id TEXT NOT NULL,
                pack_title TEXT NOT NULL,
                gems_amount INTEGER NOT NULL CHECK (gems_amount > 0),
                payment_method TEXT NOT NULL CHECK (payment_method IN ('telegram_stars', 'ton_wallet', 'test')),
                currency TEXT NOT NULL,
                price_amount REAL NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('pending', 'awaiting_review', 'paid', 'failed', 'cancelled')),
                external_charge_id TEXT UNIQUE,
                invoice_url TEXT,
                sender_note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )
    finally:
        conn.close()


def get_or_create_user(
    telegram_id: int,
    username: str,
    full_name: str,
    welcome_bonus: int = 15,
) -> dict:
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
        bonus = max(0, int(welcome_bonus))
        cur = conn.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, gems_balance, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (telegram_id, username, full_name, bonus, now),
        )
        new_user_id = cur.lastrowid

        if bonus > 0:
            conn.execute(
                """
                INSERT INTO gem_transactions (user_id, amount, type, reason, created_at)
                VALUES (?, ?, 'bonus', ?, ?)
                """,
                (new_user_id, bonus, f"Xoş gəldin hədiyyəsi (+{bonus} almaz)", now),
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


def add_gems_direct(
    user_id: int,
    amount: int,
    tx_type: str,
    reason: str,
    order_code: Optional[str] = None,
) -> dict:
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
            INSERT INTO gem_transactions (user_id, amount, type, reason, order_code, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, amount, tx_type, reason, order_code, now),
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
    job_type: str,
    template_id: str,
    template_title: str,
    prompt: str,
    quality: str,
    aspect_ratio: str,
    has_input_photo: bool,
    model_used: str,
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
            exists = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
            conn.execute("ROLLBACK")
            if not exists:
                raise ValueError("USER_NOT_FOUND")
            raise ValueError("INSUFFICIENT_GEMS")

        job_cur = conn.execute(
            """
            INSERT INTO generation_jobs (
                user_id, job_type, template_id, template_title, prompt,
                quality, aspect_ratio, has_input_photo, model_used, gems_cost,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
            """,
            (
                user_id,
                job_type,
                template_id,
                template_title,
                prompt,
                quality,
                aspect_ratio,
                1 if has_input_photo else 0,
                model_used,
                gems_cost,
                now,
                now,
            ),
        )
        job_id = job_cur.lastrowid

        conn.execute(
            """
            INSERT INTO gem_transactions (user_id, amount, type, reason, created_at)
            VALUES (?, ?, 'spend', ?, ?)
            """,
            (
                user_id,
                -gems_cost,
                f"{template_title} (#{job_id} • {aspect_ratio})",
                now,
            ),
        )

        job = conn.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,)).fetchone()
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
            UPDATE generation_jobs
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


def complete_job(job_id: int, result_url: str, model_used: Optional[str] = None) -> None:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if model_used:
            conn.execute(
                """
                UPDATE generation_jobs
                SET status = 'completed', result_url = ?, model_used = ?, error_message = NULL, updated_at = ?
                WHERE id = ? AND status IN ('queued', 'processing')
                """,
                (result_url, model_used, utc_now(), job_id),
            )
        else:
            conn.execute(
                """
                UPDATE generation_jobs
                SET status = 'completed', result_url = ?, error_message = NULL, updated_at = ?
                WHERE id = ? AND status IN ('queued', 'processing')
                """,
                (result_url, utc_now(), job_id),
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
            "SELECT user_id, gems_cost, status, template_title FROM generation_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()

        if not job or job["status"] in ("completed", "failed"):
            conn.execute("ROLLBACK")
            return False

        conn.execute(
            """
            UPDATE generation_jobs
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
                f"Xəta geri qaytarması: {job['template_title']} (#{job_id})",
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
            "SELECT * FROM generation_jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_jobs(user_id: int, limit: int = 30) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM generation_jobs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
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


# ---------------- PAYMENT ORDERS ----------------

def generate_order_code(user_id: int) -> str:
    token = secrets.token_hex(2).upper()
    stamp = secrets.randbelow(9000) + 1000
    return f"VG-{user_id}-{stamp}{token}"


def create_payment_order(
    user_id: int,
    pack_id: str,
    pack_title: str,
    gems_amount: int,
    payment_method: str,
    currency: str,
    price_amount: float,
    invoice_url: Optional[str] = None,
) -> dict:
    conn = get_connection()
    try:
        now = utc_now()
        order_code = generate_order_code(user_id)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO payment_orders (
                order_code, user_id, pack_id, pack_title, gems_amount,
                payment_method, currency, price_amount, status,
                invoice_url, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
            """,
            (
                order_code,
                user_id,
                pack_id,
                pack_title,
                gems_amount,
                payment_method,
                currency,
                price_amount,
                invoice_url,
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ?",
            (order_code,),
        ).fetchone()
        conn.execute("COMMIT")
        return dict(row)
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def set_order_invoice_url(order_code: str, invoice_url: str) -> None:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE payment_orders SET invoice_url = ?, updated_at = ? WHERE order_code = ?",
            (invoice_url, utc_now(), order_code),
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def get_order_by_code(order_code: str) -> Optional[dict]:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT po.*, u.telegram_id, u.username, u.full_name
            FROM payment_orders po
            JOIN users u ON u.id = po.user_id
            WHERE po.order_code = ?
            """,
            (order_code,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_orders_for_user(user_id: int, limit: int = 20) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM payment_orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def mark_ton_order_awaiting_review(order_code: str, user_id: int, sender_note: str) -> dict:
    conn = get_connection()
    try:
        now = utc_now()
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ? AND user_id = ?",
            (order_code, user_id),
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            raise ValueError("ORDER_NOT_FOUND")
        if row["status"] == "paid":
            conn.execute("ROLLBACK")
            return dict(row)

        conn.execute(
            """
            UPDATE payment_orders
            SET status = 'awaiting_review', sender_note = ?, updated_at = ?
            WHERE order_code = ?
            """,
            (sender_note[:300], now, order_code),
        )
        updated = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ?",
            (order_code,),
        ).fetchone()
        conn.execute("COMMIT")
        return dict(updated)
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def mark_order_status(order_code: str, new_status: str) -> Optional[dict]:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ?",
            (order_code,),
        ).fetchone()
        if not row or row["status"] == "paid":
            conn.execute("ROLLBACK")
            return dict(row) if row else None

        conn.execute(
            "UPDATE payment_orders SET status = ?, updated_at = ? WHERE order_code = ?",
            (new_status, utc_now(), order_code),
        )
        updated = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ?",
            (order_code,),
        ).fetchone()
        conn.execute("COMMIT")
        return dict(updated)
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def mark_order_paid_and_credit_gems(
    order_code: str,
    external_charge_id: Optional[str] = None,
    reason_prefix: str = "Ödəniş təsdiqləndi",
) -> tuple[bool, Optional[dict], Optional[dict]]:
    """
    İdempotent əməliyyat: eyni sifariş və ya charge_id iki dəfə gələrsə almazı ikinci dəfə yazmır.
    Qaytarır: (newly_credited, order_dict, updated_user_dict)
    """
    conn = get_connection()
    try:
        now = utc_now()
        conn.execute("BEGIN IMMEDIATE")

        order = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ?",
            (order_code,),
        ).fetchone()
        if not order:
            conn.execute("ROLLBACK")
            return False, None, None

        if order["status"] == "paid":
            user = conn.execute("SELECT * FROM users WHERE id = ?", (order["user_id"],)).fetchone()
            conn.execute("ROLLBACK")
            return False, dict(order), dict(user) if user else None

        if external_charge_id:
            dup = conn.execute(
                "SELECT id FROM payment_orders WHERE external_charge_id = ?",
                (external_charge_id,),
            ).fetchone()
            if dup:
                conn.execute("ROLLBACK")
                return False, dict(order), None

        conn.execute(
            """
            UPDATE payment_orders
            SET status = 'paid', external_charge_id = ?, updated_at = ?
            WHERE order_code = ?
            """,
            (external_charge_id, now, order_code),
        )

        conn.execute(
            "UPDATE users SET gems_balance = gems_balance + ? WHERE id = ?",
            (order["gems_amount"], order["user_id"]),
        )

        conn.execute(
            """
            INSERT INTO gem_transactions (user_id, amount, type, reason, order_code, created_at)
            VALUES (?, ?, 'purchase', ?, ?, ?)
            """,
            (
                order["user_id"],
                order["gems_amount"],
                f"{reason_prefix}: {order['pack_title']} ({order_code})",
                order_code,
                now,
            ),
        )

        updated_order = conn.execute(
            "SELECT * FROM payment_orders WHERE order_code = ?",
            (order_code,),
        ).fetchone()
        updated_user = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (order["user_id"],),
        ).fetchone()
        conn.execute("COMMIT")
        return True, dict(updated_order), dict(updated_user) if updated_user else None
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
