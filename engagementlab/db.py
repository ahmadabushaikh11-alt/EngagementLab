"""SQLite storage for the demo site. All engagement lives here, never on Padlet."""
import sqlite3
import threading
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_type TEXT,
    group_no INTEGER,
    like_flag INTEGER NOT NULL DEFAULT 0,
    comment_flag INTEGER NOT NULL DEFAULT 0,
    comment_text TEXT,
    processed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS likes (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id),
    source TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, text)
);
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    # ---------- generic helpers ----------
    def query(self, sql, args=()):
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def scalar(self, sql, args=()):
        with self._lock:
            row = self._conn.execute(sql, args).fetchone()
            return row[0] if row else None

    # ---------- users ----------
    def replace_users(self, users):
        with self._lock:
            self._conn.execute("DELETE FROM likes")
            self._conn.execute("DELETE FROM comments")
            self._conn.execute("DELETE FROM users")
            self._conn.executemany(
                "INSERT INTO users(user_id,name,name_type,group_no,like_flag,comment_flag,comment_text)"
                " VALUES(:user_id,:name,:name_type,:group_no,:like,:comment_flag,:comment_text)",
                users,
            )
            self._conn.commit()

    def insert_user(self, user):
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO users(user_id,name,name_type,group_no,like_flag,comment_flag,comment_text)"
                " VALUES(:user_id,:name,:name_type,:group_no,:like_flag,:comment_flag,:comment_text)",
                user,
            )
            self._conn.commit()

    def next_pending(self, limit):
        return self.query(
            "SELECT * FROM users WHERE processed=0 ORDER BY user_id LIMIT ?", (limit,)
        )

    def get_user(self, user_id):
        rows = self.query("SELECT * FROM users WHERE user_id=?", (user_id,))
        return rows[0] if rows else None

    # ---------- engagement ----------
    def add_like(self, user_id, source):
        """Returns True if added, False if this user already liked (duplicate)."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO likes(user_id,source,created_at) VALUES(?,?,?)",
                (user_id, source, now()),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def add_comment(self, user_id, text, source):
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO comments(user_id,text,source,created_at) VALUES(?,?,?,?)",
                (user_id, text, source, now()),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def mark_processed(self, user_id):
        with self._lock:
            self._conn.execute("UPDATE users SET processed=1 WHERE user_id=?", (user_id,))
            self._conn.commit()

    def reset_engagement(self):
        with self._lock:
            self._conn.execute("DELETE FROM likes")
            self._conn.execute("DELETE FROM comments")
            self._conn.execute("DELETE FROM logs")
            self._conn.execute("UPDATE users SET processed=0")
            self._conn.commit()

    # ---------- logs ----------
    def log(self, message, level="INFO"):
        with self._lock:
            self._conn.execute(
                "INSERT INTO logs(level,message,created_at) VALUES(?,?,?)", (level, message, now())
            )
            self._conn.commit()

    def recent_logs(self, limit=50):
        return self.query("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,))

    # ---------- stats ----------
    def stats(self):
        return {
            "users": self.scalar("SELECT COUNT(*) FROM users"),
            "processed": self.scalar("SELECT COUNT(*) FROM users WHERE processed=1"),
            "likes": self.scalar("SELECT COUNT(*) FROM likes"),
            "comments": self.scalar("SELECT COUNT(*) FROM comments"),
            "planned_likes": self.scalar("SELECT COUNT(*) FROM users WHERE like_flag=1"),
            "planned_comments": self.scalar("SELECT COUNT(*) FROM users WHERE comment_flag=1"),
            "by_source": self.query(
                "SELECT source, COUNT(*) AS n FROM likes GROUP BY source"
            ),
        }

    def recent_comments(self, limit=30):
        return self.query(
            "SELECT c.text, c.created_at, c.source, u.name FROM comments c "
            "JOIN users u ON u.user_id=c.user_id ORDER BY c.id DESC LIMIT ?",
            (limit,),
        )

    def close(self):
        with self._lock:
            self._conn.close()
