# CRM for Small Business

**Lecture:** `Thursday, 8:00-11:00`  |  **Group:** `#8`  |  **Team number:** `#8`  |  **Project name:** CRM for Small Business

## Team
| Student ID | GitHub username | My contribution |
|---|---|---|
| `24B032039` | `Nurisssss` | Main app and security (`src/app.py`): login, roles, passwords, purchase transaction, session rules, IP lock |
| `24B031769 ` | `ialmasss` | Staff registration, client registration with SMS verification, UI (`src/index.html`) |
| `24B031978 ` | `aknuraru` | Database schema and in demo data (`seed/`) only logic about "Customer_Note", points rule, acceptance criteria (`docs/`), Executive KPI and ROI Summary, Business logic |
| `24B031585 ` | `abduova` | Automated tests (`tests/test_app.py`) |
| `24B031695 ` | `inkarkbtu` | Merge duplicate customers, backup/restore, their tests |

## What the system does
A small shop's cashier logs in, finds a loyalty customer by phone or name, adds products (with search), optionally pays up to 30 % of the bill with bonus points,
and the purchase is saved in ONE transaction (stock and points updated, or everything rolled back; the customer earns 3 % back in points).
Managers also see reports, manage users and merge duplicate customers. Clients sign up with an SMS code and see their points and history.
The interface works in **English, Russian and Kazakh are in progress**. Only the Python standard library is used.

## How to run
Requirements: Python 3.9+ (nothing to install).
```bash
git clone https://github.com/Nurisssss/CRM-for-small-business.git
cd CRM-for-small-business
python src/app.py          # on some computers: python3 src/app.py
```
Open http://localhost:8000. The database `crm.db` is created from `seed/schema.sql` and `seed/data.sql` on the first start (delete `crm.db` to reset the demo data).

Optional settings: copy `.env.example` and set the variables in your terminal (shop code, SMS provider). By default SMS codes are **printed in the server terminal** (`console` provider), so no API key is needed.

**Demo accounts (fictional, for local demo only):**
- Employee: `aruzhan` / `cashier123`
- Manager: `daniyar` / `manager123`
- Shop code for new staff registration: `SHOP-2026`
- Demo customer phones: `+7 700 000 01 01` ... `+7 700 000 01 04`

## Tests
```bash
python tests/test_app.py
python tests/test_search.py
python tests/test_security.py
python tests/test_security_week13.py
python tests/test_points_rule.py
python tests/test_client.py
python tests/test_merge.py
python tests/test_backup.py
python tests/test_phone_and_password.py
```

## Status of the 4 demo components
| Component | Status | Where |
|---|---|---|
| 5+ functions | Works | Login/roles, customer registration, purchase transaction, points rule, reports, SMS client sign-up, merge, backup: `src/app.py` |
| Multi-language | Works (EN / RU / KK, switcher in header) | `src/index.html` (`TR` dictionary). Server error messages are still English. |
| Search | Works | Products (`/api/products?q=`), customers by name or phone (`/api/customers/search?q=`), customer by phone (`/api/customer`) |
| Admin panel | Works (manager only) | Reports, users, merge duplicate customers in the web page with "Find possible duplicates"; backup/restore by command line (`src/backup_db.py`) |

## Repository map
| Folder | Content |
|---|---|
| `src/` | Code: `app.py` (server), `index.html`, `style.css`, `backup_db.py`, `show_db.py` |
| `tests/` | 9 automated test files |
| `seed/` | `schema.sql`, `data.sql` (demo data), `check.sql`, `merge_customers.sql`|
| `docs/` | `aim_objectives.md`, `competitors_swot.md`, `acceptance_criteria.md`, `points_rule.md`, `diagrams/` (use-case, ER, architecture: `.mmd` source + `.png`) |
| `evidence/` | Saved test output |
| `AI_USAGE.md` | Which AI tools we used, what for, and what we checked |

## Backup and restore
`python src/backup_db.py backup` | `list` | `restore` (asks for YES). Backups go to `backups/` (not in Git).The app also makes a backup automatically: on start, every 24 hours and before every merge (the newest 14 are kept). 

## Known problems / next steps
- No HTTPS (needs a reverse proxy for real use); card terminal is simulated.
- Real SMS providers are not tested by the team.
- Server error messages are English only.
