"""Simulation engine: replays the Excel rows as likes/comments on the demo post.

Completely separate from the Padlet module; it only writes to the local SQLite DB.
"""
import threading
import time


class SimulationEngine:
    def __init__(self, db, batch_size=50, delay_seconds=0.2):
        self.db = db
        self.batch_size = batch_size
        self.delay_seconds = delay_seconds
        self._thread = None
        self._stop = threading.Event()
        self.state = "idle"  # idle | running | stopped | finished
        self.started_at = None
        self.finished_at = None
        self.duplicates_blocked = 0

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return False, "المحاكاة شغالة أصلاً"
        if not self.db.scalar("SELECT COUNT(*) FROM users"):
            return False, "استورد ملف الإكسل أولاً"
        self._stop.clear()
        self.state = "running"
        self.started_at = time.time()
        self.finished_at = None
        self.db.log("بدء المحاكاة")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True, "بدأت المحاكاة"

    def stop(self):
        if not self.running:
            return False, "المحاكاة مش شغالة"
        self._stop.set()
        self._thread.join(timeout=5)
        self.state = "stopped"
        self.db.log("إيقاف المحاكاة يدوياً", "WARN")
        return True, "توقفت المحاكاة"

    def reset(self):
        if self.running:
            self._stop.set()
            self._thread.join(timeout=5)
        self.db.reset_engagement()
        self.state = "idle"
        self.started_at = self.finished_at = None
        self.duplicates_blocked = 0
        self.db.log("إعادة ضبط: تم مسح كل اللايكات والكومنتات")
        return True, "تمت إعادة الضبط"

    def process_user(self, user, source="simulation"):
        """Apply one user's planned engagement. Shared by the engine and the n8n API."""
        result = {"like": False, "comment": False, "duplicate": False}
        if user["like_flag"]:
            if self.db.add_like(user["user_id"], source):
                result["like"] = True
            else:
                result["duplicate"] = True
                self.duplicates_blocked += 1
        if user["comment_flag"] and user["comment_text"]:
            result["comment"] = self.db.add_comment(user["user_id"], user["comment_text"], source)
        self.db.mark_processed(user["user_id"])
        return result

    def _run(self):
        try:
            while not self._stop.is_set():
                batch = self.db.next_pending(self.batch_size)
                if not batch:
                    self.state = "finished"
                    self.finished_at = time.time()
                    s = self.db.stats()
                    self.db.log(
                        f"انتهت المحاكاة: {s['likes']} لايك، {s['comments']} كومنت، "
                        f"{self.duplicates_blocked} لايك مكرر تم منعه"
                    )
                    return
                for user in batch:
                    self.process_user(user)
                processed = self.db.scalar("SELECT COUNT(*) FROM users WHERE processed=1")
                if processed % 500 < self.batch_size:
                    self.db.log(f"تمت معالجة {processed} مستخدم")
                if self.delay_seconds:
                    self._stop.wait(self.delay_seconds)
        except Exception as exc:  # keep the app alive, record the failure
            self.state = "stopped"
            self.db.log(f"خطأ أثناء المحاكاة: {exc}", "ERROR")

    def status(self):
        s = self.db.stats()
        total = s["users"] or 0
        elapsed = None
        if self.started_at:
            elapsed = round((self.finished_at or time.time()) - self.started_at, 1)
        return {
            "state": "running" if self.running else self.state,
            "progress": round(100 * s["processed"] / total, 1) if total else 0,
            "elapsed_seconds": elapsed,
            "duplicates_blocked": self.duplicates_blocked,
            **s,
        }
