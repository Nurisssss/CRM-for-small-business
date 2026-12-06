"""Tests for the admin panel CRUD: Update and Delete of products and users (Create and Read are in test_app.py).
Run:  python tests/test_admin_crud.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import sqlite3, tempfile, threading, unittest
import app
from test_app import Api


class AdminCrudTests(unittest.TestCase):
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
        self.mgr = Api(self.base); self.mgr.login("daniyar", "manager123")
        self.emp = Api(self.base); self.emp.login("aruzhan", "cashier123")

    # ---------- helpers ----------
    def new_product(self, name, price="3.00", stock=5):
        st, p = self.mgr.call("POST", "/api/products", {"product_name": name, "category": "Test", "price": price, "stock_qty": stock})
        self.assertEqual(st, 201, p); return p

    def new_user(self, username, role="Employee"):
        st, u = self.mgr.call("POST", "/api/users", {"full_name": "Test " + username, "username": username, "password": "secret123", "role": role})
        self.assertEqual(st, 201, u); return u

    def db(self):
        c = sqlite3.connect(app.DB_PATH); c.row_factory = sqlite3.Row; return c

    # ---------- products: Update ----------
    def test_c01_manager_updates_product(self):
        p = self.new_product("Lemon tea")
        st, r = self.mgr.call("PUT", f"/api/products/{p['product_id']}",
                              {"product_name": "Lemon tea 100g", "category": "Tea", "price": "7.25", "stock_qty": 12})
        self.assertEqual(st, 200, r)
        self.assertEqual((r["product_name"], r["category"], r["price"], r["stock_qty"]), ("Lemon tea 100g", "Tea", 7.25, 12))
        _, rows = self.emp.call("GET", "/api/products?q=Lemon")
        self.assertEqual([x["price"] for x in rows], [7.25])

    def test_c02_update_checks_the_fields(self):
        p = self.new_product("Mint tea")
        url = f"/api/products/{p['product_id']}"
        for bad in ({"product_name": "M", "price": "1"}, {"product_name": "Mint tea", "price": "-1"},
                    {"product_name": "Mint tea", "price": "1", "stock_qty": -3}):
            st, _ = self.mgr.call("PUT", url, bad)
            self.assertEqual(st, 400, bad)

    def test_c03_update_cannot_take_the_name_of_another_product(self):
        p = self.new_product("Black tea")
        st, r = self.mgr.call("PUT", f"/api/products/{p['product_id']}", {"product_name": "mug", "price": "2"})
        self.assertEqual(st, 409, r)

    def test_c04_update_unknown_product_is_404(self):
        st, _ = self.mgr.call("PUT", "/api/products/99999", {"product_name": "Ghost", "price": "1"})
        self.assertEqual(st, 404)

    def test_c05_new_price_does_not_change_old_purchases(self):
        p = self.new_product("Cocoa", price="5.00", stock=10)
        st, _ = self.emp.call("POST", "/api/purchase", {"customer_id": 2, "payment": "approved",
                                                        "items": [{"product_id": p["product_id"], "quantity": 1}]})
        self.assertEqual(st, 201)
        self.mgr.call("PUT", f"/api/products/{p['product_id']}", {"product_name": "Cocoa", "price": "9.00", "stock_qty": 9})
        c = self.db()
        prices = [r[0] for r in c.execute("SELECT unit_price FROM Purchase_Item WHERE product_id=?", (p["product_id"],))]
        c.close()
        self.assertEqual(prices, [5.0])

    # ---------- products: Delete ----------
    def test_c06_manager_deletes_unsold_product(self):
        p = self.new_product("Old cups")
        st, r = self.mgr.call("DELETE", f"/api/products/{p['product_id']}")
        self.assertEqual((st, r.get("ok")), (200, True))
        _, rows = self.emp.call("GET", "/api/products?q=Old%20cups")
        self.assertEqual(rows, [])
        st, _ = self.mgr.call("DELETE", f"/api/products/{p['product_id']}")
        self.assertEqual(st, 404)

    def test_c07_sold_product_cannot_be_deleted(self):
        p = self.new_product("Sugar", stock=10)
        self.emp.call("POST", "/api/purchase", {"customer_id": 3, "payment": "approved",
                                                "items": [{"product_id": p["product_id"], "quantity": 1}]})
        st, r = self.mgr.call("DELETE", f"/api/products/{p['product_id']}")
        self.assertEqual(st, 409, r)
        _, rows = self.emp.call("GET", "/api/products?q=Sugar")
        self.assertEqual(len(rows), 1)

    # ---------- users: Update ----------
    def test_c08_manager_changes_name_and_role(self):
        u = self.new_user("upd_user")
        st, r = self.mgr.call("PUT", f"/api/users/{u['employee_id']}", {"full_name": "New Name", "role": "Manager"})
        self.assertEqual(st, 200, r)
        self.assertEqual((r["full_name"], r["role"], r["username"]), ("New Name", "Manager", "upd_user"))

    def test_c09_role_change_logs_the_user_out(self):
        u = self.new_user("role_user")
        s = Api(self.base); s.login("role_user", "secret123")
        self.assertEqual(s.call("GET", "/api/me")[0], 200)
        self.mgr.call("PUT", f"/api/users/{u['employee_id']}", {"full_name": "Role User", "role": "Manager"})
        self.assertEqual(s.call("GET", "/api/me")[0], 401)
        s2 = Api(self.base); _, me = s2.login("role_user", "secret123")
        self.assertEqual(me["role"], "Manager")

    def test_c10_manager_sets_new_password(self):
        u = self.new_user("pw_user")
        st, _ = self.mgr.call("PUT", f"/api/users/{u['employee_id']}", {"full_name": "Pw User", "role": "Employee", "password": "newpass456"})
        self.assertEqual(st, 200)
        self.assertEqual(Api(self.base).login("pw_user", "secret123")[0], 401)
        self.assertEqual(Api(self.base).login("pw_user", "newpass456")[0], 200)

    def test_c11_weak_password_or_bad_role_is_refused(self):
        u = self.new_user("bad_upd")
        url = f"/api/users/{u['employee_id']}"
        self.assertEqual(self.mgr.call("PUT", url, {"full_name": "Bad Upd", "role": "Employee", "password": "short"})[0], 400)
        self.assertEqual(self.mgr.call("PUT", url, {"full_name": "Bad Upd", "role": "Boss"})[0], 400)

    def test_c12_manager_cannot_change_own_role(self):
        _, me = self.mgr.call("GET", "/api/me")
        st, r = self.mgr.call("PUT", f"/api/users/{me['employee_id']}", {"full_name": "Daniyar S.", "role": "Employee"})
        self.assertEqual(st, 400, r)

    # ---------- users: Delete ----------
    def test_c13_manager_deletes_new_user_and_session_ends(self):
        u = self.new_user("del_user")
        s = Api(self.base); s.login("del_user", "secret123")
        st, r = self.mgr.call("DELETE", f"/api/users/{u['employee_id']}")
        self.assertEqual((st, r.get("ok")), (200, True))
        self.assertEqual(s.call("GET", "/api/me")[0], 401)
        self.assertEqual(Api(self.base).login("del_user", "secret123")[0], 401)
        _, rows = self.mgr.call("GET", "/api/users")
        self.assertNotIn("del_user", [x["username"] for x in rows])

    def test_c14_manager_cannot_delete_self(self):
        _, me = self.mgr.call("GET", "/api/me")
        self.assertEqual(self.mgr.call("DELETE", f"/api/users/{me['employee_id']}")[0], 400)

    def test_c15_user_with_sales_history_cannot_be_deleted(self):
        _, me = self.emp.call("GET", "/api/me")                 # aruzhan has purchases in the demo data
        st, r = self.mgr.call("DELETE", f"/api/users/{me['employee_id']}")
        self.assertEqual(st, 409, r)

    def test_c16_manager_can_demote_another_manager(self):
        m2 = self.new_user("second_mgr", role="Manager")
        st, r = self.mgr.call("PUT", f"/api/users/{m2['employee_id']}", {"full_name": "Second", "role": "Employee"})
        self.assertEqual((st, r.get("role")), (200, "Employee"))
        s = Api(self.base); _, me = s.login("second_mgr", "secret123")
        self.assertEqual(me["role"], "Employee")
        self.assertEqual(s.call("GET", "/api/users")[0], 403)

    # ---------- roles ----------
    def test_c17_employee_gets_403_on_update_and_delete(self):
        p = self.new_product("Forbidden tea")
        u = self.new_user("forbid_user")
        self.assertEqual(self.emp.call("PUT", f"/api/products/{p['product_id']}", {"product_name": "X tea", "price": "1"})[0], 403)
        self.assertEqual(self.emp.call("DELETE", f"/api/products/{p['product_id']}")[0], 403)
        self.assertEqual(self.emp.call("PUT", f"/api/users/{u['employee_id']}", {"full_name": "Hacker", "role": "Manager"})[0], 403)
        self.assertEqual(self.emp.call("DELETE", f"/api/users/{u['employee_id']}")[0], 403)

    def test_c18_not_logged_in_gets_401(self):
        anon = Api(self.base)
        self.assertEqual(anon.call("DELETE", "/api/products/1")[0], 401)
        self.assertEqual(anon.call("PUT", "/api/users/1", {"full_name": "X", "role": "Manager"})[0], 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
