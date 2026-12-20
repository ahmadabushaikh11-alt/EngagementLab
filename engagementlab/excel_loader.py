"""Excel import and validation for EngagementLab."""
from dataclasses import dataclass, field

import openpyxl

SHEET_NAME = "بيانات تجريبية"
HEADER_ROW = 2
DATA_START_ROW = 3
EXPECTED = {"users": 5000, "likes": 5000, "comments": 1000}


@dataclass
class ImportResult:
    users: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    duplicates: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.errors and not self.duplicates

    def summary(self):
        likes = sum(1 for u in self.users if u["like"])
        comments = sum(1 for u in self.users if u["comment_flag"])
        return {
            "users": len(self.users),
            "likes": likes,
            "comments": comments,
            "duplicates": len(self.duplicates),
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "expected": EXPECTED,
            "matches_expected": (
                len(self.users) == EXPECTED["users"]
                and likes == EXPECTED["likes"]
                and comments == EXPECTED["comments"]
            ),
        }


def _flag(value):
    if value in (None, ""):
        return 0
    try:
        return 1 if int(value) == 1 else 0
    except (TypeError, ValueError):
        return None


def load_users(path):
    """Read and validate the Excel file. Never raises on bad rows; reports them."""
    result = ImportResult()
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except FileNotFoundError:
        result.errors.append(f"الملف غير موجود: {path}")
        return result
    except Exception as exc:  # corrupt / not an xlsx
        result.errors.append(f"تعذّر فتح الملف: {exc}")
        return result

    if SHEET_NAME not in wb.sheetnames:
        result.errors.append(f"لا يوجد شيت باسم '{SHEET_NAME}'. الموجود: {wb.sheetnames}")
        return result

    ws = wb[SHEET_NAME]
    seen = {}
    for row_no, row in enumerate(
        ws.iter_rows(min_row=DATA_START_ROW, max_col=7, values_only=True), start=DATA_START_ROW
    ):
        if all(v in (None, "") for v in row):
            continue
        uid, name, name_type, group, like, cflag, ctext = (list(row) + [None] * 7)[:7]
        uid = str(uid).strip() if uid is not None else ""
        if not uid:
            result.errors.append(f"الصف {row_no}: رقم المستخدم فارغ")
            continue
        if not name:
            result.errors.append(f"الصف {row_no}: الاسم فارغ ({uid})")
            continue
        like_v, cflag_v = _flag(like), _flag(cflag)
        if like_v is None or cflag_v is None:
            result.errors.append(f"الصف {row_no}: قيمة اللايك أو الكومنت ليست 0 أو 1 ({uid})")
            continue
        ctext = (str(ctext).strip() if ctext else "")
        if cflag_v and not ctext:
            result.warnings.append(f"الصف {row_no}: علامة كومنت بدون نص ({uid})")
        if uid in seen:
            result.duplicates.append({"user_id": uid, "rows": [seen[uid], row_no]})
            continue
        seen[uid] = row_no
        result.users.append({
            "user_id": uid,
            "name": str(name).strip(),
            "name_type": str(name_type or "").strip(),
            "group_no": int(group) if isinstance(group, (int, float)) else None,
            "like": like_v,
            "comment_flag": cflag_v,
            "comment_text": ctext,
        })
    wb.close()

    s = result.summary()
    for key in ("users", "likes", "comments"):
        if s[key] != EXPECTED[key]:
            result.warnings.append(f"العدد المتوقع لـ {key} هو {EXPECTED[key]} والموجود {s[key]}")
    return result
