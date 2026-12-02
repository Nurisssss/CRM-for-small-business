"""Backup/restore tests.  Run:  python tests/test_backup.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import os, sqlite3, tempfile, unittest
import backup_db

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        backup_db.DB_PATH = os.path.join(self.tmp, "t.db"); backup_db.BACKUP_DIR = os.path.join(self.tmp, "backups")
        db = sqlite3.connect(backup_db.DB_PATH)
        db.executescript("""CREATE TABLE Customer(customer_id INTEGER PRIMARY KEY, full_name TEXT, phone TEXT);
            CREATE TABLE Employee(employee_id INTEGER PRIMARY KEY); CREATE TABLE Purchase(purchase_id INTEGER PRIMARY KEY);
            CREATE TABLE Points_Log(log_id INTEGER PRIMARY KEY, customer_id INTEGER);
            INSERT INTO Customer VALUES (1,'Test One','+7 700 000 01 01'),(2,'Test Two','+7 700 000 01 02');""")
        db.commit(); db.close()
    def n(self): 
        db = sqlite3.connect(backup_db.DB_PATH); r = db.execute("SELECT COUNT(*) FROM Customer").fetchone()[0]; db.close(); return r

    def test_01_backup_creates_dated_file(self):
        backup_db.backup(); f = backup_db.backups()
        self.assertEqual(len(f), 1); self.assertRegex(os.path.basename(f[0]), r"^crm_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.db$")
    def test_02_two_backups_in_one_second_do_not_overwrite(self):
        backup_db.backup(); backup_db.backup(); self.assertEqual(len(backup_db.backups()), 2)
    def test_03_deleted_customer_comes_back_after_restore(self):
        backup_db.backup(); backup_db.delete_customer("+7 700 000 01 02"); self.assertEqual(self.n(), 1)
        backup_db.restore(None, True); self.assertEqual(self.n(), 2)
    def test_04_restore_saves_current_state_first(self):
        backup_db.backup(); backup_db.delete_customer("+7 700 000 01 02"); backup_db.restore(None, True)
        self.assertTrue(any("before_restore" in x for x in os.listdir(backup_db.BACKUP_DIR)))
    def test_05_broken_backup_is_refused_and_db_untouched(self):
        os.makedirs(backup_db.BACKUP_DIR); bad = os.path.join(backup_db.BACKUP_DIR, "crm_bad.db"); 
        with open(bad, "wb") as fh: fh.write(b"not a database")
        with self.assertRaises(SystemExit): backup_db.restore(bad, True)
        self.assertEqual(self.n(), 2)
    def test_06_restore_without_any_backup_is_refused(self):
        with self.assertRaises(SystemExit): backup_db.restore(None, True)

class RealDatabaseBackupTests(unittest.TestCase):
    TABLES = ("Customer", "Employee", "Product", "Purchase", "Purchase_Item", "Points_Log", "Customer_Note")
    def setUp(self):
        import app
        self.tmp = tempfile.mkdtemp()
        app.DB_PATH = backup_db.DB_PATH = os.path.join(self.tmp, "crm.db"); backup_db.BACKUP_DIR = os.path.join(self.tmp, "backups")
        app.init_db()
    def rows(self, path):
        db = sqlite3.connect(path)
        try: return {t: db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in self.TABLES}
        finally: db.close()

    def test_07_backup_keeps_every_row_of_every_table(self):
        before = self.rows(backup_db.DB_PATH); backup_db.backup()
        self.assertEqual(self.rows(backup_db.backups()[0]), before)
    def test_08_customer_with_purchases_cannot_be_deleted(self):
        before = self.rows(backup_db.DB_PATH)
        with self.assertRaises(SystemExit): backup_db.delete_customer("+7 700 000 01 01")
        self.assertEqual(self.rows(backup_db.DB_PATH), before)
    def test_09_restored_database_passes_both_data_checks(self):
        backup_db.backup()
        db = sqlite3.connect(backup_db.DB_PATH); db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM Customer_Note"); db.commit(); db.close()
        backup_db.restore(None, True)
        check = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "seed", "check.sql"), encoding="utf-8").read()
        import re
        db = sqlite3.connect(backup_db.DB_PATH)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM Customer_Note").fetchone()[0], 4)
        for q in re.findall(r"\n(SELECT.*?);", check, re.S): self.assertEqual(db.execute(q).fetchall(), [])
        db.close()


class AutomaticBackupTests(unittest.TestCase):
    def setUp(self):
        import app
        self.app = app; self.tmp = tempfile.mkdtemp()
        app.DB_PATH = os.path.join(self.tmp, "crm.db"); app.SESSIONS.clear(); app.init_db()
        app.AUTO_BACKUP, app.BACKUP_KEEP = True, 14; app.BACKUP_STOP.clear()
        self.folder = os.path.join(self.tmp, "backups")
        self.mgr = {"employee_id": 2, "role": "Manager"}
    def tearDown(self): self.app.BACKUP_STOP.set()
    def files(self): return backup_db.backups(self.folder)

    def test_10_backup_is_made_when_the_server_starts(self):
        self.app.start_auto_backup(every_seconds=3600)
        self.assertEqual(len(self.files()), 1)
        self.assertTrue(backup_db.is_good(self.files()[0]))
    def test_11_backup_repeats_on_schedule(self):
        self.app.start_auto_backup(every_seconds=0.3)
        import time; time.sleep(1.1)
        self.assertGreaterEqual(len(self.files()), 3)
    def test_12_only_the_newest_backups_are_kept(self):
        self.app.BACKUP_KEEP = 3
        made = [self.app.auto_backup("test") for _ in range(5)]
        self.assertEqual(set(self.files()), set(made[-3:]))
    def test_13_backup_before_merge_still_has_the_duplicate(self):
        self.app.merge_customers(self.mgr, {"source_id": 5, "target_id": 4})
        self.assertEqual(len(self.files()), 1)
        db = sqlite3.connect(self.files()[0])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM Customer WHERE customer_id=5").fetchone()[0], 1)
        db.close()
    def test_14_no_backup_no_merge(self):
        real = backup_db.make_backup
        backup_db.make_backup = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full"))
        try:
            with self.assertRaises(self.app.ApiError) as e: self.app.merge_customers(self.mgr, {"source_id": 5, "target_id": 4})
            self.assertEqual(e.exception.status, 503)
        finally: backup_db.make_backup = real
        db = sqlite3.connect(self.app.DB_PATH)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM Customer WHERE customer_id=5").fetchone()[0], 1)
        db.close()


if __name__ == "__main__": unittest.main(verbosity=2)