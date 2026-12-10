
import sqlite3
import os
from datetime import datetime, timezone

DB_PATH = os.getenv("DB_PATH", "guard.db")

def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    with connect() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS chats (
            chat_id INTEGER PRIMARY KEY,
            title TEXT,
            chat_type TEXT,
            added_at TEXT
        )
        """)
        db.execute("""
        CREATE TABLE IF NOT EXISTS warnings (
            chat_id INTEGER,
            user_id INTEGER,
            count INTEGER DEFAULT 0,
            PRIMARY KEY(chat_id, user_id)
        )
        """)
        db.execute("""
        CREATE TABLE IF NOT EXISTS global_admins (
            user_id INTEGER PRIMARY KEY
        )
        """)
        db.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            actor_id INTEGER,
            action TEXT,
            target_id INTEGER,
            created_at TEXT
        )
        """)

def save_chat(chat):
    with connect() as db:
        db.execute("""
        INSERT INTO chats(chat_id, title, chat_type, added_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(chat_id) DO UPDATE SET
        title=excluded.title,
        chat_type=excluded.chat_type
        """, (
            chat.id, chat.title or str(chat.id), chat.type,
            datetime.now(timezone.utc).isoformat()
        ))

def get_chats():
    with connect() as db:
        return db.execute(
            "SELECT * FROM chats ORDER BY added_at DESC"
        ).fetchall()

def remove_chat(chat_id):
    with connect() as db:
        db.execute("DELETE FROM chats WHERE chat_id=?", (chat_id,))

def add_warning(chat_id, user_id):
    with connect() as db:
        db.execute("""
        INSERT INTO warnings(chat_id, user_id, count)
        VALUES (?, ?, 1)
        ON CONFLICT(chat_id, user_id)
        DO UPDATE SET count=count+1
        """, (chat_id, user_id))
        row = db.execute("""
        SELECT count FROM warnings
        WHERE chat_id=? AND user_id=?
        """, (chat_id, user_id)).fetchone()
        return row["count"]

def get_warnings(chat_id, user_id):
    with connect() as db:
        row = db.execute("""
        SELECT count FROM warnings
        WHERE chat_id=? AND user_id=?
        """, (chat_id, user_id)).fetchone()
        return row["count"] if row else 0

def clear_warnings(chat_id, user_id):
    with connect() as db:
        db.execute("""
        DELETE FROM warnings WHERE chat_id=? AND user_id=?
        """, (chat_id, user_id))

def add_global_admin(user_id):
    with connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO global_admins VALUES (?)",
            (user_id,)
        )

def remove_global_admin(user_id):
    with connect() as db:
        db.execute(
            "DELETE FROM global_admins WHERE user_id=?",
            (user_id,)
        )

def is_global_admin(user_id):
    with connect() as db:
        return db.execute(
            "SELECT 1 FROM global_admins WHERE user_id=?",
            (user_id,)
        ).fetchone() is not None

def list_global_admins():
    with connect() as db:
        return db.execute(
            "SELECT user_id FROM global_admins"
        ).fetchall()

def log_action(chat_id, actor_id, action, target_id=None):
    with connect() as db:
        db.execute("""
        INSERT INTO logs(chat_id, actor_id, action, target_id, created_at)
        VALUES (?, ?, ?, ?, ?)
        """, (
            chat_id, actor_id, action, target_id,
            datetime.now(timezone.utc).isoformat()
        ))

def get_logs(limit=20):
    with connect() as db:
        return db.execute("""
        SELECT * FROM logs ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()
