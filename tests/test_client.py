"""Tests for client accounts (Almas, Week 14): SMS verification on sign up, password check, login, the three roles.
Run:  python test_client.py     (the clock is moved by the test, nobody waits 15 minutes)"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import json, os, tempfile, threading, time, unittest, urllib.request, urllib.error
import app

class Api:
    def __init__(self, base): self.base, self.cookie = base, None
    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Cookie": self.cookie} if self.cookie else {})})
        try: r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e: r = e
        if r.headers.get("Set-Cookie") and "sid=" in r.headers["Set-Cookie"]: self.cookie = r.headers["Set-Cookie"].split(";")[0]
        return r.status, json.loads(r.read() or b"{}")

NEW = {"full_name": "Client One", "phone": "+7 701 111 22 33", "email": "client1@example.com", "password": "clientpass1"}

class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(); app.DB_PATH = os.path.join(cls.tmp, "client0.db"); app.SESSIONS.clear()
        cls.srv = app.make_server(0); cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self):
        app.SMS_PROVIDER = "console"
        self.clock = [2_000_000.0]; app._now = lambda: self.clock[0]; app.FAILED.clear(); app.SESSIONS.clear()
        app.SMS_CODES.clear(); app.SMS_LOG.clear()
        ClientTests.n = getattr(ClientTests, "n", 0) + 1
        app.DB_PATH = os.path.join(self.tmp, f"client{ClientTests.n}.db"); app.init_db()          # a fresh database for every test
    def tearDown(self): app._now = time.time

    def send_sms(self, phone=NEW["phone"]):
        c = Api(self.base)
        s, j = c.call("POST", "/api/client/send-sms", {"phone": phone})
        return c, s, j

    def signup(self, request_sms=True, **over):
        data = {**NEW, **over}
        c = Api(self.base)
        if request_sms and "sms_code" not in over:
            s_sms, j_sms = c.call("POST", "/api/client/send-sms", {"phone": data["phone"]})
            if s_sms == 200:
                data["sms_code"] = j_sms["demo_code"]
        s, j = c.call("POST", "/api/client/register", data)
        return c, s, j

    # --- SMS verification + sign up: e-mail, password check, phone check ---
    def test_01_signup_with_sms_creates_account_and_logs_in(self):
        c, s, j = self.signup(); self.assertEqual((s, j["role"]), (201, "Client"))
        s, me = c.call("GET", "/api/client/me"); self.assertEqual((s, me["phone"], me["email"], me["loyalty_points"]), (200, NEW["phone"], NEW["email"], 0))

    def test_02_email_required_and_checked(self):
        self.assertEqual(self.signup(email="")[1], 400); self.assertEqual(self.signup(email="not-an-email")[1], 400)

    def test_03_weak_password_refused(self):
        for pw in ("short1", "onlyletters", "12345678"): self.assertEqual(self.signup(password=pw)[1], 400)

    def test_04_bad_phone_and_name_refused(self):
        self.assertEqual(self.signup(phone="555-103")[1], 400); self.assertEqual(self.signup(full_name="A")[1], 400)

    def test_05_phone_written_in_other_style_is_accepted(self):
        _, s, j = self.signup(phone="87011112233"); self.assertEqual(s, 201)
        self.assertEqual(Api(self.base).call("POST", "/api/client/login", {"phone": NEW["phone"], "password": NEW["password"]})[0], 200)

    def test_06_failed_signup_saves_nothing(self):
        self.signup(password="weak"); db = app.connect(); n = db.execute("SELECT COUNT(*) FROM Customer WHERE phone=?", (NEW["phone"],)).fetchone()[0]; db.close(); self.assertEqual(n, 0)

    def test_07_duplicate_account_refused(self):
        self.signup(); self.assertEqual(self.signup(request_sms=False, sms_code="123456")[1], 409)
        _, s_sms, _ = self.send_sms(NEW["phone"]); self.assertEqual(s_sms, 409)

    # --- SMS edge cases ---
    def test_08_signup_without_sms_code_or_wrong_code_refused(self):
        _, s1, _ = self.signup(request_sms=False, sms_code="")
        self.assertEqual(s1, 400)
        self.send_sms(NEW["phone"])
        _, s2, j2 = self.signup(request_sms=False, sms_code="000000")
        self.assertEqual(s2, 400); self.assertIn("Wrong SMS", j2["error"])

    def test_09_expired_sms_code_refused(self):
        _, s, j = self.send_sms(NEW["phone"]); self.assertEqual(s, 200)
        self.clock[0] += app.SMS_TTL_SECONDS + 1
        _, s2, j2 = self.signup(request_sms=False, sms_code=j["demo_code"])
        self.assertEqual(s2, 400); self.assertIn("expired", j2["error"])

    def test_10_sms_resend_cooldown_and_too_many_wrong_codes(self):
        _, s1, j1 = self.send_sms(NEW["phone"]); self.assertEqual(s1, 200)
        _, s2, _ = self.send_sms(NEW["phone"]); self.assertEqual(s2, 429)
        for _ in range(app.SMS_MAX_ATTEMPTS - 1):
            self.assertEqual(self.signup(request_sms=False, sms_code="999999")[1], 400)
        self.assertEqual(self.signup(request_sms=False, sms_code="999999")[1], 429)
        # Code invalidated after max wrong attempts
        self.assertEqual(self.signup(request_sms=False, sms_code=j1["demo_code"])[1], 400)

    # --- phone already known by the shop: no takeover from the web page ---
    def test_11_shop_customer_cannot_be_taken_over(self):
        # without the SMS code that went to the customer's own phone nobody can open the account
        _, s, j = self.signup(request_sms=False, sms_code="123456", phone="+7 700 000 01 02", password="hackerpass1")
        self.assertEqual(s, 400, j)                                   # no code was requested for this phone
        _, s_sms, j_sms = self.send_sms("+7 700 000 01 02")
        self.assertEqual(s_sms, 200); self.assertTrue(j_sms["existing_customer"])
        wrong = "000000" if j_sms["demo_code"] != "000000" else "111111"
        _, s, j = self.signup(request_sms=False, sms_code=wrong, phone="+7 700 000 01 02", password="hackerpass1")
        self.assertEqual(s, 400, j)
        self.assertEqual(Api(self.base).call("POST", "/api/client/login", {"phone": "+7 700 000 01 02", "password": "hackerpass1"})[0], 401)

    def test_12_customer_made_by_employee_can_open_account_with_sms(self):
        emp = Api(self.base); emp.call("POST", "/api/login", {"username": "aruzhan", "password": "cashier123"})
        s, made = emp.call("POST", "/api/customer", {"full_name": "Shop Made", "phone": "+7 702 222 33 44"})
        self.assertEqual(s, 201)
        c, s, me = self.signup(phone="+7 702 222 33 44", full_name="Other Name")
        self.assertEqual(s, 201, me)
        self.assertEqual(me["name"], "Shop Made")                     # the name from the shop is kept
        s, mine = c.call("GET", "/api/client/me")
        self.assertEqual((s, mine["phone"]), (200, "+7 702 222 33 44"))
        _, found = emp.call("GET", "/api/customer?phone=%2B7%20702%20222%2033%2044")
        self.assertEqual(found["customer_id"], made["customer_id"])   # the same customer, no new row
        self.assertEqual(self.send_sms("+7 702 222 33 44")[1], 409)  # now it has an account: log in instead

    # --- log in, lock, password ---
    def test_13_client_login_ok_and_wrong_password(self):
        self.signup(); c = Api(self.base)
        self.assertEqual(c.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": "wrongpass1"})[0], 401)
        self.assertEqual(c.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": NEW["password"]})[0], 200)

    def test_14_client_login_locked_after_5_wrong_and_opens_later(self):
        self.signup(); c = Api(self.base)
        self.assertEqual([c.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": "wrongpass1"})[0] for _ in range(5)], [401] * 5)
        self.assertEqual(c.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": NEW["password"]})[0], 429)
        self.clock[0] += app.LOCK_SECONDS + 1
        self.assertEqual(c.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": NEW["password"]})[0], 200)

    def test_15_client_changes_password(self):
        c, _, _ = self.signup()
        self.assertEqual(c.call("POST", "/api/client/password", {"current_password": "WRONGpass1", "new_password": "newclient22"})[0], 403)
        self.assertEqual(c.call("POST", "/api/client/password", {"current_password": NEW["password"], "new_password": "weak"})[0], 400)
        self.assertEqual(c.call("POST", "/api/client/password", {"current_password": NEW["password"], "new_password": "newclient22"})[0], 200)
        d = Api(self.base); self.assertEqual(d.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": NEW["password"]})[0], 401)
        self.assertEqual(d.call("POST", "/api/client/login", {"phone": NEW["phone"], "password": "newclient22"})[0], 200)

    def test_16_password_stored_hashed(self):
        self.signup(); db = app.connect(); h = db.execute("SELECT password_hash FROM Customer WHERE phone=?", (NEW["phone"],)).fetchone()[0]; db.close()
        self.assertNotIn(NEW["password"], h); self.assertIn("$", h)

    def test_17_shop_customer_without_account_cannot_log_in(self):
        self.assertEqual(Api(self.base).call("POST", "/api/client/login", {"phone": "+7 700 000 01 01", "password": "anything123"})[0], 401)

    # --- three roles: Employee, Manager, Client ---
    def test_18_client_cannot_use_staff_routes(self):
        c, _, _ = self.signup()
        for method, path, body in [("GET", "/api/products", None), ("GET", "/api/customer?phone=%2B7%20700%20000%2001%2001", None),
                                   ("POST", "/api/purchase", {"customer_id": 1, "items": [{"product_id": 1, "quantity": 1}], "payment": "approved"}),
                                   ("GET", "/api/users", None), ("POST", "/api/users", {"full_name": "X Y", "username": "xyz", "password": "goodpass1", "role": "Manager"}),
                                   ("GET", "/api/report/top?month=2026-10", None), ("POST", "/api/password", {"current_password": "a", "new_password": "goodpass1"}),
                                   ("POST", "/api/admin/merge-customers", {"source_id": 1, "target_id": 2}), ("GET", "/api/points-log?customer_id=1", None)]:
            self.assertEqual(c.call(method, path, body)[0], 403, path)

    def test_19_staff_cannot_open_client_page(self):
        emp = Api(self.base); emp.call("POST", "/api/login", {"username": "aruzhan", "password": "cashier123"})
        self.assertNotEqual(emp.call("GET", "/api/client/me")[0], 200)

    def test_20_client_page_needs_login(self):
        self.assertEqual(Api(self.base).call("GET", "/api/client/me")[0], 401)

    def test_21_names_of_the_two_login_kinds_do_not_mix(self):
        self.signup(); c = Api(self.base)
        self.assertEqual(c.call("POST", "/api/login", {"username": NEW["phone"], "password": NEW["password"]})[0], 401)
        self.assertEqual(c.call("POST", "/api/client/login", {"phone": "aruzhan", "password": "cashier123"})[0], 401)

    def test_22_no_password_hash_leaks(self):
        self.signup(); mgr = Api(self.base); mgr.call("POST", "/api/login", {"username": "daniyar", "password": "manager123"})
        s, j = mgr.call("GET", "/api/customer?phone=%2B7%20701%20111%2022%2033"); self.assertNotIn("password_hash", json.dumps(j))
        db = app.connect(); ids = [r[0] for r in db.execute("SELECT customer_id FROM Customer ORDER BY 1 LIMIT 2")]; db.close()
        s, j = mgr.call("POST", "/api/admin/merge-customers", {"source_id": ids[0], "target_id": ids[1]}); self.assertEqual(s, 200); self.assertNotIn("password_hash", json.dumps(j))

    def test_23_logout_closes_client_session(self):
        c, _, _ = self.signup(); self.assertEqual(c.call("POST", "/api/logout", {})[0], 200); self.assertEqual(c.call("GET", "/api/client/me")[0], 401)

    def test_24_client_sees_own_points_history_only(self):
        c, _, _ = self.signup(); s, hist = c.call("GET", "/api/client/points"); self.assertEqual((s, hist), (200, []))

    # --- a shop customer opens an online account himself (SMS proves the phone is his) ---
    def staff(self):
        emp = Api(self.base); emp.call("POST", "/api/login", {"username": "aruzhan", "password": "cashier123"}); return emp

    def test_25_shop_customer_keeps_points_and_history(self):
        emp = self.staff()
        _, before = emp.call("GET", "/api/customer?phone=%2B7%20700%20000%2001%2001")
        _, log_before = emp.call("GET", f"/api/points-log?customer_id={before['customer_id']}")
        c, s, me = self.signup(phone="+7 700 000 01 01", full_name="Aigerim N", email="aigerim.new@example.com")
        self.assertEqual(s, 201, me)
        _, mine = c.call("GET", "/api/client/me")
        self.assertEqual(mine["loyalty_points"], before["loyalty_points"])
        _, after = emp.call("GET", "/api/customer?phone=%2B7%20700%20000%2001%2001")
        self.assertEqual(after["customer_id"], before["customer_id"])
        self.assertEqual(mine["email"], "aigerim.new@example.com")
        _, hist = c.call("GET", "/api/client/points")
        self.assertEqual(len(hist), len(log_before)); self.assertGreater(len(hist), 0)
        self.assertEqual(Api(self.base).call("POST", "/api/client/login", {"phone": "+7 700 000 01 01", "password": NEW["password"]})[0], 200)

    def test_26_no_second_customer_row_is_made(self):
        emp = self.staff()
        _, rows_before = emp.call("GET", "/api/customers/search?q=700%20000%2001%2003")
        self.assertEqual(self.signup(phone="+7 700 000 01 03")[1], 201)
        _, rows_after = emp.call("GET", "/api/customers/search?q=700%20000%2001%2003")
        self.assertEqual(len(rows_after), len(rows_before))

    def test_27_purchase_after_activation_is_seen_by_the_client(self):
        c, s, _ = self.signup(phone="+7 700 000 01 02")
        self.assertEqual(s, 201)
        emp = self.staff()
        _, cust = emp.call("GET", "/api/customer?phone=%2B7%20700%20000%2001%2002")
        s, r = emp.call("POST", "/api/purchase", {"customer_id": cust["customer_id"], "payment": "approved", "items": [{"product_id": 1, "quantity": 1}]})
        self.assertEqual(s, 201, r)
        _, mine = c.call("GET", "/api/client/me")
        self.assertEqual(mine["loyalty_points"], r["loyalty_points"])


if __name__ == "__main__":
    unittest.main(verbosity=2)