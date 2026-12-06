"""Tests for the one search box GET /api/search: customers, products and purchases in one answer.
Run:  python tests/test_global_search.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import tempfile, threading, unittest
from urllib.parse import quote
import app
from test_app import Api


class GlobalSearchTests(unittest.TestCase):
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

    def search(self, text, who=None):
        return (who or self.emp).call("GET", "/api/search?q=" + quote(text))

    def ids(self, r, kind, key):
        return [x[key] for x in r[kind]]

    def test_g01_answer_has_three_data_types(self):
        st, r = self.search("coffee")
        self.assertEqual(st, 200, r)
        self.assertEqual(set(r), {"query", "customers", "products", "purchases"})

    def test_g02_customer_by_name_finds_customer_and_their_purchases(self):
        _, r = self.search("madina")
        self.assertEqual(sorted(self.ids(r, "customers", "customer_id")), [4, 5])     # the demo duplicate too
        self.assertEqual(sorted(self.ids(r, "purchases", "purchase_id")), [4, 6, 9])
        self.assertEqual(r["products"], [])

    def test_g03_phone_with_or_without_spaces(self):
        for text in ("+7 700 000 01 03", "7000000103", "700 000 01 03"):
            _, r = self.search(text)
            self.assertEqual(self.ids(r, "customers", "customer_id"), [3], text)
            self.assertEqual(sorted(self.ids(r, "purchases", "purchase_id")), [3, 8], text)

    def test_g04_product_finds_product_and_receipts_with_it(self):
        _, r = self.search("mug")
        self.assertEqual(self.ids(r, "products", "product_name"), ["Mug"])
        self.assertEqual(sorted(self.ids(r, "purchases", "purchase_id")), [2, 3, 5])

    def test_g05_category_finds_products(self):
        _, r = self.search("access")
        self.assertEqual(self.ids(r, "products", "product_id"), [3])

    def test_g06_receipt_number_id_and_date(self):
        for text in ("TX1003", "tx1003", "#3", "2026-10-12"):
            _, r = self.search(text)
            self.assertEqual(self.ids(r, "purchases", "purchase_id"), [3], text)
        p = self.search("TX1003")[1]["purchases"][0]
        self.assertEqual((p["customer_name"], p["cashier"], p["payment_status"]), ("Timur Bek", "Aruzhan K.", "approved"))
        self.assertEqual(p["items"], "Coffee beans 1 kg x1, Tea box x2, Mug x2")

    def test_g07_month_finds_purchases_newest_first(self):
        _, r = self.search("2026-11")
        self.assertEqual(self.ids(r, "purchases", "purchase_id"), [7, 9])

    def test_g08_nothing_found(self):
        st, r = self.search("zzzz")
        self.assertEqual((st, r["customers"], r["products"], r["purchases"]), (200, [], [], []))

    def test_g09_too_short_is_400(self):
        for text in ("", "a", "   "):
            self.assertEqual(self.search(text)[0], 400, repr(text))

    def test_g10_like_wildcards_are_plain_text(self):
        for text in ("%%", "__", "%_"):
            _, r = self.search(text)
            self.assertEqual((r["customers"], r["products"], r["purchases"]), ([], [], []), text)

    def test_g11_no_email_or_password_in_the_answer(self):
        _, r = self.search("aigerim")
        self.assertEqual(self.ids(r, "customers", "customer_id"), [1])
        self.assertEqual(set(r["customers"][0]), {"customer_id", "full_name", "phone", "loyalty_points"})

    def test_g12_new_purchase_is_found_at_once(self):
        st, p = self.emp.call("POST", "/api/purchase", {"customer_id": 2, "payment": "approved",
                                                      "items": [{"product_id": 2, "quantity": 1}]})
        self.assertEqual(st, 201, p)
        _, r = self.search(p["payment_ref"])
        self.assertEqual(r["purchases"][0]["customer_name"], "Dana Serik")

    def test_g13_manager_can_search_too(self):
        mgr = Api(self.base); mgr.login("daniyar", "manager123")
        self.assertEqual(self.search("tea", mgr)[0], 200)

    def test_g14_not_logged_in_is_401(self):
        self.assertEqual(self.search("tea", Api(self.base))[0], 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
