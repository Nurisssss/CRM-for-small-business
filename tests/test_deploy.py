"""Tests for the hosting settings (Render): visitor IP behind a proxy and the HTTPS-only cookie.
Run:  python tests/test_deploy.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import json, tempfile, threading, unittest, urllib.error, urllib.request
import app


def post(base, path, body, headers=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req) as r: return r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers)


class DeployTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        app.DB_PATH = os.path.join(cls.tmp, "test.db")
        app.SESSIONS.clear(); app.FAILED.clear()
        cls.srv = app.make_server(0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        app.TRUST_PROXY = app.SECURE_COOKIE = False

    def setUp(self):
        app.FAILED.clear(); app.TRUST_PROXY = app.SECURE_COOKIE = False

    def wrong_logins(self, ip, n):
        return [post(self.base, "/api/login", {"username": "aruzhan", "password": "wrong"}, {"X-Forwarded-For": ip})[0] for _ in range(n)]

    def test_d01_behind_proxy_one_visitor_does_not_lock_others(self):
        app.TRUST_PROXY = True
        self.wrong_logins("10.0.0.1", app.MAX_FAILED_LOGINS)
        self.assertEqual(self.wrong_logins("10.0.0.1", 1), [429])          # this visitor is locked
        st, _ = post(self.base, "/api/login", {"username": "aruzhan", "password": "cashier123"}, {"X-Forwarded-For": "10.0.0.2, 172.16.0.9"})
        self.assertEqual(st, 200)                                           # another visitor can still log in

    def test_d02_without_proxy_setting_the_header_is_ignored(self):
        self.wrong_logins("10.0.0.1", app.MAX_FAILED_LOGINS)
        st, _ = post(self.base, "/api/login", {"username": "aruzhan", "password": "cashier123"}, {"X-Forwarded-For": "10.0.0.2"})
        self.assertEqual(st, 429)                                           # the real address (127.0.0.1) is locked

    def test_d03_cookie_is_https_only_when_switched_on(self):
        st, h = post(self.base, "/api/login", {"username": "aruzhan", "password": "cashier123"})
        self.assertEqual(st, 200); self.assertNotIn("Secure", h["Set-Cookie"])
        app.SECURE_COOKIE = True
        st, h = post(self.base, "/api/login", {"username": "aruzhan", "password": "cashier123"})
        self.assertEqual(st, 200)
        self.assertIn("HttpOnly", h["Set-Cookie"]); self.assertTrue(h["Set-Cookie"].endswith("; Secure"))

    def test_d04_sms_code_hidden_on_public_site(self):
        st, _ = post(self.base, "/api/client/send-sms", {"phone": "+7 707 000 11 22"})
        self.assertEqual(st, 200)
        self.assertEqual(app.SMS_LOG[-1]["phone"], "+7 707 000 11 22")
        app.SHOW_SMS_CODE = False
        try:
            req = urllib.request.Request(self.base + "/api/client/send-sms", data=json.dumps({"phone": "+7 707 000 11 33"}).encode(),
                                         method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r: body = json.loads(r.read())
        finally:
            app.SHOW_SMS_CODE = True
        self.assertTrue(body["ok"]); self.assertNotIn("demo_code", body)
        self.assertEqual(app.SMS_LOG[-1]["phone"], "+7 707 000 11 33")       # the code was still made (it is in the server log)

    def test_d05_logout_cookie_ends_the_session(self):
        self.assertEqual(app.session_cookie("", end=True), "sid=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
