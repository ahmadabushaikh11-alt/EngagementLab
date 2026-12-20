"""Read-only Padlet API client.

This module only performs GET requests. It has no function that creates
posts, comments or reactions, and it never receives simulation data.
"""
import re

import requests

API_BASE = "https://api.padlet.dev/v1"


def mask(secret):
    if not secret:
        return "(غير مضبوط)"
    return "•" * 8 + secret[-2:] if len(secret) > 6 else "•" * 8


def board_id_from_url(url):
    """padlet.com/user/title-<boardid>/wish/<postid> -> (board_id, post_id) best guess."""
    m = re.search(r"padlet\.com/[^/]+/([^/?#]+)", url or "")
    board = post = None
    if m:
        slug = m.group(1)
        board = slug.rsplit("-", 1)[-1]
    p = re.search(r"/wish/([A-Za-z0-9]+)", url or "")
    if p:
        post = p.group(1)
    return board, post


class PadletClient:
    def __init__(self, api_key, timeout=15, session=None):
        self._api_key = api_key  # never logged or returned
        self.timeout = timeout
        self.session = session or requests.Session()

    def _get(self, path, params=None):
        if not self._api_key:
            return None, "مفتاح PADLET_API_KEY غير موجود في ملف .env"
        try:
            r = self.session.get(
                f"{API_BASE}{path}",
                headers={"X-API-KEY": self._api_key, "Accept": "application/vnd.api+json"},
                params=params,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            return None, f"فشل الاتصال بـ Padlet: {type(exc).__name__}"
        if r.status_code == 401:
            return None, "المفتاح غير صالح (401)"
        if r.status_code == 403:
            return None, "لا تملك صلاحية أدمن على هذا البورد (403)"
        if r.status_code == 404:
            return None, "البورد غير موجود (404) — تأكد من Board ID"
        if not r.ok:
            return None, f"خطأ من Padlet: {r.status_code}"
        try:
            return r.json(), None
        except ValueError:
            return None, "رد Padlet ليس JSON"

    def test_connection(self, board_id, post_id=None):
        report = {"ok": False, "board_id": board_id, "post_id": post_id,
                  "board_title": None, "post_found": None, "posts_count": None, "error": None}
        if not board_id:
            report["error"] = "PADLET_BOARD_ID غير مضبوط"
            return report
        data, err = self._get(f"/boards/{board_id}", params={"include": "posts"})
        if err:
            report["error"] = err
            return report
        board = (data or {}).get("data") or {}
        attrs = board.get("attributes") or {}
        report["board_title"] = attrs.get("title")
        posts = [i for i in (data.get("included") or []) if i.get("type") == "post"]
        report["posts_count"] = len(posts)
        if post_id:
            report["post_found"] = any(
                post_id == p.get("id") or post_id in str(p.get("attributes", {}).get("webUrl", ""))
                for p in posts
            )
        report["ok"] = True
        return report
