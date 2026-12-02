"""Merge tests.  Run:  python tests/test_merge.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import os, re, sqlite3, tempfile, unittest

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "seed")
def read(name):
    with open(os.path.join(BASE, name), encoding="utf-8") as f: return f.read()

def new_db():
    path = os.path.join(tempfile.mkdtemp(), "merge_test.db")
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(read("schema.sql")); db.executescript(read("data.sql"))
    db.execute("""INSERT INTO Points_Log (customer_id, purchase_id, points_change, reason, created_at)
                  SELECT customer_id, NULL, loyalty_points, 'opening', '2026-11-01 00:00' FROM Customer WHERE loyalty_points > 0""")
    return db

def run_merge(db, source, target, manager=2):
    sql = read("merge_customers.sql")
    sql = re.sub(r"SELECT \d+ AS source_id", f"SELECT {source} AS source_id", sql)
    sql = re.sub(r"\d+ AS target_id", f"{target} AS target_id", sql)
    sql = re.sub(r"\d+ AS manager_id", f"{manager} AS manager_id", sql)
    try:
        db.executescript(sql)
    except sqlite3.DatabaseError:
        if db.in_transaction: db.execute("ROLLBACK")
        raise

def snapshot(db):
    return [db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in ("Customer", "Purchase", "Customer_Note", "Points_Log")]

CHECK1 = re.search(r"-- CHECK 1.*?\n(SELECT.*?);", read("check.sql"), re.S).group(1)
CHECK2 = re.search(r"-- CHECK 2.*?\n(SELECT.*?);", read("check.sql"), re.S).group(1)

def show(db, title):
    print(f"\n--- {title} ---")
    for r in db.execute("SELECT customer_id, full_name, phone, email, loyalty_points, last_updated FROM Customer WHERE customer_id IN (4,5)"):
        print("Customer  ", tuple(r))
    for r in db.execute("SELECT purchase_id, customer_id, purchase_date, total_amount FROM Purchase WHERE customer_id IN (4,5) ORDER BY purchase_id"):
        print("Purchase  ", tuple(r))
    for r in db.execute("SELECT customer_id, note_text FROM Customer_Note WHERE customer_id IN (4,5)"):
        print("Note      ", tuple(r))


class MergeTests(unittest.TestCase):
    def setUp(self): self.db = new_db()
    def tearDown(self): self.db.close()

    def test_01_duplicate_is_deleted(self):
        run_merge(self.db, 5, 4)
        self.assertIsNone(self.db.execute("SELECT 1 FROM Customer WHERE customer_id=5").fetchone())

    def test_02_kept_profile_gets_the_new_phone(self):
        run_merge(self.db, 5, 4)
        self.assertEqual(self.db.execute("SELECT customer_id FROM Customer WHERE phone='+7 701 555 04 04'").fetchone()[0], 4)
        self.assertIsNone(self.db.execute("SELECT 1 FROM Customer WHERE phone='+7 700 000 01 04'").fetchone())

    def test_03_points_are_added(self):
        run_merge(self.db, 5, 4)
        self.assertEqual(self.db.execute("SELECT loyalty_points FROM Customer WHERE customer_id=4").fetchone()[0], 24)

    def test_04_all_purchases_and_notes_move(self):
        run_merge(self.db, 5, 4)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM Purchase WHERE customer_id=4").fetchone()[0], 3)
        for t in ("Purchase", "Customer_Note", "Points_Log"):
            self.assertEqual(self.db.execute(f"SELECT COUNT(*) FROM {t} WHERE customer_id=5").fetchone()[0], 0, t)
        self.assertIn("Merged duplicate profile #5", self.db.execute("SELECT group_concat(note_text) FROM Customer_Note WHERE customer_id=4").fetchone()[0])

    def test_05_data_checks_still_pass(self):
        before = self.db.execute(CHECK1).fetchall()
        run_merge(self.db, 5, 4)
        self.assertEqual(self.db.execute(CHECK1).fetchall(), before)
        self.assertEqual(self.db.execute(CHECK2).fetchall(), [])
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_06_merge_into_itself_refused(self):
        before = snapshot(self.db)
        with self.assertRaises(sqlite3.IntegrityError): run_merge(self.db, 4, 4)
        self.assertEqual(snapshot(self.db), before)

    def test_07_unknown_customer_refused(self):
        before = snapshot(self.db)
        with self.assertRaises(sqlite3.IntegrityError): run_merge(self.db, 99, 4)
        self.assertEqual(snapshot(self.db), before)

    def test_08_employee_cannot_merge(self):
        before = snapshot(self.db)
        with self.assertRaises(sqlite3.IntegrityError): run_merge(self.db, 5, 4, manager=1)
        self.assertEqual(snapshot(self.db), before)

    def test_09_client_account_moves_with_the_new_phone(self):
        self.db.execute("UPDATE Customer SET password_hash='salt$hash' WHERE customer_id=5")
        run_merge(self.db, 5, 4)
        self.assertEqual(self.db.execute("SELECT phone, password_hash FROM Customer WHERE customer_id=4").fetchone(),
                         ("+7 701 555 04 04", "salt$hash"))

    def test_15_old_profile_into_new_keeps_the_new_phone(self):
        run_merge(self.db, 4, 5)
        self.assertEqual(self.db.execute("SELECT phone FROM Customer WHERE customer_id=5").fetchone()[0], "+7 701 555 04 04")
        note = self.db.execute("SELECT note_text FROM Customer_Note WHERE customer_id=5 ORDER BY note_id DESC").fetchone()[0]
        self.assertIn("Phone not changed", note)


class AppMergeTests(unittest.TestCase):
    def setUp(self):
        import app
        self.app = app
        app.DB_PATH = os.path.join(tempfile.mkdtemp(), "app_merge.db"); app.SESSIONS.clear(); app.FAILED.clear(); app.init_db()
        self.mgr = {"employee_id": 2, "role": "Manager"}; self.emp = {"employee_id": 1, "role": "Employee"}
    def q(self, sql, *a):
        db = self.app.connect(); r = db.execute(sql, a).fetchall(); db.close(); return r

    def test_10_duplicates_list_finds_madina(self):
        pairs = {(r["keep_id"], r["duplicate_id"]): r["reason"] for r in self.app.find_duplicates(self.mgr)}
        self.assertEqual(pairs, {(4, 5): "same name"})

    def test_11_employee_cannot_see_duplicates(self):
        with self.assertRaises(self.app.ApiError) as e: self.app.find_duplicates(self.emp)
        self.assertEqual(e.exception.status, 403)

    def test_12_client_can_log_in_after_the_merge(self):
        db = self.app.connect(); db.execute("UPDATE Customer SET password_hash=? WHERE customer_id=5", (self.app.hash_pw("madina2026"),)); db.close()
        self.app.merge_customers(self.mgr, {"source_id": 5, "target_id": 4})
        sid, s = self.app.client_login({"phone": "+7 701 555 04 04", "password": "madina2026"})
        self.assertEqual(s["customer_id"], 4)

    def test_13_merge_leaves_a_note_and_moves_everything(self):
        r = self.app.merge_customers(self.mgr, {"source_id": 5, "target_id": 4})
        self.assertEqual((r["customer"]["loyalty_points"], r["moved"]["Purchase"]), (24, 1))
        self.assertTrue(any("Merged duplicate #5" in n[0] for n in self.q("SELECT note_text FROM Customer_Note WHERE customer_id=4")))
        self.assertEqual(self.q("SELECT COUNT(*) FROM Customer WHERE customer_id=5")[0][0], 0)
        self.assertNotIn((4, 5), [(d["keep_id"], d["duplicate_id"]) for d in self.app.find_duplicates(self.mgr)])

    def test_14_login_of_the_deleted_profile_is_ended(self):
        sid, _ = self.app._client_session(5, "Madina Omar", "+7 701 555 04 04")
        self.app.merge_customers(self.mgr, {"source_id": 5, "target_id": 4})
        self.assertNotIn(sid, self.app.SESSIONS)

    def test_16_old_profile_into_new_note_says_phone_not_changed(self):
        self.app.merge_customers(self.mgr, {"source_id": 4, "target_id": 5})
        self.assertEqual(self.q("SELECT phone FROM Customer WHERE customer_id=5")[0][0], "+7 701 555 04 04")
        notes = [n[0] for n in self.q("SELECT note_text FROM Customer_Note WHERE customer_id=5")]
        self.assertTrue(any("Merged duplicate #4" in n and "Phone not changed" in n for n in notes))


if __name__ == "__main__":
    demo = new_db(); show(demo, "BEFORE the merge"); run_merge(demo, 5, 4); show(demo, "AFTER the merge (5 merged into 4)"); demo.close()
    print()
    unittest.main(verbosity=2)
