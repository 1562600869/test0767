import http.server
import json
import sqlite3
import urllib.parse
import os
from datetime import datetime

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "points_mall.db")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def get_db():
    conn = sqlite3.connect(DB_FILE, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            emp_no TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            points INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS gifts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            required_points INTEGER NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            image_url TEXT DEFAULT ''
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            reason TEXT DEFAULT '',
            gift_id INTEGER DEFAULT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (employee_id) REFERENCES employees(id),
            FOREIGN KEY (gift_id) REFERENCES gifts(id)
        )
    """)
    conn.commit()
    conn.close()


class RequestHandler(http.server.BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        return {}

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")
        query = urllib.parse.parse_qs(parsed.query)

        if path == "" or path == "/":
            self.serve_static("index.html")
            return

        static_path = os.path.join(STATIC_DIR, path.lstrip("/"))
        if os.path.isfile(static_path):
            self.serve_static(path.lstrip("/"))
            return

        routes = {
            "/api/employees": lambda: self.api_list_employees(query),
            "/api/gifts": lambda: self.api_list_gifts(query),
            "/api/exchanges": lambda: self.api_list_exchanges(query),
            "/api/transactions": lambda: self.api_list_transactions(query),
        }

        if path in routes:
            routes[path]()
        elif path.startswith("/api/transactions/"):
            try:
                emp_id = int(path.split("/")[-1])
                self.api_employee_transactions(emp_id)
            except ValueError:
                self.send_json({"error": "无效的员工ID"}, 400)
        else:
            self.send_json({"error": "未找到"}, 404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")

        routes = {
            "/api/employees": self.api_add_employee,
            "/api/gifts": self.api_add_gift,
            "/api/recharge": self.api_recharge,
            "/api/exchange": self.api_exchange,
        }

        if path in routes:
            routes[path]()
        else:
            self.send_json({"error": "未找到"}, 404)

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path.startswith("/api/employees/"):
            try:
                emp_id = int(path.split("/")[-1])
                self.api_update_employee(emp_id)
            except ValueError:
                self.send_json({"error": "无效的员工ID"}, 400)
        elif path.startswith("/api/gifts/"):
            try:
                gift_id = int(path.split("/")[-1])
                self.api_update_gift(gift_id)
            except ValueError:
                self.send_json({"error": "无效的礼品ID"}, 400)
        else:
            self.send_json({"error": "未找到"}, 404)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path.startswith("/api/employees/"):
            try:
                emp_id = int(path.split("/")[-1])
                self.api_delete_employee(emp_id)
            except ValueError:
                self.send_json({"error": "无效的员工ID"}, 400)
        elif path.startswith("/api/gifts/"):
            try:
                gift_id = int(path.split("/")[-1])
                self.api_delete_gift(gift_id)
            except ValueError:
                self.send_json({"error": "无效的礼品ID"}, 400)
        else:
            self.send_json({"error": "未找到"}, 404)

    def serve_static(self, filename):
        filepath = os.path.join(STATIC_DIR, filename)
        if not os.path.isfile(filepath):
            self.send_json({"error": "文件未找到"}, 404)
            return
        ext = os.path.splitext(filename)[1].lower()
        types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }
        content_type = types.get(ext, "application/octet-stream")
        with open(filepath, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    # ---- Employee APIs ----

    def api_list_employees(self, query):
        conn = get_db()
        rows = conn.execute("SELECT * FROM employees ORDER BY id").fetchall()
        conn.close()
        self.send_json({"employees": [dict(r) for r in rows]})

    def api_add_employee(self):
        data = self.read_body()
        emp_no = data.get("emp_no", "").strip()
        name = data.get("name", "").strip()
        points = int(data.get("points", 0))
        if not emp_no or not name:
            self.send_json({"error": "工号和姓名不能为空"}, 400)
            return
        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO employees (emp_no, name, points) VALUES (?, ?, ?)",
                (emp_no, name, points),
            )
            conn.commit()
            self.send_json({"message": "员工添加成功"})
        except sqlite3.IntegrityError:
            self.send_json({"error": "工号已存在"}, 400)
        finally:
            conn.close()

    def api_update_employee(self, emp_id):
        data = self.read_body()
        conn = get_db()
        row = conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone()
        if not row:
            conn.close()
            self.send_json({"error": "员工不存在"}, 404)
            return
        emp_no = data.get("emp_no", row["emp_no"])
        name = data.get("name", row["name"])
        conn.execute(
            "UPDATE employees SET emp_no=?, name=? WHERE id=?",
            (emp_no, name, emp_id),
        )
        conn.commit()
        conn.close()
        self.send_json({"message": "员工更新成功"})

    def api_delete_employee(self, emp_id):
        conn = get_db()
        conn.execute("DELETE FROM employees WHERE id=?", (emp_id,))
        conn.commit()
        conn.close()
        self.send_json({"message": "员工删除成功"})

    # ---- Gift APIs ----

    def api_list_gifts(self, query):
        conn = get_db()
        rows = conn.execute("SELECT * FROM gifts ORDER BY id").fetchall()
        conn.close()
        self.send_json({"gifts": [dict(r) for r in rows]})

    def api_add_gift(self):
        data = self.read_body()
        name = data.get("name", "").strip()
        required_points = int(data.get("required_points", 0))
        stock = int(data.get("stock", 0))
        image_url = data.get("image_url", "").strip()
        if not name:
            self.send_json({"error": "礼品名不能为空"}, 400)
            return
        if required_points <= 0:
            self.send_json({"error": "所需积分必须大于0"}, 400)
            return
        conn = get_db()
        conn.execute(
            "INSERT INTO gifts (name, required_points, stock, image_url) VALUES (?, ?, ?, ?)",
            (name, required_points, stock, image_url),
        )
        conn.commit()
        conn.close()
        self.send_json({"message": "礼品添加成功"})

    def api_update_gift(self, gift_id):
        data = self.read_body()
        conn = get_db()
        row = conn.execute("SELECT * FROM gifts WHERE id=?", (gift_id,)).fetchone()
        if not row:
            conn.close()
            self.send_json({"error": "礼品不存在"}, 404)
            return
        name = data.get("name", row["name"])
        required_points = int(data.get("required_points", row["required_points"]))
        stock = int(data.get("stock", row["stock"]))
        image_url = data.get("image_url", row["image_url"])
        conn.execute(
            "UPDATE gifts SET name=?, required_points=?, stock=?, image_url=? WHERE id=?",
            (name, required_points, stock, image_url, gift_id),
        )
        conn.commit()
        conn.close()
        self.send_json({"message": "礼品更新成功"})

    def api_delete_gift(self, gift_id):
        conn = get_db()
        conn.execute("DELETE FROM gifts WHERE id=?", (gift_id,))
        conn.commit()
        conn.close()
        self.send_json({"message": "礼品删除成功"})

    # ---- Recharge API ----

    def api_recharge(self):
        data = self.read_body()
        employee_id = int(data.get("employee_id", 0))
        amount = data.get("amount", 0)
        reason = data.get("reason", "").strip()
        if employee_id <= 0:
            self.send_json({"error": "请选择员工"}, 400)
            return
        if not isinstance(amount, int) or amount <= 0:
            self.send_json({"error": "充值积分必须为正整数"}, 400)
            return
        if not reason:
            self.send_json({"error": "请填写充值原因"}, 400)
            return
        conn = get_db()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM employees WHERE id=?", (employee_id,)).fetchone()
            if not row:
                conn.rollback()
                self.send_json({"error": "员工不存在"}, 404)
                return
            conn.execute(
                "UPDATE employees SET points = points + ? WHERE id=?",
                (amount, employee_id),
            )
            conn.execute(
                "INSERT INTO transactions (employee_id, type, amount, reason, created_at) VALUES (?, ?, ?, ?, ?)",
                (employee_id, "recharge", amount, reason, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            conn.commit()
            self.send_json({"message": "充值成功"})
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- Exchange API ----

    def api_exchange(self):
        data = self.read_body()
        employee_id = int(data.get("employee_id", 0))
        gift_id = int(data.get("gift_id", 0))
        if employee_id <= 0:
            self.send_json({"error": "请选择员工"}, 400)
            return
        if gift_id <= 0:
            self.send_json({"error": "请选择礼品"}, 400)
            return
        conn = get_db()
        try:
            conn.execute("BEGIN IMMEDIATE")
            emp = conn.execute("SELECT * FROM employees WHERE id=?", (employee_id,)).fetchone()
            if not emp:
                conn.rollback()
                self.send_json({"error": "员工不存在"}, 404)
                return
            gift = conn.execute("SELECT * FROM gifts WHERE id=?", (gift_id,)).fetchone()
            if not gift:
                conn.rollback()
                self.send_json({"error": "礼品不存在"}, 404)
                return
            cur = conn.execute(
                "UPDATE employees SET points = points - ? WHERE id=? AND points >= ?",
                (gift["required_points"], employee_id, gift["required_points"]),
            )
            if cur.rowcount == 0:
                conn.rollback()
                self.send_json({"error": "积分不足，当前积分: %d，需要: %d" % (emp["points"], gift["required_points"])}, 400)
                return
            cur = conn.execute(
                "UPDATE gifts SET stock = stock - 1 WHERE id=? AND stock > 0",
                (gift_id,),
            )
            if cur.rowcount == 0:
                conn.rollback()
                self.send_json({"error": "礼品库存不足"}, 400)
                return
            conn.execute(
                "INSERT INTO transactions (employee_id, type, amount, reason, gift_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (employee_id, "exchange", -gift["required_points"], "兑换: " + gift["name"], gift_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            conn.commit()
            self.send_json({"message": "兑换成功"})
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- Exchange Records API ----

    def api_list_exchanges(self, query):
        conn = get_db()
        rows = conn.execute(
            """SELECT t.id, t.employee_id, e.emp_no, e.name AS emp_name,
                      t.gift_id, g.name AS gift_name, g.required_points,
                      t.created_at
               FROM transactions t
               JOIN employees e ON t.employee_id = e.id
               LEFT JOIN gifts g ON t.gift_id = g.id
               WHERE t.type = 'exchange'
               ORDER BY t.created_at DESC"""
        ).fetchall()
        conn.close()
        self.send_json({"exchanges": [dict(r) for r in rows]})

    # ---- Transactions API ----

    def api_list_transactions(self, query):
        conn = get_db()
        emp_id = query.get("employee_id", [None])[0]
        if emp_id:
            rows = conn.execute(
                """SELECT t.*, e.emp_no, e.name AS emp_name, g.name AS gift_name
                   FROM transactions t
                   JOIN employees e ON t.employee_id = e.id
                   LEFT JOIN gifts g ON t.gift_id = g.id
                   WHERE t.employee_id = ?
                   ORDER BY t.created_at DESC""",
                (emp_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT t.*, e.emp_no, e.name AS emp_name, g.name AS gift_name
                   FROM transactions t
                   JOIN employees e ON t.employee_id = e.id
                   LEFT JOIN gifts g ON t.gift_id = g.id
                   ORDER BY t.created_at DESC"""
            ).fetchall()
        conn.close()
        self.send_json({"transactions": [dict(r) for r in rows]})

    def api_employee_transactions(self, emp_id):
        conn = get_db()
        rows = conn.execute(
            """SELECT t.*, g.name AS gift_name
               FROM transactions t
               LEFT JOIN gifts g ON t.gift_id = g.id
               WHERE t.employee_id = ?
               ORDER BY t.created_at DESC""",
            (emp_id,),
        ).fetchall()
        conn.close()
        self.send_json({"transactions": [dict(r) for r in rows]})


def main():
    init_db()
    server = http.server.HTTPServer(("0.0.0.0", 3900), RequestHandler)
    print("积分兑换商城已启动: http://localhost:3900")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务器已停止")
        server.server_close()


if __name__ == "__main__":
    main()
