"""EngagementLab — an independent demo site that simulates likes and comments
from a synthetic-user Excel file. Nothing here writes to Padlet."""
import csv
import hmac
import io
import os

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, url_for

from engagementlab.db import Database
from engagementlab.excel_loader import load_users
from engagementlab.padlet_client import PadletClient, mask
from engagementlab.simulation import SimulationEngine

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def create_app(overrides=None):
    app = Flask(__name__)
    cfg = {
        "EXCEL_FILE": os.getenv("EXCEL_FILE", "users.xlsx"),
        "DATABASE": os.getenv("DATABASE", os.path.join(BASE_DIR, "data", "engagementlab.db")),
        "PADLET_API_KEY": os.getenv("PADLET_API_KEY", ""),
        "PADLET_BOARD_ID": os.getenv("PADLET_BOARD_ID", ""),
        "PADLET_POST_ID": os.getenv("PADLET_POST_ID", ""),
        "N8N_TOKEN": os.getenv("N8N_TOKEN", ""),
        "POST_TITLE": os.getenv("POST_TITLE", "بوست تجريبي"),
        "POST_BODY": os.getenv("POST_BODY", "نسخة تجريبية مستقلة لعرض التفاعل. هذا ليس Padlet."),
        "SIM_BATCH_SIZE": int(os.getenv("SIM_BATCH_SIZE", "50")),
        "SIM_DELAY_SECONDS": float(os.getenv("SIM_DELAY_SECONDS", "0.2")),
    }
    if overrides:
        cfg.update(overrides)
    app.config.update(cfg)

    excel_path = cfg["EXCEL_FILE"]
    if not os.path.isabs(excel_path):
        excel_path = os.path.join(BASE_DIR, excel_path)
    app.config["EXCEL_PATH"] = excel_path

    if cfg["DATABASE"] != ":memory:":
        os.makedirs(os.path.dirname(cfg["DATABASE"]), exist_ok=True)
    db = Database(cfg["DATABASE"])
    engine = SimulationEngine(db, cfg["SIM_BATCH_SIZE"], cfg["SIM_DELAY_SECONDS"])
    padlet = PadletClient(cfg["PADLET_API_KEY"])
    app.extensions.update(db=db, engine=engine, padlet=padlet)
    state = {"last_import": None}

    # ------------------------------------------------------------ pages
    @app.get("/")
    def dashboard():
        return render_template(
            "dashboard.html",
            status=engine.status(),
            last_import=state["last_import"],
            logs=db.recent_logs(40),
            excel_file=os.path.basename(excel_path),
            padlet_key=mask(cfg["PADLET_API_KEY"]),
            board_id=cfg["PADLET_BOARD_ID"] or "(غير مضبوط)",
            post_id=cfg["PADLET_POST_ID"] or "(غير مضبوط)",
            n8n_enabled=bool(cfg["N8N_TOKEN"]),
        )

    @app.get("/post")
    def demo_post():
        return render_template(
            "post.html", title=cfg["POST_TITLE"], body=cfg["POST_BODY"],
            status=engine.status(), comments=db.recent_comments(30),
        )

    # ------------------------------------------------------------ actions
    @app.post("/import")
    def import_excel():
        if engine.running:
            return _respond(False, "أوقف المحاكاة قبل الاستيراد", 409)
        upload = request.files.get("file")
        path = excel_path
        if upload and upload.filename:
            if not upload.filename.lower().endswith(".xlsx"):
                return _respond(False, "الملف لازم يكون xlsx", 400)
            path = os.path.join(BASE_DIR, "data", "uploaded.xlsx")
            upload.save(path)
        result = load_users(path)
        state["last_import"] = {
            "summary": result.summary(),
            "errors": result.errors[:20],
            "warnings": result.warnings[:20],
            "duplicates": result.duplicates[:20],
            "ok": result.ok,
        }
        if not result.ok:
            db.log(f"فشل الاستيراد: {len(result.errors)} خطأ، {len(result.duplicates)} تكرار", "ERROR")
            return _respond(False, "الملف فيه أخطاء أو أرقام مكررة، ما تم الاستيراد", 422,
                            extra=state["last_import"])
        engine.reset()
        db.replace_users(result.users)
        s = result.summary()
        db.log(f"تم استيراد {s['users']} مستخدم ({s['likes']} لايك مخطط، {s['comments']} كومنت مخطط)")
        return _respond(True, "تم الاستيراد بنجاح", extra=state["last_import"])

    @app.post("/start")
    def start():
        ok, msg = engine.start()
        return _respond(ok, msg, 200 if ok else 409)

    @app.post("/stop")
    def stop():
        ok, msg = engine.stop()
        return _respond(ok, msg, 200 if ok else 409)

    @app.post("/reset")
    def reset():
        ok, msg = engine.reset()
        return _respond(ok, msg)

    # ------------------------------------------------------------ JSON API
    @app.get("/api/status")
    def api_status():
        return jsonify(engine.status())

    @app.get("/api/comments")
    def api_comments():
        return jsonify(db.recent_comments(int(request.args.get("limit", 30))))

    @app.get("/api/logs")
    def api_logs():
        return jsonify(db.recent_logs(int(request.args.get("limit", 50))))

    @app.get("/summary.json")
    def summary_json():
        return jsonify({"status": engine.status(), "import": state["last_import"],
                        "logs": db.recent_logs(1000)})

    @app.get("/summary.csv")
    def summary_csv():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["user_id", "name", "group", "liked", "like_source", "comment"])
        rows = db.query(
            "SELECT u.user_id, u.name, u.group_no, l.source AS like_source, "
            "(SELECT text FROM comments c WHERE c.user_id=u.user_id LIMIT 1) AS comment "
            "FROM users u LEFT JOIN likes l ON l.user_id=u.user_id ORDER BY u.user_id"
        )
        for r in rows:
            w.writerow([r["user_id"], r["name"], r["group_no"],
                        1 if r["like_source"] else 0, r["like_source"] or "", r["comment"] or ""])
        return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=results.csv"})

    # ------------------------------------------------------------ n8n endpoint
    @app.post("/api/n8n/engagement")
    def n8n_engagement():
        token = cfg["N8N_TOKEN"]
        sent = request.headers.get("X-API-Token", "")
        if not token or not hmac.compare_digest(sent, token):
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify({"ok": False, "error": "JSON body required"}), 400
        items = payload.get("items", [payload]) if isinstance(payload, dict) else payload
        if not isinstance(items, list) or not items:
            return jsonify({"ok": False, "error": "no items"}), 400

        totals = {"received": 0, "likes_added": 0, "comments_added": 0,
                  "duplicates": 0, "rejected": 0}
        for item in items[:1000]:
            totals["received"] += 1
            user = _user_from_item(item)
            if not user:
                totals["rejected"] += 1
                continue
            existing = db.get_user(user["user_id"])
            if not existing:
                db.insert_user(user)
            else:
                user = {**existing, **{k: user[k] for k in ("like_flag", "comment_flag", "comment_text")}}
            r = engine.process_user(user, source="n8n")
            totals["likes_added"] += r["like"]
            totals["comments_added"] += r["comment"]
            totals["duplicates"] += r["duplicate"]
        db.log(f"n8n: استلام {totals['received']}، لايك جديد {totals['likes_added']}، "
               f"كومنت جديد {totals['comments_added']}، مكرر {totals['duplicates']}")
        return jsonify({"ok": True, **totals})

    # ------------------------------------------------------------ Padlet (read-only)
    @app.post("/padlet/test")
    def padlet_test():
        report = padlet.test_connection(cfg["PADLET_BOARD_ID"], cfg["PADLET_POST_ID"])
        db.log("اختبار Padlet: " + ("نجح" if report["ok"] else f"فشل — {report['error']}"),
               "INFO" if report["ok"] else "WARN")
        return jsonify(report)

    # ------------------------------------------------------------ helpers
    def _respond(ok, message, code=200, extra=None):
        if request.accept_mimetypes.best == "application/json" or request.is_json:
            return jsonify({"ok": ok, "message": message, **(extra and {"import": extra} or {})}), code
        db.log(message, "INFO" if ok else "WARN")
        return redirect(url_for("dashboard"))

    return app


def _user_from_item(item):
    if not isinstance(item, dict):
        return None
    uid = str(item.get("user_id") or item.get("المعرّف") or "").strip()
    name = str(item.get("name") or item.get("الاسم التجريبي") or "").strip()
    if not uid or not name:
        return None

    def flag(*keys):
        for k in keys:
            if k in item and item[k] not in (None, ""):
                try:
                    return 1 if int(item[k]) == 1 else 0
                except (TypeError, ValueError):
                    return 0
        return 0

    return {
        "user_id": uid,
        "name": name,
        "name_type": str(item.get("name_type") or item.get("نوع الاسم الثاني") or ""),
        "group_no": item.get("group") or item.get("المجموعة"),
        "like_flag": flag("like", "الإعجابات"),
        "comment_flag": flag("comment_flag", "التعليقات"),
        "comment_text": str(item.get("comment_text") or item.get("نص التعليق التجريبي") or "").strip(),
    }


app = create_app() if os.getenv("ENGAGEMENTLAB_NO_AUTOAPP") != "1" else None

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
