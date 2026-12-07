"""CRM for Small Business - prototype (Week 13).
Only the Python standard library is used. Run:  python app.py   then open http://localhost:8000
Main process: employee logs in -> finds customer by phone -> adds products (optionally pays part of the bill with bonus points)
-> card terminal result -> purchase saved in ONE transaction (stock, bonus points and the points ledger updated, or everything rolled back).
"""
import hashlib, json, os, re, secrets, sqlite3, threading, time

import hashlib, json, os, re, secrets, sqlite3
from datetime import datetime
from decimal import Decimal, ROUND_DOWN
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error, urllib.request
from urllib.parse import urlparse, parse_qs, urlencode

BASE = os.path.dirname(os.path.abspath(__file__))
SEED_DIR = os.path.join(BASE, "..", "seed")
DB_PATH = os.environ.get("CRM_DB", os.path.join(BASE, "crm.db"))
PHONE_RE = re.compile(r"^\+7 \d{3} \d{3} \d{2} \d{2}$")   # Kazakhstan format: +7 XXX XXX XX XX
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
USERNAME_RE = re.compile(r"^[a-z0-9_]{3,30}$")              # login name: small letters, digits, underscore
SESSIONS = {}          # session id -> {"employee_id", "username", "role", "name", "last_seen"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")      # simple e-mail check (optional field)

# ---------- security settings (Week 12) ----------
MAX_FAILED_LOGINS = 5                    # five failed attempts from one IP trigger a temporary lock
LOCK_SECONDS = 15 * 60                   # how long the lock lasts
SESSION_IDLE_SECONDS = 30 * 60           # a session with no request for 30 minutes expires (401)
# ---------- hosting (local by default; on Render these come from render.yaml) ----------
HOST = os.environ.get("CRM_HOST", "127.0.0.1")              # 0.0.0.0 on a hosting platform
PORT = int(os.environ.get("PORT", "8000"))                 # the platform tells the app which port to use
TRUST_PROXY = os.environ.get("CRM_TRUST_PROXY", "0") == "1"    # behind the platform's proxy: the visitor's IP is in X-Forwarded-For
SECURE_COOKIE = os.environ.get("CRM_SECURE_COOKIE", "0") == "1"  # HTTPS site: the browser sends the login cookie only over HTTPS
SHOP_CODE = os.environ.get("CRM_SHOP_CODE", "SHOP-2026")   # needed to register; set your own: CRM_SHOP_CODE=... python app.py
MAX_FAILED_SHOP_CODES = 5                # five wrong shop codes from one IP lock the registration page for LOCK_SECONDS
FAILED = {}                              # client IP -> {"count": wrong attempts in a row, "locked_until": time}  (key "shopcode:IP" = shop code guesses)
SEC_LOCK = threading.Lock()              # the server handles requests in threads, so the counters need a lock
# ---------- SMS verification for client registration (Almas) ----------
SMS_TTL_SECONDS = 5 * 60                 # verification code is valid for 5 minutes
SMS_RESEND_SECONDS = 30                  # minimum pause between resending codes to the same phone
SMS_MAX_ATTEMPTS = 5                     # max wrong code entries before code invalidation
SMS_PROVIDER = os.environ.get("CRM_SMS_PROVIDER", "console").strip().lower()  # 'mobizon' | 'console' | 'twilio' | 'smsc'
MOBIZON_DOMAIN = os.environ.get("MOBIZON_DOMAIN", "api.mobizon.kz").strip()
MOBIZON_API_KEY = os.environ.get("MOBIZON_API_KEY", "").strip()
MOBIZON_SENDER = os.environ.get("MOBIZON_SENDER", "").strip()
SHOW_SMS_CODE = os.environ.get("CRM_SHOW_SMS_CODE", "1") == "1"   # console provider: show the code on the page (local demo); 0 = only in the server log
SMS_CODES = {}                           # normalized phone -> {"code", "expires_at", "sent_at", "attempts"}
SMS_LOG = []                             # recent sent SMS records (for console/demo visibility & tests)
SMS_LOCK = threading.Lock()



def _now():                              # one place for the clock, so the tests can move time forward
    return time.time()

def _same_account(a, b):
    """True when two sessions belong to the same person: the same employee, or the same client (customer)."""
    if "Client" in (a["role"], b["role"]):
        return a["role"] == b["role"] and a.get("customer_id") == b.get("customer_id")
    return a.get("employee_id") == b.get("employee_id")

def cancel_other_sessions(user):
    """After a password change: every OTHER login of the same account is closed, so a stolen or forgotten session stops working.
    `user` is the current session object; it stays. Returns how many sessions were closed."""
    with SEC_LOCK:
        others = [sid for sid, s in list(SESSIONS.items()) if s is not user and _same_account(s, user)]
        for sid in others: del SESSIONS[sid]
    return len(others)

# ---------- loyalty points rules (change the numbers here; everything else uses these constants) ----------
# All money is in US dollars ($). Points are small on purpose: 1 point = 1 cent, so a normal purchase earns a visible number of points.
POINTS_RATE = Decimal("0.03")            # cashback: 3 % of the money PAID IN MONEY comes back as points (not on the part paid with points)
POINT_VALUE = Decimal("0.01")            # 1 point is worth $0.01 when spent (100 points = $1)
MAX_REDEEM_SHARE = Decimal("0.30")       # points may pay at most 30 % of one bill
MAX_EARN_PER_PURCHASE = 5000             # safety cap: one purchase never earns more than 5000 points (= $50)
# ---------- discount rules ----------
MIN_DISCOUNT_ORDER = Decimal("5000.00")

DISCOUNT_BONUS_SHARE = Decimal("0.30")

LOYALTY_DISCOUNT_RATE = Decimal("0.10")

class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message); self.status, self.message = status, message


#passwords (never stored in clear text)
def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    return f"{salt}${digest}"

def check_pw(password, stored):
    salt = stored.split("$")[0]
    return secrets.compare_digest(hash_pw(password, salt), stored)


#database
def connect():
    db = sqlite3.connect(DB_PATH, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.row_factory = sqlite3.Row
    return db

LEDGER_DDL = """CREATE TABLE IF NOT EXISTS Points_Log (
  log_id        INTEGER PRIMARY KEY,
  customer_id   INTEGER      NOT NULL REFERENCES Customer(customer_id),
  purchase_id   INTEGER      REFERENCES Purchase(purchase_id),
  points_change INTEGER      NOT NULL CHECK (points_change <> 0),
  reason        VARCHAR(12)  NOT NULL CHECK (reason IN ('opening','earned','spent','correction')),
  created_at    TIMESTAMP    NOT NULL
)"""

def ensure_points_log():
    """Runs at every start. Creates the Points_Log table if it is missing (old crm.db, or schema.sql without it),
    and if the ledger is empty, turns every current balance into an 'opening' row, so balance = sum of the ledger from day one."""
    db = connect()
    db.execute(LEDGER_DDL)
    if db.execute("SELECT COUNT(*) FROM Points_Log").fetchone()[0] == 0:
        db.execute("INSERT INTO Points_Log (customer_id, purchase_id, points_change, reason, created_at) "
                   "SELECT customer_id, NULL, loyalty_points, 'opening', datetime('now') FROM Customer WHERE loyalty_points > 0")
    db.close()

def ensure_client_support():
    """Runs at every start (old crm.db too): adds the login column for client accounts to Customer."""
    db = connect()
    if "password_hash" not in [r["name"] for r in db.execute("PRAGMA table_info(Customer)")]:
        db.execute("ALTER TABLE Customer ADD COLUMN password_hash VARCHAR(255)")
    db.close()


def ensure_purchase_discount():
    """Add discount_amount to existing Purchase tables without deleting old data."""
    db = connect()
    try:
        columns = [row["name"] for row in db.execute("PRAGMA table_info(Purchase)")]
        if "discount_amount" not in columns:
            db.execute(
                "ALTER TABLE Purchase ADD COLUMN discount_amount "
                "DECIMAL(10,2) NOT NULL DEFAULT 0"
            )
    finally:
        db.close()

def init_db():
    if not os.path.exists(DB_PATH):
        db = connect()
        with open(os.path.join(SEED_DIR, "schema.sql")) as f: db.executescript(f.read())
        with open(os.path.join(SEED_DIR, "data.sql")) as f: db.executescript(f.read())
        # demo accounts (change these passwords before any real use)
        if db.execute("UPDATE Employee SET password_hash=? WHERE username='aruzhan'", (hash_pw("cashier123"),)).rowcount == 0:
            db.execute("INSERT INTO Employee (full_name, role, username, password_hash) VALUES ('Aruzhan K.', 'Employee', 'aruzhan', ?)",
                       (hash_pw("cashier123"),))      # data.sql in this copy has no 'aruzhan': create the demo cashier
        db.execute("UPDATE Employee SET password_hash=? WHERE username='daniyar'", (hash_pw("manager123"),))
        db.close()
    ensure_points_log()
    ensure_client_support()
    ensure_purchase_discount()



# ---------- automatic backup ----------
AUTO_BACKUP = os.environ.get("CRM_AUTO_BACKUP", "1") != "0"
BACKUP_EVERY_HOURS = float(os.environ.get("CRM_BACKUP_HOURS", "24"))
BACKUP_KEEP = int(os.environ.get("CRM_BACKUP_KEEP", "14"))
BACKUP_STOP = threading.Event()

def backup_folder():
    return os.environ.get("CRM_BACKUP_DIR") or os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "backups")

def auto_backup(reason):
    import backup_db
    try:
        path = backup_db.make_backup(DB_PATH, backup_folder(), BACKUP_KEEP)
        print(f"Backup ({reason}): {os.path.relpath(path)}")
        return path
    except Exception as e:
        print(f"Backup FAILED ({reason}): {e}")
        return None

def start_auto_backup(every_seconds=None):
    if not AUTO_BACKUP: return
    every = every_seconds or BACKUP_EVERY_HOURS * 3600
    auto_backup("server start")
    def loop():
        while not BACKUP_STOP.wait(every): auto_backup("daily")
    threading.Thread(target=loop, daemon=True).start()


# ---------- business functions ----------
# ---------- business functions ----------
def login(data, client_ip="unknown"):
    user, pw = str(data.get("username", "")), str(data.get("password", ""))
    key = client_ip
    with SEC_LOCK:                                    # locked? refuse before even looking at the password
        f = FAILED.get(key)
        if f and f["locked_until"]:
            if f["locked_until"] > _now():
                minutes = int((f["locked_until"] - _now()) // 60) + 1
                raise ApiError(429, f"Too many wrong attempts. Try again in {minutes} minute(s)")
            del FAILED[key]                           # the lock is over: start counting again
    db = connect()
    row = db.execute("SELECT * FROM Employee WHERE username=?", (user,)).fetchone()
    db.close()
    if not row or not check_pw(pw, row["password_hash"]):
        with SEC_LOCK:                                # failed attempts are counted by IP, regardless of the username
            f = FAILED.setdefault(key, {"count": 0, "locked_until": 0})
            f["count"] += 1
            if f["count"] >= MAX_FAILED_LOGINS:
                f["locked_until"] = _now() + LOCK_SECONDS
        raise ApiError(401, "Wrong username or password")
    with SEC_LOCK:
        FAILED.pop(key, None)                         # a good login clears the counter
    sid = secrets.token_urlsafe(24)
    SESSIONS[sid] = {"employee_id": row["employee_id"], "username": row["username"], "role": row["role"],
                     "name": row["full_name"], "last_seen": _now()}
    return sid, SESSIONS[sid]

# ---------- users: registration, adding users, passwords (Week 11) ----------
def validate_password(pw):
    if not isinstance(pw, str) or len(pw) < 8 or len(pw) > 72:
        raise ApiError(400, "Password must be 8-72 characters")
    if not (re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw)):
        raise ApiError(400, "Password must contain at least one letter and one digit")

def add_user(data, role):
    """Creates an Employee row. Used by public registration (role always Employee) and by a Manager (Employee or Manager)."""
    name = str(data.get("full_name", "")).strip()
    username = str(data.get("username", "")).strip().lower()
    password = data.get("password", "")
    if not (2 <= len(name) <= 80):
        raise ApiError(400, "Full name must be 2-80 characters")
    if not USERNAME_RE.match(username):
        raise ApiError(400, "Username: 3-30 characters, small letters, digits or _")
    validate_password(password)
    db = connect()
    try:
        if db.execute("SELECT 1 FROM Employee WHERE username=?", (username,)).fetchone():
            raise ApiError(409, "This username is already taken")
        cur = db.execute("INSERT INTO Employee (full_name, role, username, password_hash) VALUES (?,?,?,?)",
                         (name, role, username, hash_pw(password)))
        return {"employee_id": cur.lastrowid, "username": username, "full_name": name, "role": role}
    finally:
        db.close()

def register(data, client_ip="unknown"):              # public page, but the shop code is required (Manager can also use /api/users)
    key = "shopcode:" + client_ip                     # its own counter: wrong shop codes do not lock the normal login
    with SEC_LOCK:                                    # locked? refuse before even looking at the code
        f = FAILED.get(key)
        if f and f["locked_until"]:
            if f["locked_until"] > _now():
                minutes = int((f["locked_until"] - _now()) // 60) + 1
                raise ApiError(429, f"Too many wrong shop codes. Try again in {minutes} minute(s)")
            del FAILED[key]                           # the lock is over: start counting again
    code = str(data.get("shop_code", ""))
    if not secrets.compare_digest(code.encode(), SHOP_CODE.encode()):
        with SEC_LOCK:
            f = FAILED.setdefault(key, {"count": 0, "locked_until": 0})
            f["count"] += 1
            if f["count"] >= MAX_FAILED_SHOP_CODES:
                f["locked_until"] = _now() + LOCK_SECONDS
        raise ApiError(403, "Wrong or missing shop code - ask your manager")
    with SEC_LOCK:
        FAILED.pop(key, None)                         # the right code clears the counter
    return add_user(data, "Employee")

def create_user(user, data):                          # Manager only: choose the role
    require_manager(user)
    role = data.get("role", "Employee")
    if role not in ("Employee", "Manager"):
        raise ApiError(400, "role must be 'Employee' or 'Manager'")
    return add_user(data, role)

def list_users(user):
    require_manager(user)
    db = connect()
    rows = [dict(r) for r in db.execute("SELECT employee_id, full_name, username, role FROM Employee ORDER BY employee_id")]
    db.close(); return rows                           # password_hash is never sent to the browser

def end_sessions_of_employee(employee_id, keep=None):
    """Closes every login of one employee (after a role change, a new password or a delete). `keep` = a session that stays."""
    with SEC_LOCK:
        for sid in [sid for sid, s in SESSIONS.items() if s is not keep and s.get("role") != "Client" and s.get("employee_id") == employee_id]:
            del SESSIONS[sid]

def _manager_count(db):
    return db.execute("SELECT COUNT(*) FROM Employee WHERE role='Manager'").fetchone()[0]

def update_user(user, employee_id, data):
    """Manager only: change the full name and the role of a user, and optionally set a new password.
    The username stays the same. You cannot change your own role, and the shop always keeps at least one Manager."""
    require_manager(user)
    name = str(data.get("full_name", "")).strip()
    role = data.get("role", "")
    password = data.get("password") or ""
    if not (2 <= len(name) <= 80):
        raise ApiError(400, "Full name must be 2-80 characters")
    if role not in ("Employee", "Manager"):
        raise ApiError(400, "role must be 'Employee' or 'Manager'")
    if password:
        validate_password(password)
    db = connect()
    try:
        row = db.execute("SELECT role FROM Employee WHERE employee_id=?", (employee_id,)).fetchone()
        if not row:
            raise ApiError(404, "User not found")
        if employee_id == user["employee_id"] and role != row["role"]:
            raise ApiError(400, "You cannot change your own role")
        if row["role"] == "Manager" and role != "Manager" and _manager_count(db) <= 1:
            raise ApiError(409, "The shop must keep at least one Manager")
        db.execute("UPDATE Employee SET full_name=?, role=? WHERE employee_id=?", (name, role, employee_id))
        if password:
            db.execute("UPDATE Employee SET password_hash=? WHERE employee_id=?", (hash_pw(password), employee_id))
        if password or role != row["role"]:
            end_sessions_of_employee(employee_id, keep=user)   # they log in again with the new role / password
        if employee_id == user["employee_id"]:
            user["name"] = name
        out = db.execute("SELECT employee_id, full_name, username, role FROM Employee WHERE employee_id=?", (employee_id,)).fetchone()
        return dict(out)
    finally:
        db.close()

def delete_user(user, employee_id):
    """Manager only: delete a user who has no purchases and no notes (the history must keep who served the customer).
    You cannot delete yourself; the last Manager cannot be deleted."""
    require_manager(user)
    if employee_id == user["employee_id"]:
        raise ApiError(400, "You cannot delete your own account")
    db = connect()
    try:
        row = db.execute("SELECT username, role FROM Employee WHERE employee_id=?", (employee_id,)).fetchone()
        if not row:
            raise ApiError(404, "User not found")
        if row["role"] == "Manager" and _manager_count(db) <= 1:
            raise ApiError(409, "The shop must keep at least one Manager")
        used = (db.execute("SELECT 1 FROM Purchase WHERE employee_id=?", (employee_id,)).fetchone() or
                db.execute("SELECT 1 FROM Customer_Note WHERE employee_id=?", (employee_id,)).fetchone())
        if used:
            raise ApiError(409, "This user has purchases or notes in the history and cannot be deleted")
        db.execute("DELETE FROM Employee WHERE employee_id=?", (employee_id,))
        end_sessions_of_employee(employee_id)
        return {"ok": True, "employee_id": employee_id, "username": row["username"]}
    finally:
        db.close()

def change_password(user, data):
    old, new = data.get("current_password", ""), data.get("new_password", "")
    validate_password(new)
    db = connect()
    try:
        row = db.execute("SELECT password_hash FROM Employee WHERE employee_id=?", (user["employee_id"],)).fetchone()
        if not row or not check_pw(str(old), row["password_hash"]):
            raise ApiError(403, "Current password is wrong")
        db.execute("UPDATE Employee SET password_hash=? WHERE employee_id=?", (hash_pw(new), user["employee_id"]))
        cancel_other_sessions(user)                   # every other login of this employee is closed; this one stays
        return {"ok": True}
    finally:
        db.close()


def find_customer(user, phone):
    if not PHONE_RE.match(phone or ""):
        raise ApiError(400, "Phone must look like +7 700 000 01 01")
    db = connect()
    c = db.execute("SELECT * FROM Customer WHERE phone=?", (phone,)).fetchone()
    db.close()
    if not c:
        raise ApiError(404, "Customer not found")
    out = {"customer_id": c["customer_id"], "full_name": c["full_name"], "phone": c["phone"], "loyalty_points": c["loyalty_points"]}
    if user["role"] == "Manager":                       # employees do not see email or last_updated
        out.update(email=c["email"], last_updated=c["last_updated"])
    return out

def normalize_phone(raw):
    """Accepts +7 700 000 01 01, +77000000101, 87000000101, 7000000101 ... and returns the stored format, or None."""
    s = str(raw or "").strip()
    if PHONE_RE.match(s): return s
    if not re.fullmatch(r"[+\d\s\-()]+", s): return None
    digits = re.sub(r"\D", "", s)
    if len(digits) == 11 and digits[0] in "78": digits = digits[1:]
    elif len(digits) != 10: return None
    return f"+7 {digits[0:3]} {digits[3:6]} {digits[6:8]} {digits[8:10]}"

def create_customer(user, data):
    """Any logged-in employee can register a new loyalty customer (starts with 0 points)."""
    name = str(data.get("full_name") or data.get("name") or "").strip()
    phone = normalize_phone(data.get("phone"))
    email = str(data.get("email") or "").strip()
    if not (2 <= len(name) <= 80):
        raise ApiError(400, "Full name must be 2-80 characters")
    if not phone:
        raise ApiError(400, "Phone must look like +7 700 000 01 01")
    if email and (len(email) > 100 or not EMAIL_RE.match(email)):
        raise ApiError(400, "E-mail is not valid (or leave it empty)")
    db = connect()
    try:
        if db.execute("SELECT 1 FROM Customer WHERE phone=?", (phone,)).fetchone():
            raise ApiError(409, f"A customer with the phone {phone} already exists - find them by phone")
        try:
            db.execute("INSERT INTO Customer (full_name, phone, email, loyalty_points, last_updated) VALUES (?,?,?,0,?)",
                       (name, phone, email or None, datetime.now().strftime("%Y-%m-%d")))
        except sqlite3.IntegrityError:                # two people registered the same phone at the same moment
            raise ApiError(409, f"A customer with the phone {phone} already exists - find them by phone")
    finally:
        db.close()
    return find_customer(user, phone)

# ---------- client accounts: sign up, log in, own page (Week 13) ----------
def _dispatch_sms(phone, text):
    """Sends an SMS via configured provider:
    - 'mobizon': uses MOBIZON_DOMAIN and MOBIZON_API_KEY
    - 'twilio': uses TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM
    - 'smsc': uses SMSC_LOGIN, SMSC_PASSWORD, SMSC_SENDER (popular in KZ/CIS)
    - 'console': prints to server terminal and stores in SMS_LOG for local demo/testing."""
    provider = os.environ.get("CRM_SMS_PROVIDER", SMS_PROVIDER).strip().lower()
    digits = re.sub(r"\D", "", phone)
    e164 = f"+{digits}"

    if provider == "mobizon":
        domain = os.environ.get("MOBIZON_DOMAIN", MOBIZON_DOMAIN).strip()
        api_key = os.environ.get("MOBIZON_API_KEY", MOBIZON_API_KEY).strip()
        sender = os.environ.get("MOBIZON_SENDER", MOBIZON_SENDER).strip()
        if not (domain and api_key):
            raise ApiError(500, "Mobizon SMS credentials are not configured")
        params = {"recipient": digits, "text": text, "apiKey": api_key}
        if sender:
            params["from"] = sender
        url = f"https://{domain}/service/message/sendsmsmessage"
        data = urlencode(params).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_body = resp.read().decode("utf-8", errors="ignore") or "{}"
                body = json.loads(raw_body)
                if body.get("code") != 0:
                    err_msg = body.get("message") or f"Mobizon error code {body.get('code')}"
                    raise ApiError(502, f"Mobizon error: {err_msg}")
        except urllib.error.URLError as e:
            raise ApiError(502, f"Failed to send SMS via Mobizon: {e}")
        return "mobizon"

    if provider == "twilio":
        sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
        token = os.environ.get("TWILIO_AUTH_TOKEN", "")
        sender = os.environ.get("TWILIO_FROM", "")
        if not (sid and token and sender):
            raise ApiError(500, "Twilio SMS credentials are not configured")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        data = urlencode({"To": e164, "From": sender, "Body": text}).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        import base64
        auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
        req.add_header("Authorization", f"Basic {auth}")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status not in (200, 201):
                    raise ApiError(502, "SMS gateway returned an error")
        except urllib.error.URLError as e:
            raise ApiError(502, f"Failed to send SMS via Twilio: {e}")
        return "twilio"

    if provider == "smsc":
        login_v = os.environ.get("SMSC_LOGIN", "")
        psw_v = os.environ.get("SMSC_PASSWORD", "")
        sender = os.environ.get("SMSC_SENDER", "")
        if not (login_v and psw_v):
            raise ApiError(500, "SMSC.kz credentials are not configured")
        params = {"login": login_v, "psw": psw_v, "phones": e164, "mes": text, "fmt": 3}
        if sender:
            params["sender"] = sender
        url = "https://smsc.kz/sys/send.php?" + urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
                if "error" in body:
                    raise ApiError(502, f"SMSC error: {body.get('error')}")
        except urllib.error.URLError as e:
            raise ApiError(502, f"Failed to send SMS via SMSC: {e}")
        return "smsc"

    # Default 'console' gateway (works offline without paid API keys; prints code to terminal)
    print(f"[SMS -> {phone}] {text}", flush=True)              # flush: on a hosting platform the code appears in the logs at once
    return "console"

def send_client_sms(data, client_ip="unknown"):
    """Generates and sends a 6-digit SMS verification code for client registration.
    A phone that is already a shop customer (registered by the cashier) gets a code too: with it the client opens
    an online account for the SAME customer, so points and history stay. `existing_customer` tells the page."""
    phone = normalize_phone(data.get("phone"))
    if not phone:
        raise ApiError(400, "Phone must look like +7 700 000 01 01")
    db = connect()
    try:
        c = db.execute("SELECT password_hash FROM Customer WHERE phone=?", (phone,)).fetchone()
        if c and c["password_hash"]:
            raise ApiError(409, "This phone already has an account - please log in")
    finally:
        db.close()
    res = _send_code(phone)
    res["existing_customer"] = bool(c)
    return res

def _send_code(phone):
    now = _now()
    with SMS_LOCK:
        existing = SMS_CODES.get(phone)
        if existing and (now - existing["sent_at"]) < SMS_RESEND_SECONDS:
            wait = int(SMS_RESEND_SECONDS - (now - existing["sent_at"])) + 1
            raise ApiError(429, f"Please wait {wait}s before requesting another SMS code")
        code = f"{secrets.randbelow(1_000_000):06d}"
        SMS_CODES[phone] = {
            "code": code,
            "expires_at": now + SMS_TTL_SECONDS,
            "sent_at": now,
            "attempts": 0,
        }

    msg = f"CRM Loyalty verification code: {code}. Valid for 5 minutes."
    try:
        mode = _dispatch_sms(phone, msg)
    except Exception:
        with SMS_LOCK:
            SMS_CODES.pop(phone, None)
        raise

    with SMS_LOCK:
        SMS_LOG.append({"phone": phone, "code": code, "sent_at": now, "provider": mode})
        if len(SMS_LOG) > 50:
            del SMS_LOG[:-50]

    res = {"ok": True, "phone": phone, "expires_in": SMS_TTL_SECONDS, "provider": mode}
    if mode == "console" and SHOW_SMS_CODE:                  # never on a public site: the code would be visible to anyone
        res["demo_code"] = code
    return res

def _verify_client_sms(phone, code_raw):
    code = str(code_raw or "").strip()
    if not re.fullmatch(r"\d{6}", code):
        raise ApiError(400, "Enter the 6-digit SMS verification code")
    now = _now()
    with SMS_LOCK:
        entry = SMS_CODES.get(phone)
        if not entry:
            raise ApiError(400, "Request an SMS verification code first")
        if entry["expires_at"] < now:
            SMS_CODES.pop(phone, None)
            raise ApiError(400, "SMS code has expired - request a new one")
        if not secrets.compare_digest(entry["code"], code):
            entry["attempts"] += 1
            if entry["attempts"] >= SMS_MAX_ATTEMPTS:
                SMS_CODES.pop(phone, None)
                raise ApiError(429, "Too many wrong SMS codes - request a new code")
            raise ApiError(400, "Wrong SMS verification code")
        SMS_CODES.pop(phone, None)

def _client_session(customer_id, name, phone):
    sid = secrets.token_urlsafe(24)
    SESSIONS[sid] = {"customer_id": customer_id, "username": phone, "role": "Client", "name": name, "last_seen": _now()}
    return sid, SESSIONS[sid]

def client_register(data):
    """A client signs up alone: full name, phone, SMS verification code, e-mail (required) and a checked password.
    He is logged in at once after verifying the SMS code.
    If the phone already belongs to a shop customer without an online account, the account is opened for THAT customer:
    the SMS code proves the phone is his, his points, purchases and customer ID stay, and the name from the shop is kept."""
    name = str(data.get("full_name") or "").strip()
    phone = normalize_phone(data.get("phone"))
    email = str(data.get("email") or "").strip()
    password = data.get("password", "")
    sms_code = data.get("sms_code", "")
    if not (2 <= len(name) <= 80): raise ApiError(400, "Full name must be 2-80 characters")
    if not phone: raise ApiError(400, "Phone must look like +7 700 000 01 01")
    if not email or len(email) > 100 or not EMAIL_RE.match(email): raise ApiError(400, "A valid e-mail is required")
    validate_password(password)
    db = connect()
    try:
        c = db.execute("SELECT customer_id, full_name, password_hash FROM Customer WHERE phone=?", (phone,)).fetchone()
        if c and c["password_hash"]:
            raise ApiError(409, "This phone already has an account - please log in")
        _verify_client_sms(phone, sms_code)            # nothing is changed without the right SMS code
        if c:                                          # shop customer: open the online account for the same row
            cur = db.execute("UPDATE Customer SET password_hash=?, email=?, last_updated=? WHERE customer_id=? AND password_hash IS NULL",
                             (hash_pw(password), email, datetime.now().strftime("%Y-%m-%d"), c["customer_id"]))
            if cur.rowcount != 1:                      # someone opened it at the same moment
                raise ApiError(409, "This phone already has an account - please log in")
            return _client_session(c["customer_id"], c["full_name"], phone)
        try:
            cid = db.execute("INSERT INTO Customer (full_name, phone, email, loyalty_points, last_updated, password_hash) VALUES (?,?,?,0,?,?)",
                             (name, phone, email, datetime.now().strftime("%Y-%m-%d"), hash_pw(password))).lastrowid
        except sqlite3.IntegrityError:                # the same phone registered at the same moment
            raise ApiError(409, "This phone already has an account - please log in")
    finally:
        db.close()
    return _client_session(cid, name, phone)

def client_login(data, client_ip="unknown"):
    phone = normalize_phone(data.get("phone"))
    pw = str(data.get("password", ""))
    key = client_ip
    with SEC_LOCK:                                    # same IP-based lock rule as staff: five wrong passwords lock for 15 minutes
        f = FAILED.get(key)
        if f and f["locked_until"]:
            if f["locked_until"] > _now():
                raise ApiError(429, f"Too many wrong attempts. Try again in {int((f['locked_until'] - _now()) // 60) + 1} minute(s)")
            del FAILED[key]
    row = None
    if phone:
        db = connect()
        row = db.execute("SELECT customer_id, full_name, password_hash FROM Customer WHERE phone=?", (phone,)).fetchone()
        db.close()
    if not row or not row["password_hash"] or not check_pw(pw, row["password_hash"]):
        with SEC_LOCK:
            f = FAILED.setdefault(key, {"count": 0, "locked_until": 0})
            f["count"] += 1
            if f["count"] >= MAX_FAILED_LOGINS: f["locked_until"] = _now() + LOCK_SECONDS
        raise ApiError(401, "Wrong phone or password")
    with SEC_LOCK: FAILED.pop(key, None)
    return _client_session(row["customer_id"], row["full_name"], phone)

def require_client(user):
    if user["role"] != "Client":
        raise ApiError(403, "Only for client accounts")

def client_me(user):
    require_client(user)
    db = connect()
    c = db.execute("SELECT full_name, phone, email, loyalty_points, last_updated FROM Customer WHERE customer_id=?", (user["customer_id"],)).fetchone()
    db.close()
    if not c: raise ApiError(404, "Customer not found")
    return dict(c)

def client_points(user):
    require_client(user)
    return points_history(user["customer_id"])

def client_change_password(user, data):
    require_client(user)
    old, new = data.get("current_password", ""), data.get("new_password", "")
    validate_password(new)
    db = connect()
    try:
        row = db.execute("SELECT password_hash FROM Customer WHERE customer_id=?", (user["customer_id"],)).fetchone()
        if not row or not row["password_hash"] or not check_pw(str(old), row["password_hash"]):
            raise ApiError(403, "Current password is wrong")
        db.execute("UPDATE Customer SET password_hash=? WHERE customer_id=?", (hash_pw(new), user["customer_id"]))
        cancel_other_sessions(user)                   # every other login of this client is closed; this one stays
        return {"ok": True}
    finally:
        db.close()

# ---------- client: change phone number, forgot password ----------
def client_change_phone_sms(user, data):
    require_client(user)
    phone = normalize_phone(data.get("new_phone"))
    if not phone: raise ApiError(400, "Phone must look like +7 700 000 01 01")
    db = connect()
    try:
        c = db.execute("SELECT customer_id FROM Customer WHERE phone=?", (phone,)).fetchone()
    finally:
        db.close()
    if c and c["customer_id"] == user["customer_id"]: raise ApiError(400, "This is already your phone number")
    if c: raise ApiError(409, "This phone belongs to another customer - ask the cashier")
    return _send_code(phone)

def client_change_phone(user, data):
    require_client(user)
    phone = normalize_phone(data.get("new_phone"))
    if not phone: raise ApiError(400, "Phone must look like +7 700 000 01 01")
    _verify_client_sms(phone, data.get("sms_code", ""))
    db = connect()
    try:
        db.execute("UPDATE Customer SET phone=?, last_updated=? WHERE customer_id=?",
                   (phone, datetime.now().strftime("%Y-%m-%d"), user["customer_id"]))
    except sqlite3.IntegrityError:
        raise ApiError(409, "This phone belongs to another customer - ask the cashier")
    finally:
        db.close()
    with SEC_LOCK:
        for s in SESSIONS.values():
            if s.get("role") == "Client" and s.get("customer_id") == user["customer_id"]: s["username"] = phone
    return {"ok": True, "phone": phone}

def _client_with_account(phone):
    db = connect()
    try:
        c = db.execute("SELECT customer_id, full_name, password_hash FROM Customer WHERE phone=?", (phone,)).fetchone()
    finally:
        db.close()
    if not c or not c["password_hash"]:
        raise ApiError(404, "No online account with this phone - sign up, or ask the cashier")
    return c

def client_forgot_sms(data):
    phone = normalize_phone(data.get("phone"))
    if not phone: raise ApiError(400, "Phone must look like +7 700 000 01 01")
    _client_with_account(phone)
    return _send_code(phone)

def client_reset_password(data):
    phone = normalize_phone(data.get("phone"))
    if not phone: raise ApiError(400, "Phone must look like +7 700 000 01 01")
    new = data.get("new_password", "")
    validate_password(new)
    c = _client_with_account(phone)
    _verify_client_sms(phone, data.get("sms_code", ""))
    db = connect()
    try:
        db.execute("UPDATE Customer SET password_hash=? WHERE customer_id=?", (hash_pw(new), c["customer_id"]))
    finally:
        db.close()
    with SEC_LOCK:
        for sid in [sid for sid, s in list(SESSIONS.items()) if s.get("role") == "Client" and s.get("customer_id") == c["customer_id"]]:
            del SESSIONS[sid]
    return _client_session(c["customer_id"], c["full_name"], phone)



def _product_has_category(db):
    cols = [r["name"] for r in db.execute("PRAGMA table_info(Product)")]
    return "category" in cols

def list_products(search=None, category=None, in_stock_only=False):
    db = connect()
    try:
        has_cat = _product_has_category(db)
        select_cols = "product_id, product_name, category, price, stock_qty" if has_cat else "product_id, product_name, '' AS category, price, stock_qty"
        clauses = []
        params = []

        search = (search or "").strip()[:50]
        if search:
            like = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            if has_cat:
                clauses.append("(product_name LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\')")
                params.extend([like, like])
            else:
                clauses.append("product_name LIKE ? ESCAPE '\\'")
                params.append(like)

        category = (category or "").strip()[:50]
        if category and has_cat:
            clauses.append("LOWER(COALESCE(category, '')) = LOWER(?)")
            params.append(category)

        if in_stock_only:
            clauses.append("stock_qty > 0")

        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT {select_cols} FROM Product {where} ORDER BY product_id"
        return [dict(r) for r in db.execute(sql, params)]
    finally:
        db.close()

def _product_fields(data):
    """Checks the product form (used by create and by update). Returns name, category, price, stock_qty."""
    name = str(data.get("product_name") or data.get("name") or "").strip()
    category = str(data.get("category") or "").strip()
    if not (2 <= len(name) <= 80):
        raise ApiError(400, "Product name must be 2-80 characters")
    if len(category) > 50:
        raise ApiError(400, "Category must be at most 50 characters")

    try:
        raw_price = data.get("price")
        if isinstance(raw_price, bool) or raw_price is None or str(raw_price).strip() == "":
            raise ValueError
        price = Decimal(str(raw_price))
        if not price.is_finite() or price <= 0 or price > Decimal("1000000"):
            raise ValueError
        price = price.quantize(Decimal("0.01"))
    except Exception:
        raise ApiError(400, "Price must be a positive number")

    try:
        stock_qty = whole_number(data.get("stock_qty", 0))
        if not (0 <= stock_qty <= 100000):
            raise ValueError
    except (TypeError, ValueError):
        raise ApiError(400, "Stock quantity must be a whole number (0-100000)")
    return name, category, price, stock_qty

def create_product(user, data):
    require_manager(user)
    name, category, price, stock_qty = _product_fields(data)

    db = connect()
    try:
        if db.execute("SELECT 1 FROM Product WHERE LOWER(product_name) = LOWER(?)", (name,)).fetchone():
            raise ApiError(409, f"Product '{name}' already exists")

        has_cat = _product_has_category(db)
        if has_cat:
            cur = db.execute(
                "INSERT INTO Product (product_name, category, price, stock_qty) VALUES (?,?,?,?)",
                (name, category or None, float(price), stock_qty)
            )
            row = db.execute(
                "SELECT product_id, product_name, category, price, stock_qty FROM Product WHERE product_id=?",
                (cur.lastrowid,)
            ).fetchone()
        else:
            cur = db.execute(
                "INSERT INTO Product (product_name, price, stock_qty) VALUES (?,?,?)",
                (name, float(price), stock_qty)
            )
            row = db.execute(
                "SELECT product_id, product_name, '' AS category, price, stock_qty FROM Product WHERE product_id=?",
                (cur.lastrowid,)
            ).fetchone()
        return dict(row)
    except sqlite3.IntegrityError:
        raise ApiError(409, f"Product '{name}' already exists")
    finally:
        db.close()

def update_product(user, product_id, data):
    """Manager only: change name, category, price and stock of one product.
    Old purchases keep their own unit_price in Purchase_Item, so a new price never changes the history."""
    require_manager(user)
    name, category, price, stock_qty = _product_fields(data)
    db = connect()
    try:
        if not db.execute("SELECT 1 FROM Product WHERE product_id=?", (product_id,)).fetchone():
            raise ApiError(404, "Product not found")
        if db.execute("SELECT 1 FROM Product WHERE LOWER(product_name) = LOWER(?) AND product_id <> ?", (name, product_id)).fetchone():
            raise ApiError(409, f"Product '{name}' already exists")
        if _product_has_category(db):
            db.execute("UPDATE Product SET product_name=?, category=?, price=?, stock_qty=? WHERE product_id=?",
                       (name, category or None, float(price), stock_qty, product_id))
            row = db.execute("SELECT product_id, product_name, category, price, stock_qty FROM Product WHERE product_id=?", (product_id,)).fetchone()
        else:
            db.execute("UPDATE Product SET product_name=?, price=?, stock_qty=? WHERE product_id=?",
                       (name, float(price), stock_qty, product_id))
            row = db.execute("SELECT product_id, product_name, '' AS category, price, stock_qty FROM Product WHERE product_id=?", (product_id,)).fetchone()
        return dict(row)
    finally:
        db.close()

def delete_product(user, product_id):
    """Manager only: delete a product that was never sold.
    A product that is in a purchase cannot be deleted (the purchase history must stay complete): set its stock to 0 instead."""
    require_manager(user)
    db = connect()
    try:
        row = db.execute("SELECT product_name FROM Product WHERE product_id=?", (product_id,)).fetchone()
        if not row:
            raise ApiError(404, "Product not found")
        if db.execute("SELECT 1 FROM Purchase_Item WHERE product_id=?", (product_id,)).fetchone():
            raise ApiError(409, "This product is in old purchases and cannot be deleted. Set its stock to 0 instead")
        db.execute("DELETE FROM Product WHERE product_id=?", (product_id,))
        return {"ok": True, "product_id": product_id, "product_name": row["product_name"]}
    finally:
        db.close()

def search_customers(user, text):
    """Staff search by part of the name or phone (min 2 characters). Never returns e-mail or password hash."""
    text = (text or "").strip()[:50]
    if len(text) < 2:
        raise ApiError(400, "Type at least 2 characters")
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    db = connect()
    rows = [dict(r) for r in db.execute(
        "SELECT customer_id, full_name, phone, loyalty_points FROM Customer "
        "WHERE full_name LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\' ORDER BY full_name LIMIT 20", (like, like))]
    db.close(); return rows

def global_search(user, text):
    """One search box for staff: finds customers, products and purchases at the same time (min 2 characters).
    Customers: part of the name or phone (spaces in the phone do not matter). Products: part of the name or category.
    Purchases: receipt number (TX1003), purchase ID (#3), date (2026-10-12), customer name/phone or a product in the receipt."""
    text = (text or "").strip()[:50]
    if len(text) < 2:
        raise ApiError(400, "Type at least 2 characters")
    esc_like = lambda v: "%" + v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    like = esc_like(text)
    digits = re.sub(r"\D", "", text)
    phone_like = esc_like(digits) if len(digits) >= 3 else None      # "7000000101" finds "+7 700 000 01 01"
    pid = int(text.lstrip("#")) if re.fullmatch(r"#?\d{1,9}", text) else None
    nospace_phone = "REPLACE(REPLACE(phone, ' ', ''), '+', '')"
    db = connect()
    try:
        customers = [dict(r) for r in db.execute(
            f"""SELECT customer_id, full_name, phone, loyalty_points FROM Customer
               WHERE full_name LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\'
                  OR (? IS NOT NULL AND {nospace_phone} LIKE ? ESCAPE '\\')
               ORDER BY full_name LIMIT 10""", (like, like, phone_like, phone_like))]
        products = [dict(r) for r in db.execute(
            """SELECT product_id, product_name, category, price, stock_qty FROM Product
               WHERE product_name LIKE ? ESCAPE '\\' OR COALESCE(category, '') LIKE ? ESCAPE '\\'
               ORDER BY product_name LIMIT 10""", (like, like))]
        purchases = [dict(r) for r in db.execute(
            f"""SELECT p.purchase_id, p.purchase_date, p.payment_ref, p.payment_status,
                      p.total_amount, COALESCE(p.discount_amount, 0) AS discount_amount,
                      c.customer_id, c.full_name AS customer_name, c.phone AS customer_phone, e.full_name AS cashier,
                      (SELECT GROUP_CONCAT(pr.product_name || ' x' || i.quantity, ', ')
                         FROM Purchase_Item i JOIN Product pr ON pr.product_id = i.product_id
                        WHERE i.purchase_id = p.purchase_id) AS items
               FROM Purchase p JOIN Customer c ON c.customer_id = p.customer_id
                               JOIN Employee e ON e.employee_id = p.employee_id
               WHERE p.purchase_id = ? OR p.payment_ref LIKE ? ESCAPE '\\' OR p.purchase_date LIKE ? ESCAPE '\\'
                  OR c.full_name LIKE ? ESCAPE '\\' OR c.phone LIKE ? ESCAPE '\\'
                  OR (? IS NOT NULL AND REPLACE(REPLACE(c.phone, ' ', ''), '+', '') LIKE ? ESCAPE '\\')
                  OR EXISTS (SELECT 1 FROM Purchase_Item i JOIN Product pr ON pr.product_id = i.product_id
                              WHERE i.purchase_id = p.purchase_id AND pr.product_name LIKE ? ESCAPE '\\')
               ORDER BY p.purchase_date DESC, p.purchase_id DESC LIMIT 10""",
            (pid, like, like, like, like, phone_like, phone_like, like))]
    finally:
        db.close()
    return {"query": text, "customers": customers, "products": products, "purchases": purchases}

def calculate_discount(total, loyalty_points):
    """
    Apply a 10% discount when:
    1. Order total is at least $5,000.
    2. Customer's bonus value is MORE than 30%
       of the order total.

    Bonus points are not spent by this discount.
    """

    total = Decimal(str(total))
    bonus_value = Decimal(loyalty_points) * POINT_VALUE

    if (
        total >= MIN_DISCOUNT_ORDER
        and bonus_value > total * DISCOUNT_BONUS_SHARE
    ):
        discount = total * LOYALTY_DISCOUNT_RATE

        return discount.quantize(
            Decimal("0.01"),
            rounding=ROUND_DOWN
        )

    return Decimal("0.00")


def whole(amount):
    """
    Cut an amount down to a whole number.
    """
    return int(
        Decimal(amount).to_integral_value(
            rounding=ROUND_DOWN
        )
    )

def points_rules():
    return {
        "points_rate": str(POINTS_RATE),
        "point_value": str(POINT_VALUE),
        "max_redeem_share": str(MAX_REDEEM_SHARE),
        "max_earn_per_purchase": MAX_EARN_PER_PURCHASE,
        "min_discount_order": str(MIN_DISCOUNT_ORDER),
        "discount_bonus_share": str(DISCOUNT_BONUS_SHARE),
        "discount_rate": str(LOYALTY_DISCOUNT_RATE),
    }


def whole_number(value):
    """BUG-1 fix: a whole number sent as JSON int or digit text ("2"). Refuses true/false, 1.9, "2.5", lists, null.
    int(1.9) would silently cut it to 1, so the customer would pay for a different quantity than the cashier typed."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError
    return int(value)

def record_purchase(user, data):
    """Record a purchase atomically, including eligible loyalty discount."""
    try:
        customer_id = int(data.get("customer_id"))
        raw = data.get("items")
        pay = data.get("payment")
        if not isinstance(raw, list) or not raw:
            raise ValueError

        items = {}
        for item in raw:
            product_id = whole_number(item["product_id"])     # BUG-1 fix: 1.9 or true is refused, not cut to 1
            quantity = whole_number(item["quantity"])
            if not (1 <= quantity <= 100):
                raise ValueError
            items[product_id] = items.get(product_id, 0) + quantity
        if any(q > 100 for q in items.values()):              # BUG-3 fix: the 1-100 rule is checked AFTER lines are joined
            raise ValueError
    except (TypeError, ValueError, KeyError):
        raise ApiError(
            400,
            "Send customer_id and a list of items with product_id and quantity (1-100)"
        )

    if pay not in ("approved", "declined"):
        raise ApiError(400, "payment must be 'approved' or 'declined'")

    raw_points = data.get("points_to_use", 0)
    if raw_points is None:
        raw_points = 0
    try:
        if isinstance(raw_points, bool) or not isinstance(raw_points, (int, str)):
            raise ValueError
        points_use = int(raw_points)
        if points_use < 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ApiError(400, "points_to_use must be a whole number, 0 or more")

    db = connect()
    try:
        db.execute("BEGIN")

        customer = db.execute(
            "SELECT loyalty_points FROM Customer WHERE customer_id=?",
            (customer_id,)
        ).fetchone()

        if not customer:
            raise ApiError(404, "Customer not found")

        lines = []
        total = Decimal("0.00")

        # Prices are read from the database, never trusted from the browser.
        for product_id, quantity in items.items():
            product = db.execute(
                "SELECT product_name, price FROM Product WHERE product_id=?",
                (product_id,)
            ).fetchone()

            if not product:
                raise ApiError(404, f"Product {product_id} not found")

            price = Decimal(str(product["price"]))
            total += price * quantity
            lines.append((product_id, quantity, price, product["product_name"]))

        # Apply the promotional discount before bonus-point redemption.
        discount = calculate_discount(total, customer["loyalty_points"])
        discounted_total = total - discount

        # Existing rule: bonus points can cover at most 30% of the discounted bill.
        max_by_share = whole(
            discounted_total * MAX_REDEEM_SHARE / POINT_VALUE
        )

        if points_use > max_by_share:
            raise ApiError(
                400,
                f"Points can pay at most {int(MAX_REDEEM_SHARE * 100)}% "
                f"of the discounted bill (max {max_by_share} points)"
            )

        to_pay = discounted_total - POINT_VALUE * points_use

        payment_ref = "TX" + secrets.token_hex(4).upper()
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        # Save the original merchandise total and the discount separately.
        purchase_cursor = db.execute(
            """
            INSERT INTO Purchase (
                customer_id, employee_id, purchase_date, total_amount,
                payment_status, payment_ref, discount_amount
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                customer_id,
                user["employee_id"],
                now,
                float(total),
                "approved",
                payment_ref,
                float(discount),
            )
        )
        purchase_id = purchase_cursor.lastrowid

        # Save purchase item lines.
        for product_id, quantity, price, _name in lines:
            db.execute(
                "INSERT INTO Purchase_Item VALUES (?,?,?,?)",
                (purchase_id, product_id, quantity, float(price))
            )

        # Reduce stock; fail and roll back if stock is insufficient.
        for product_id, quantity, _price, product_name in lines:
            updated = db.execute(
                """
                UPDATE Product
                SET stock_qty = stock_qty - ?
                WHERE product_id=? AND stock_qty >= ?
                """,
                (quantity, product_id, quantity)
            )
            if updated.rowcount == 0:
                raise ApiError(409, f"Not enough stock for {product_name}")

        # Spend bonus points, if requested.
        if points_use:
            updated = db.execute(
                """
                UPDATE Customer
                SET loyalty_points = loyalty_points - ?
                WHERE customer_id=? AND loyalty_points >= ?
                """,
                (points_use, customer_id, points_use)
            )
            if updated.rowcount == 0:
                raise ApiError(409, "Not enough bonus points")

            db.execute(
                """
                INSERT INTO Points_Log
                    (customer_id, purchase_id, points_change, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (customer_id, purchase_id, -points_use, "spent", now)
            )

        # Simulated card terminal. A declined payment rolls back all changes.
        if pay == "declined":
            raise ApiError(402, "Payment declined - nothing was saved")

        # Cashback is earned only on the amount actually paid in money.
        earned = min(
            MAX_EARN_PER_PURCHASE,
            whole(to_pay * POINTS_RATE / POINT_VALUE)
        )

        db.execute(
            """
            UPDATE Customer
            SET loyalty_points = loyalty_points + ?, last_updated=?
            WHERE customer_id=?
            """,
            (earned, now[:10], customer_id)
        )

        if earned:
            db.execute(
                """
                INSERT INTO Points_Log
                    (customer_id, purchase_id, points_change, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (customer_id, purchase_id, earned, "earned", now)
            )

        db.execute("COMMIT")

        points_row = db.execute(
            "SELECT loyalty_points FROM Customer WHERE customer_id=?",
            (customer_id,)
        ).fetchone()

        return {
            "purchase_id": purchase_id,
            "payment_ref": payment_ref,
            "total": float(total),
            "discount_amount": float(discount),
            "discount_percent": float(LOYALTY_DISCOUNT_RATE * 100 if discount else 0),
            "total_after_discount": float(discounted_total),
            "points_used": points_use,
            "amount_to_pay": float(to_pay),
            "points_earned": earned,
            "loyalty_points": points_row["loyalty_points"],
            "lines": [
                {
                    "product": name,
                    "quantity": quantity,
                    "unit_price": float(price),
                }
                for _product_id, quantity, price, name in lines
            ],
        }

    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()

def points_history(customer_id):
    """Last 10 changes of the points balance of one customer (from the ledger), newest first."""
    try:
        cid = int(customer_id)
    except (TypeError, ValueError):
        raise ApiError(400, "customer_id must be a number")
    db = connect()
    if not db.execute("SELECT 1 FROM Customer WHERE customer_id=?", (cid,)).fetchone():
        db.close(); raise ApiError(404, "Customer not found")
    rows = [dict(r) for r in db.execute("SELECT created_at, points_change, reason, purchase_id FROM Points_Log WHERE customer_id=? ORDER BY log_id DESC LIMIT 10", (cid,))]
    db.close(); return rows

def require_manager(user):
    if user["role"] != "Manager":
        raise ApiError(403, "Only a Manager can open reports")

def report_top(user, month):
    require_manager(user)
    if not MONTH_RE.match(month or ""):
        raise ApiError(400, "month must look like 2026-10")
    y, m = int(month[:4]), int(month[5:])
    start, end = f"{y:04d}-{m:02d}-01", (f"{y+1:04d}-01-01" if m == 12 else f"{y:04d}-{m+1:02d}-01")
    db = connect()
    rows = [dict(r) for r in db.execute(
        """SELECT c.customer_id, c.full_name, c.phone, COUNT(p.purchase_id) AS visits, SUM(p.total_amount - COALESCE(p.discount_amount, 0)) AS total_spent
           FROM Customer c JOIN Purchase p ON p.customer_id = c.customer_id
           WHERE p.payment_status='approved' AND p.purchase_date >= ? AND p.purchase_date < ?
           GROUP BY c.customer_id, c.full_name, c.phone ORDER BY total_spent DESC LIMIT 3""", (start, end))]
    db.close(); return rows

def report_check(user):
    require_manager(user)
    db = connect()
    rows = [dict(r) for r in db.execute(
        """SELECT p.purchase_id, p.total_amount, SUM(i.quantity*i.unit_price) AS items_sum
           FROM Purchase p JOIN Purchase_Item i ON i.purchase_id=p.purchase_id
           GROUP BY p.purchase_id, p.total_amount HAVING ROUND(p.total_amount,2) <> ROUND(SUM(i.quantity*i.unit_price),2)""")]
    db.close(); return {"mismatches": rows}

def report_checks(user):
    require_manager(user)
    db = connect()
    totals_mismatches = [dict(r) for r in db.execute(
        """SELECT p.purchase_id, p.total_amount, SUM(i.quantity*i.unit_price) AS items_sum
           FROM Purchase p JOIN Purchase_Item i ON i.purchase_id=p.purchase_id
           GROUP BY p.purchase_id, p.total_amount HAVING ROUND(p.total_amount,2) <> ROUND(SUM(i.quantity*i.unit_price),2)""")]
    points_mismatches = [dict(r) for r in db.execute(
        """SELECT c.customer_id, c.loyalty_points AS balance, COALESCE(SUM(l.points_change), 0) AS ledger_sum
           FROM Customer c LEFT JOIN Points_Log l ON l.customer_id = c.customer_id
           GROUP BY c.customer_id, c.loyalty_points
           HAVING c.loyalty_points <> COALESCE(SUM(l.points_change), 0)""")]
    db.close()
    return {"totals_mismatches": totals_mismatches, "points_mismatches": points_mismatches}

def add_customer_note(user, data):
    try:
        cid = int(data.get("customer_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "customer_id must be a number")
    note = str(data.get("note") or data.get("note_text") or "").strip()
    if not (1 <= len(note) <= 255):
        raise ApiError(400, "Note must be 1-255 characters")
    db = connect()
    try:
        if not db.execute("SELECT 1 FROM Customer WHERE customer_id=?", (cid,)).fetchone():
            raise ApiError(404, "Customer not found")
        cur = db.execute("INSERT INTO Customer_Note (customer_id, employee_id, note_text) VALUES (?,?,?)",
                         (cid, user["employee_id"], note))
        return {"note_id": cur.lastrowid, "customer_id": cid, "note_text": note}
    finally:
        db.close()

def list_customer_notes(customer_id):
    try:
        cid = int(customer_id)
    except (TypeError, ValueError):
        raise ApiError(400, "customer_id must be a number")
    db = connect()
    if not db.execute("SELECT 1 FROM Customer WHERE customer_id=?", (cid,)).fetchone():
        db.close(); raise ApiError(404, "Customer not found")
    rows = [dict(r) for r in db.execute(
        "SELECT note_id, customer_id, employee_id, note_text, created_at FROM Customer_Note WHERE customer_id=? ORDER BY note_id DESC",
        (cid,))]
    db.close(); return rows

DUPLICATES_SQL = """
SELECT c1.customer_id AS keep_id, c1.full_name, c1.phone AS old_phone, c1.loyalty_points AS keep_points,
       c2.customer_id AS duplicate_id, c2.full_name AS duplicate_name, c2.phone AS new_phone, c2.loyalty_points AS duplicate_points,
       CASE WHEN c1.full_name = c2.full_name THEN 'same name' ELSE 'same email' END AS reason
FROM Customer c1
JOIN Customer c2 ON c1.customer_id < c2.customer_id
 AND (c1.full_name = c2.full_name OR (c1.email IS NOT NULL AND c1.email = c2.email))
ORDER BY c1.customer_id, c2.customer_id"""

def find_duplicates(user):
    require_manager(user)
    db = connect()
    rows = [dict(r) for r in db.execute(DUPLICATES_SQL)]
    db.close(); return rows

def merge_customers(user, data):
    require_manager(user)
    try:
        src_id = int(data.get("source_id"))
        tgt_id = int(data.get("target_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "source_id and target_id must be numbers")
    if src_id == tgt_id:
        raise ApiError(400, "Cannot merge a customer with themselves")
    if AUTO_BACKUP and not auto_backup("before merge"):
        raise ApiError(503, "Could not make a backup before the merge - nothing was changed")
    db = connect()
    try:
        db.execute("BEGIN")
        src = db.execute("SELECT * FROM Customer WHERE customer_id=?", (src_id,)).fetchone()
        tgt = db.execute("SELECT * FROM Customer WHERE customer_id=?", (tgt_id,)).fetchone()
        if not src or not tgt:
            raise ApiError(404, "Customer not found")
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        # Move purchases, notes, and points ledger rows to target_id
        moved = {}
        for table in ("Purchase", "Customer_Note", "Points_Log"):
            moved[table] = db.execute(f"UPDATE {table} SET customer_id=? WHERE customer_id=?", (tgt_id, src_id)).rowcount
        # Combine points and keep newer phone/email
        # BUG-2 fix: keep the phone of the profile updated LATER (before: always the source phone,
        # so merging an old profile into a new one brought the old phone back)
        newer = src if (src["last_updated"] or "") >= (tgt["last_updated"] or "") else tgt
        new_phone = newer["phone"]
        new_email = tgt["email"] or src["email"]
        new_points = tgt["loyalty_points"] + src["loyalty_points"]
        new_password = src["password_hash"] or tgt["password_hash"]
        db.execute("DELETE FROM Customer WHERE customer_id=?", (src_id,))
        db.execute("UPDATE Customer SET phone=?, email=?, loyalty_points=?, last_updated=?, password_hash=? WHERE customer_id=?",
                   (new_phone, new_email, new_points, now[:10], new_password, tgt_id))
        db.execute("INSERT INTO Customer_Note (customer_id, employee_id, note_text) VALUES (?,?,?)",
                   (tgt_id, user["employee_id"], f"Merged duplicate #{src_id} into this customer. "
                                                 f"{'Phone not changed' if new_phone == tgt['phone'] else 'Phone ' + tgt['phone'] + ' -> ' + new_phone}. "
                                                 f"Points added: {src['loyalty_points']}."))
        db.execute("COMMIT")
        with SEC_LOCK:
            for sid in [sid for sid, s in list(SESSIONS.items()) if s.get("role") == "Client" and s.get("customer_id") == src_id]:
                del SESSIONS[sid]
        updated = dict(db.execute("SELECT * FROM Customer WHERE customer_id=?", (tgt_id,)).fetchone())
        updated.pop("password_hash", None)                # never send a password hash to the browser
        return {"ok": True, "customer": updated, "deleted_customer_id": src_id, "moved": moved}
    except Exception:
        if db.in_transaction: db.execute("ROLLBACK")
        raise
    finally:
        db.close()



# ---------- HTTP ----------
CLIENT_ROUTES = {("POST", "/api/logout"), ("GET", "/api/me"), ("GET", "/api/client/me"), ("GET", "/api/client/points"), ("POST", "/api/client/password"), ("GET", "/api/rules"),
                 ("POST", "/api/client/phone/send-sms"), ("POST", "/api/client/phone")}


#HTTP

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, status, payload, extra=None, ctype="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def _user(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sid" and v in SESSIONS:
                s = SESSIONS[v]
                if _now() - s["last_seen"] > SESSION_IDLE_SECONDS:      # idle too long: the session is deleted
                    SESSIONS.pop(v, None)
                    raise ApiError(401, "Session expired - please log in again")
                s["last_seen"] = _now()                                  # every request moves the 30 minutes forward
                return s
        raise ApiError(401, "Please log in")

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n) or b"{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, json.JSONDecodeError):
            raise ApiError(400, "Bad JSON")

    def _ip(self):
        """The visitor's IP for the login lock. Behind a proxy (CRM_TRUST_PROXY=1) every request comes from the proxy,
        so the visitor's IP is taken from the first entry of X-Forwarded-For."""
        if TRUST_PROXY:
            first = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if first: return first[:64]
        return self.client_address[0]

    def _handle(self, method):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if method == "GET" and u.path in ("/", "/index.html"):
                with open(os.path.join(BASE, "index.html"), "rb") as f: page = f.read()
                return self._send(200, page, ctype="text/html; charset=utf-8")
            if method == "GET" and u.path == "/style.css":
                with open(os.path.join(BASE, "style.css"), "rb") as f: css = f.read()
                return self._send(200, css, ctype="text/css; charset=utf-8")
            if method == "POST" and u.path == "/api/login":
                sid, s = login(self._body(), self._ip())
                return self._send(200, {"username": s["username"], "role": s["role"], "name": s["name"]},
                                  {"Set-Cookie": session_cookie(sid)})
            if method == "POST" and u.path == "/api/register":
                return self._send(201, register(self._body(), self._ip()))
            if method == "POST" and u.path == "/api/client/send-sms":
                return self._send(200, send_client_sms(self._body(), self._ip()))
            if method == "POST" and u.path == "/api/client/forgot/send-sms":
                return self._send(200, client_forgot_sms(self._body()))
            if method == "POST" and u.path in ("/api/client/register", "/api/client/login", "/api/client/forgot/reset"):
                sid, s = (client_register(self._body()) if u.path.endswith("register") else
                          client_reset_password(self._body()) if u.path.endswith("reset") else client_login(self._body(), self._ip()))
                return self._send(201 if u.path.endswith("register") else 200, {"username": s["username"], "role": s["role"], "name": s["name"]},
                                  {"Set-Cookie": session_cookie(sid)})
            user = self._user()
            if user["role"] == "Client":                  # a client sees only his own account: every staff route is closed
                if (method, u.path) not in CLIENT_ROUTES: raise ApiError(403, "Clients can only open their own account")
                if (method, u.path) == ("GET", "/api/client/me"): return self._send(200, client_me(user))
                if (method, u.path) == ("GET", "/api/client/points"): return self._send(200, client_points(user))
                if (method, u.path) == ("POST", "/api/client/password"): return self._send(200, client_change_password(user, self._body()))
                if (method, u.path) == ("POST", "/api/client/phone/send-sms"): return self._send(200, client_change_phone_sms(user, self._body()))
                if (method, u.path) == ("POST", "/api/client/phone"): return self._send(200, client_change_phone(user, self._body()))
            if method == "POST" and u.path == "/api/logout":
                for k in [k for k, v in SESSIONS.items() if v is user]: del SESSIONS[k]
                return self._send(200, {"ok": True}, {"Set-Cookie": session_cookie("", end=True)})
            if method == "GET" and u.path == "/api/me": return self._send(200, {k: v for k, v in user.items() if k != "last_seen"})
            if method == "POST" and u.path == "/api/password": return self._send(200, change_password(user, self._body()))
            if method == "POST" and u.path == "/api/users": return self._send(201, create_user(user, self._body()))
            if method == "GET" and u.path == "/api/users": return self._send(200, list_users(user))
            m = re.fullmatch(r"/api/(users|products)/(\d{1,9})", u.path)     # one row: PUT = update, DELETE = delete
            if m and method in ("PUT", "DELETE"):
                row_id = int(m.group(2))
                if m.group(1) == "users":
                    return self._send(200, update_user(user, row_id, self._body()) if method == "PUT" else delete_user(user, row_id))
                return self._send(200, update_product(user, row_id, self._body()) if method == "PUT" else delete_product(user, row_id))
            if method == "GET" and u.path == "/api/customer": return self._send(200, find_customer(user, q.get("phone")))
            if method == "POST" and u.path in ("/api/customer", "/api/customer/register"): return self._send(201, create_customer(user, self._body()))
            if method == "GET" and u.path == "/api/products":
                return self._send(200, list_products(q.get("q"), q.get("category"), q.get("in_stock") == "1"))
            if method == "POST" and u.path == "/api/products":
                return self._send(201, create_product(user, self._body()))
            if method == "GET" and u.path == "/api/customers/search": return self._send(200, search_customers(user, q.get("q")))
            if method == "GET" and u.path == "/api/search": return self._send(200, global_search(user, q.get("q")))
            if method == "GET" and u.path == "/api/rules": return self._send(200, points_rules())
            if method == "GET" and u.path == "/api/points-log": return self._send(200, points_history(q.get("customer_id")))
            if method == "POST" and u.path == "/api/purchase": return self._send(201, record_purchase(user, self._body()))
            if method == "GET" and u.path == "/api/report/top": return self._send(200, report_top(user, q.get("month")))
            if method == "GET" and u.path == "/api/report/check": return self._send(200, report_check(user))
            if method == "GET" and u.path == "/api/report/checks": return self._send(200, report_checks(user))
            if method == "GET" and u.path == "/api/customer/notes": return self._send(200, list_customer_notes(q.get("customer_id")))
            if method == "POST" and u.path == "/api/customer/notes": return self._send(201, add_customer_note(user, self._body()))
            if method == "POST" and u.path == "/api/admin/merge-customers": return self._send(200, merge_customers(user, self._body()))
            if method == "GET" and u.path == "/api/admin/duplicates": return self._send(200, find_duplicates(user))
            raise ApiError(404, "Not found")
        except ApiError as e:
            self._send(e.status, {"error": e.message})
        except Exception as e:                           # never show internal details to the user
            print("Server error:", repr(e)); self._send(500, {"error": "Server error"})

    def do_GET(self): self._handle("GET")
    def do_POST(self): self._handle("POST")
    def do_PUT(self): self._handle("PUT")
    def do_DELETE(self): self._handle("DELETE")

def session_cookie(sid, end=False):
    cookie = f"sid={sid}; HttpOnly; SameSite=Strict; Path=/" + ("; Max-Age=0" if end else "")
    return cookie + ("; Secure" if SECURE_COOKIE else "")

class ThreadedServer(ThreadingHTTPServer):
    request_queue_size = 128

def make_server(port=8000, host=None):
    init_db()
    return ThreadedServer((host or HOST, port), Handler)

if __name__ == "__main__":
    srv = make_server(PORT)
    start_auto_backup()
    print(f"CRM prototype running on http://{'localhost' if HOST == '127.0.0.1' else HOST}:{PORT}  (Ctrl+C to stop)", flush=True)
    print(f"Shop code for registering new employees: {SHOP_CODE}  (change it: CRM_SHOP_CODE=yourcode python app.py)")
    print("Demo logins: aruzhan / cashier123 (Employee)   daniyar / manager123 (Manager)")
    print("Clients: sign up on the page (Client log in / sign up)")
    try: srv.serve_forever()
    except KeyboardInterrupt: print("\nStopped")