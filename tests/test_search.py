"""Tests for the search functions (product search and customer search). Run:  python tests/test_search.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import tempfile, threading, unittest
import app
from test_app import Api


class SearchTests(unittest.TestCase):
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

    def setUp(self):
        app.FAILED.clear()
        self.emp = Api(self.base); self.emp.login("aruzhan", "cashier123")

    def test_s01_all_products_without_query(self):
        st, rows = self.emp.call("GET", "/api/products")
        self.assertEqual(st, 200); self.assertGreaterEqual(len(rows), 2)

    def test_s02_product_search_filters_by_name(self):
        _, all_rows = self.emp.call("GET", "/api/products")
        word = all_rows[0]["product_name"][:3].lower()
        st, rows = self.emp.call("GET", "/api/products?q=" + word)
        self.assertEqual(st, 200)
        self.assertTrue(rows and all(word in r["product_name"].lower() for r in rows))

    def test_s03_product_search_no_match_gives_empty_list(self):
        st, rows = self.emp.call("GET", "/api/products?q=zzzzqqq")
        self.assertEqual((st, rows), (200, []))

    def test_s04_percent_sign_is_not_a_wildcard(self):
        st, rows = self.emp.call("GET", "/api/products?q=%25")
        self.assertEqual((st, rows), (200, []))

    def test_s05_customer_search_by_name_part(self):
        _, ok = self.emp.call("GET", "/api/customer?phone=%2B7%20700%20000%2001%2001")
        st, rows = self.emp.call("GET", "/api/customers/search?q=" + ok["full_name"][:3])
        self.assertEqual(st, 200)
        self.assertIn(ok["customer_id"], [r["customer_id"] for r in rows])

    def test_s06_customer_search_hides_email_and_hash(self):
        st, rows = self.emp.call("GET", "/api/customers/search?q=700")
        self.assertEqual(st, 200); self.assertTrue(rows)
        for r in rows:
            self.assertNotIn("email", r); self.assertNotIn("password_hash", r)

    def test_s07_customer_search_needs_two_characters(self):
        st, _ = self.emp.call("GET", "/api/customers/search?q=a")
        self.assertEqual(st, 400)

    def test_s08_customer_search_needs_login(self):
        st, _ = Api(self.base).call("GET", "/api/customers/search?q=700")
        self.assertEqual(st, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
