"""Change phone number and forgot password tests.  Run:  python tests/test_phone_and_password.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import json, tempfile, threading, unittest, urllib.request, urllib.error
import app


class Api:
    def __init__(self, base): self.base, self.cookie = base, None
    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Cookie": self.cookie} if self.cookie else {})})
        try: r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e: r = e
        c = r.headers.get("Set-Cookie")
        if c and c.startswith("sid=") and not c.startswith("sid=;"): self.cookie = c.split(";")[0]
        return r.status, json.loads(r.read() or b"{}")


class PhoneAndPasswordTests(unittest.TestCase):
    def setUp(self):
        app.DB_PATH = os.path.join(tempfile.mkdtemp(), "phone.db")
        app.SESSIONS.clear(); app.FAILED.clear(); app.SMS_CODES.clear(); os.environ["CRM_SMS_PROVIDER"] = "console"
        self.srv = app.make_server(0); self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def tearDown(self): self.srv.shutdown(); self.srv.server_close()
    def api(self): return Api(self.base)

    def signup(self, phone="+7 777 123 45 67", pw="madina2026"):
        a = self.api()
        s, j = a.call("POST", "/api/client/send-sms", {"phone": phone}); self.assertEqual(s, 200, j)
        s, j = a.call("POST", "/api/client/register", {"full_name": "Madina Omar", "phone": phone, "email": "madina.new@example.com",
                                                        "sms_code": j["demo_code"], "password": pw})
        self.assertEqual(s, 201, j); return a
    def customer(self, phone):
        db = app.connect(); r = db.execute("SELECT customer_id, phone FROM Customer WHERE phone=?", (phone,)).fetchone(); db.close(); return r
    def count(self):
        db = app.connect(); n = db.execute("SELECT COUNT(*) FROM Customer").fetchone()[0]; db.close(); return n

    def test_01_client_changes_phone_and_keeps_the_same_profile(self):
        a = self.signup(); cid = self.customer("+7 777 123 45 67")["customer_id"]; n = self.count()
        s, j = a.call("POST", "/api/client/phone/send-sms", {"new_phone": "87471234567"}); self.assertEqual(s, 200, j)
        s, j = a.call("POST", "/api/client/phone", {"new_phone": "87471234567", "sms_code": j["demo_code"]})
        self.assertEqual((s, j["phone"]), (200, "+7 747 123 45 67"))
        self.assertEqual(self.customer("+7 747 123 45 67")["customer_id"], cid)
        self.assertEqual(self.count(), n)
        self.assertEqual(self.api().call("POST", "/api/client/login", {"phone": "+7 747 123 45 67", "password": "madina2026"})[0], 200)
        self.assertEqual(self.api().call("POST", "/api/client/login", {"phone": "+7 777 123 45 67", "password": "madina2026"})[0], 401)

    def test_02_phone_of_another_customer_is_refused(self):
        a = self.signup()
        s, j = a.call("POST", "/api/client/phone/send-sms", {"new_phone": "+7 700 000 01 01"})
        self.assertEqual(s, 409, j)

    def test_03_wrong_code_does_not_change_the_phone(self):
        a = self.signup()
        a.call("POST", "/api/client/phone/send-sms", {"new_phone": "+7 747 123 45 67"})
        s, _ = a.call("POST", "/api/client/phone", {"new_phone": "+7 747 123 45 67", "sms_code": "000000"})
        self.assertEqual(s, 400)
        self.assertIsNotNone(self.customer("+7 777 123 45 67")); self.assertIsNone(self.customer("+7 747 123 45 67"))

    def test_04_only_a_logged_in_client_can_change_a_phone(self):
        self.assertEqual(self.api().call("POST", "/api/client/phone/send-sms", {"new_phone": "+7 747 123 45 67"})[0], 401)
        staff = self.api(); staff.call("POST", "/api/login", {"username": "aruzhan", "password": "cashier123"})
        self.assertIn(staff.call("POST", "/api/client/phone/send-sms", {"new_phone": "+7 747 123 45 67"})[0], (403, 404))

    def test_05_forgot_password_for_a_phone_without_account_is_refused(self):
        self.assertEqual(self.api().call("POST", "/api/client/forgot/send-sms", {"phone": "+7 700 000 01 01"})[0], 404)

    def test_06_reset_sets_new_password_and_logs_in(self):
        old_login = self.signup()
        b = self.api()
        s, j = b.call("POST", "/api/client/forgot/send-sms", {"phone": "+7 777 123 45 67"}); self.assertEqual(s, 200, j)
        s, j = b.call("POST", "/api/client/forgot/reset", {"phone": "+7 777 123 45 67", "sms_code": j["demo_code"], "new_password": "newpass2026"})
        self.assertEqual((s, j["role"]), (200, "Client"))
        self.assertEqual(b.call("GET", "/api/client/me")[0], 200)
        self.assertEqual(old_login.call("GET", "/api/client/me")[0], 401)
        self.assertEqual(self.api().call("POST", "/api/client/login", {"phone": "+7 777 123 45 67", "password": "madina2026"})[0], 401)
        self.assertEqual(self.api().call("POST", "/api/client/login", {"phone": "+7 777 123 45 67", "password": "newpass2026"})[0], 200)

    def test_07_reset_with_wrong_code_or_weak_password_is_refused(self):
        self.signup(); b = self.api()
        s, j = b.call("POST", "/api/client/forgot/send-sms", {"phone": "+7 777 123 45 67"}); code = j["demo_code"]
        self.assertEqual(b.call("POST", "/api/client/forgot/reset", {"phone": "+7 777 123 45 67", "sms_code": "000000", "new_password": "newpass2026"})[0], 400)
        self.assertEqual(b.call("POST", "/api/client/forgot/reset", {"phone": "+7 777 123 45 67", "sms_code": code, "new_password": "short"})[0], 400)
        self.assertEqual(self.api().call("POST", "/api/client/login", {"phone": "+7 777 123 45 67", "password": "madina2026"})[0], 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
