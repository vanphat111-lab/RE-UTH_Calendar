import sqlite3
from datetime import datetime
from secrets import token_urlsafe
from time import time

import httpx

from uth_telegram.views import View, inline


class Problem(Exception):
    def __init__(self, code: str, trace="", retry=""):
        super().__init__(code)
        self.code = code
        self.trace = trace
        self.retry = retry

    def view(self) -> View:
        errors = {
            "ACCOUNT_NOT_LINKED": "🔑 Bạn cần liên kết tài khoản UTH bằng /login.",
            "INVALID_CREDENTIALS": "🔐 Sai MSSV hoặc mật khẩu Portal. Dùng /login để nhập lại.",
            "OTP_REQUIRED": "🔐 Portal yêu cầu xác thực OTP. Hãy kiểm tra trên cổng trường.",
            "VERIFICATION_REQUIRED": "🛡 Portal yêu cầu xác minh bảo mật.",
            "UTH_ACCESS_DENIED": "🛡 Trường đang yêu cầu xác minh bảo mật.",
            "UTH_TIMEOUT": "⏳ Hệ thống trường phản hồi quá lâu. Thử lại sau ít phút nhé.",
            "UTH_UNAVAILABLE": "🏫 Chưa kết nối được với trường. Hãy thử lại sau.",
            "CALDERA_NOT_CONFIGURED": "Đồng bộ lịch chưa được cấu hình.",
            "PAYOS_NOT_CONFIGURED": "Chức năng ủng hộ chưa được bật.",
            "FORBIDDEN": "Bạn không có quyền thực hiện thao tác này.",
            "CONFLICT": "Yêu cầu đã thay đổi hoặc hết hiệu lực. Vui lòng mở lại.",
            "VALIDATION_ERROR": "Dữ liệu chưa hợp lệ. Vui lòng kiểm tra lại.",
            "PAYOS_CREATE_TIMEOUT": "Chưa xác định đơn đã tạo hay chưa. Hãy liên hệ hỗ trợ trước khi tạo lại.",
            "UNKNOWN_WRITE": "Chưa xác định kết quả. Kiểm tra lại trước khi thực hiện lần nữa.",
            "EXPIRED": "Nút đã hết hiệu lực. Vui lòng mở lại từ /start.",
            "OFFLINE": "🔧 Chưa kết nối được với Core. Vui lòng thử lại sau.",
        }
        text = errors.get(self.code, "⚠️ Chưa hoàn tất yêu cầu. Vui lòng thử lại sau.")
        if self.retry.isdecimal():
            text = f"⏱ Vui lòng thử lại sau {self.retry} giây."
        if self.trace.isalnum():
            text += f"\nMã hỗ trợ <code>{self.trace[:8].upper()}</code>"
        return View(text, inline([("📩 Báo lỗi", "feedback")]))


class Core:
    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    async def request(
        self, uid: int | None, path: str, method="GET", body=None, headers=None
    ) -> dict:
        extra = dict(headers or {})
        if uid is not None:
            extra["X-End-User-Id"] = str(uid)
        try:
            response = await self.http.request(method, path, json=body, headers=extra)
            if response.status_code == 204:
                return {}
            obj = response.json()
            if not response.is_success:
                raise Problem(
                    obj.get("code", "ERROR"),
                    obj.get("trace_id", ""),
                    response.headers.get("retry-after", ""),
                )
            return obj["data"]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise Problem("OFFLINE" if method == "GET" else "UNKNOWN_WRITE") from exc


class Journal:
    """Persist callback references and delivery offsets, never passwords or message bodies."""

    def __init__(self, path: str):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS marks(token TEXT PRIMARY KEY,owner INTEGER,source TEXT,item TEXT,due TEXT,expires REAL);
            CREATE TABLE IF NOT EXISTS progress(id TEXT PRIMARY KEY,parts INTEGER,stamp REAL);
        """)
        self.prune()

    def prune(self):
        self.db.execute("DELETE FROM marks WHERE expires<?", (time(),))
        self.db.execute("DELETE FROM progress WHERE stamp<?", (time() - 7 * 86400,))

    def register(self, owner: int, source: str, item: str, due: datetime) -> str:
        token = token_urlsafe(12)
        self.db.execute(
            "INSERT INTO marks VALUES(?,?,?,?,?,?)",
            (token, owner, source, item, due.isoformat(), max(time(), due.timestamp()) + 7 * 86400),
        )
        return token

    def lookup(self, uid: int, token: str):
        row = self.db.execute(
            "SELECT source,item,due FROM marks WHERE token=? AND owner=? AND expires>?",
            (token, uid, time()),
        ).fetchone()
        if not row:
            raise Problem("EXPIRED")
        return row[0], row[1], datetime.fromisoformat(row[2])

    def clear_marks(self, uid: int):
        self.db.execute("DELETE FROM marks WHERE owner=?", (uid,))

    def sent_at(self, ident: str) -> float:
        return self.db.execute("SELECT stamp FROM progress WHERE id=?", (ident,)).fetchone()[0]

    def offset(self, ident: str) -> int:
        row = self.db.execute("SELECT parts FROM progress WHERE id=?", (ident,)).fetchone()
        return row[0] if row else 0

    def record(self, ident: str, count: int):
        self.db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?)", (ident, count, time()))
