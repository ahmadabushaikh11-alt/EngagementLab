import os
import sys
import time

import openpyxl
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["ENGAGEMENTLAB_NO_AUTOAPP"] = "1"

from app import create_app  # noqa: E402
from engagementlab.excel_loader import SHEET_NAME, load_users  # noqa: E402
from engagementlab.padlet_client import PadletClient, board_id_from_url, mask  # noqa: E402

REAL_XLSX = os.path.join(ROOT, "users.xlsx")
TOKEN = "test-token-123"


def make_xlsx(path, rows, sheet=SHEET_NAME):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(["title row"])
    ws.append(["id", "name", "type", "group", "like", "comment", "text"])
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


@pytest.fixture
def small_xlsx(tmp_path):
    rows = [[f"U{i:04d}", f"user {i}", "اسم الأب", 1, 1, 1 if i % 5 == 0 else 0,
             "تعليق" if i % 5 == 0 else None] for i in range(1, 51)]
    return make_xlsx(tmp_path / "small.xlsx", rows)


@pytest.fixture
def app(tmp_path, small_xlsx):
    a = create_app({"DATABASE": str(tmp_path / "t.db"), "EXCEL_FILE": str(small_xlsx),
                    "SIM_DELAY_SECONDS": 0, "SIM_BATCH_SIZE": 10, "N8N_TOKEN": TOKEN,
                    "PADLET_API_KEY": "secret-key-xyz"})
    yield a
    a.extensions["engine"].reset()


@pytest.fixture
def client(app):
    return app.test_client()


def j(client, url, **kw):
    return client.post(url, headers={"Accept": "application/json"}, **kw)


def wait_finished(client, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        s = client.get("/api/status").get_json()
        if s["state"] == "finished":
            return s
        time.sleep(0.05)
    raise AssertionError("simulation did not finish")


# ---------------- Excel ----------------
@pytest.mark.skipif(not os.path.exists(REAL_XLSX), reason="real file not present")
def test_real_file_matches_expected():
    r = load_users(REAL_XLSX)
    s = r.summary()
    assert r.ok and s["matches_expected"]
    assert (s["users"], s["likes"], s["comments"]) == (5000, 5000, 1000)


def test_duplicate_ids_detected(tmp_path):
    p = make_xlsx(tmp_path / "d.xlsx", [["U1", "a", "", 1, 1, 0, None], ["U1", "b", "", 1, 1, 0, None]])
    r = load_users(p)
    assert not r.ok and r.duplicates[0]["user_id"] == "U1"


def test_wrong_sheet_and_missing_file(tmp_path):
    p = make_xlsx(tmp_path / "w.xlsx", [["U1", "a", "", 1, 1, 0, None]], sheet="Other")
    assert load_users(p).errors
    assert load_users(tmp_path / "nope.xlsx").errors


def test_invalid_flag_reported(tmp_path):
    p = make_xlsx(tmp_path / "f.xlsx", [["U1", "a", "", 1, "yes", 0, None]])
    assert load_users(p).errors


# ---------------- Simulation ----------------
def test_full_simulation(client):
    assert j(client, "/import").get_json()["ok"]
    assert j(client, "/start").status_code == 200
    s = wait_finished(client)
    assert s["likes"] == 50 and s["comments"] == 10 and s["progress"] == 100


def test_no_duplicate_likes(app, client):
    j(client, "/import")
    db, engine = app.extensions["db"], app.extensions["engine"]
    user = db.get_user("U0001")
    assert engine.process_user(user)["like"] is True
    assert engine.process_user(user)["duplicate"] is True
    assert db.stats()["likes"] == 1


def test_stop_and_reset(app, client):
    app.extensions["engine"].delay_seconds = 0.2
    j(client, "/import")
    j(client, "/start")
    time.sleep(0.1)
    assert j(client, "/stop").status_code == 200
    assert client.get("/api/status").get_json()["state"] == "stopped"
    j(client, "/reset")
    s = client.get("/api/status").get_json()
    assert s["likes"] == 0 and s["comments"] == 0 and s["processed"] == 0 and s["users"] == 50


def test_start_without_import(client):
    assert j(client, "/start").status_code == 409


# ---------------- n8n endpoint ----------------
def test_n8n_requires_token(client):
    r = client.post("/api/n8n/engagement", json={"user_id": "X", "name": "x", "like": 1})
    assert r.status_code == 401


def test_n8n_adds_and_blocks_duplicates(client):
    h = {"X-API-Token": TOKEN}
    item = {"user_id": "N1", "name": "n8n user", "like": 1, "comment_flag": 1, "comment_text": "hi"}
    r = client.post("/api/n8n/engagement", json={"items": [item, item]}, headers=h).get_json()
    assert r["likes_added"] == 1 and r["duplicates"] == 1 and r["comments_added"] == 1


def test_n8n_accepts_arabic_headers(client):
    h = {"X-API-Token": TOKEN}
    item = {"المعرّف": "U0009", "الاسم التجريبي": "س", "الإعجابات": 1, "التعليقات": 0}
    r = client.post("/api/n8n/engagement", json=item, headers=h).get_json()
    assert r["likes_added"] == 1


# ---------------- Padlet (read-only) ----------------
class FakeResp:
    def __init__(self, code, data):
        self.status_code, self._d = code, data
        self.ok = code < 400

    def json(self):
        return self._d


class FakeSession:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(url)
        return self.resp

    def post(self, *a, **k):  # must never be used
        raise AssertionError("Padlet client must not POST")


def test_padlet_reads_board_and_finds_post():
    data = {"data": {"attributes": {"title": "Board"}},
            "included": [{"type": "post", "id": "P1", "attributes": {}}]}
    c = PadletClient("k", session=FakeSession(FakeResp(200, data)))
    r = c.test_connection("B1", "P1")
    assert r["ok"] and r["board_title"] == "Board" and r["post_found"]


def test_padlet_errors_dont_leak_key():
    c = PadletClient("super-secret-key", session=FakeSession(FakeResp(401, {})))
    r = c.test_connection("B1", "P1")
    assert not r["ok"] and "super-secret-key" not in str(r)
    assert PadletClient("").test_connection("B1")["error"]


def test_key_not_exposed_in_pages(client):
    html = client.get("/").get_data(as_text=True)
    assert "secret-key-xyz" not in html
    assert "secret-key-xyz" not in mask("secret-key-xyz")


def test_board_id_from_url():
    b, p = board_id_from_url("https://padlet.com/amolsh268/padlet-s025zij1cb40xsnl01q4/wish/O7A9QmRV5L8EZ6x3")
    assert b == "s025zij1cb40xsnl01q4" and p == "O7A9QmRV5L8EZ6x3"


# ---------------- pages ----------------
def test_pages_render(client):
    assert client.get("/").status_code == 200
    assert client.get("/post").status_code == 200
    j(client, "/import")
    assert client.get("/summary.csv").status_code == 200
    assert client.get("/summary.json").status_code == 200
