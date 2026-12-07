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
Managers also see reports, add/edit/delete staff users and products, and merge duplicate customers. Clients sign up with an SMS code and see their points and history.
The interface works in **English, Russian and Kazakh** (server messages included). Only the Python standard library is used.

## How to run
Requirements: Python 3.9+ (nothing to install).
```bash
git clone https://github.com/Nurisssss/CRM-for-small-business.git
cd CRM-for-small-business
python src/app.py          # on some computers: python3 src/app.py
```
Open http://localhost:8000. The database `crm.db` is created from `seed/schema.sql` and `seed/data.sql` on the first start (delete `crm.db` to reset the demo data).

Optional settings: copy `.env.example` and set the variables in your terminal (shop code, SMS provider). By default SMS codes are **printed in the server terminal** (`console` provider), so no API key is needed.

## Deploy online (Render, free)
The repo has a `render.yaml` Blueprint, so Render sets everything up from GitHub:
1. Sign in at render.com with GitHub. Click **New → Blueprint** and choose this repository.
2. Render asks for `CRM_SHOP_CODE` (the code new staff must type to register). Type your own code and click **Apply**.
3. Wait until the deploy is **Live**, then open the `https://crm-for-small-business-....onrender.com` address shown at the top.

Settings in `render.yaml`: the app listens on `0.0.0.0` and Render's `PORT`, the login lock uses the visitor's IP (`X-Forwarded-For`), the login cookie is HTTPS-only,
and SMS codes are **not shown on the page**: open the service's **Logs** tab and look for the line `[SMS -> +7 ...] CRM Loyalty verification code: 123456`.

Free plan limits: the app sleeps after about 15 minutes without visitors (the first visit then takes up to a minute),
and the database file is not kept: on every restart or redeploy it starts again from the demo data. Open the site a few minutes before the demo.
The demo passwords below are public in this README, so do not put real customer data on the demo site.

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
python tests/test_admin_crud.py
python tests/test_global_search.py
python tests/test_deploy.py
python tests/test_load_50.py      # 50 requests at the same time
```
203 tests in 13 files (plus the load test).

## Status of the 4 demo components
| Component | Status | Where |
|---|---|---|
| 5+ functions | Works | Login/roles, customer registration, purchase transaction, points rule, reports, SMS client sign-up, merge, backup: `src/app.py` |
| Multi-language | Works (EN / RU / KK, switcher in header) | `src/index.html` (`TR` dictionary); server messages are translated too |
| Search | Works | **One "Search everything" box** (`/api/search?q=`) finds customers (name, phone with or without spaces), products (name, category) and purchases (receipt `TX1003`, `#3`, date, customer or product) at the same time. Also: product filter (`/api/products?q=`), customer by name or phone (`/api/customers/search?q=`) |
| Admin panel | Works (manager only, Employee gets 403) | Reports; users and products with full CRUD (add, edit, delete); merge duplicate customers in the web page with "Find possible duplicates"; backup/restore by command line (`src/backup_db.py`) |

## Repository map
| Folder | Content |
|---|---|
| `src/` | Code: `app.py` (server), `index.html`, `style.css`, `backup_db.py`, `show_db.py` |
| `tests/` | 13 automated test files + load test |
| `seed/` | `schema.sql`, `data.sql` (demo data), `check.sql`, `merge_customers.sql`|
| `docs/` | `aim_objectives.md`, `competitors_swot.md`, `acceptance_criteria.md`, `points_rule.md`, `diagrams/` (use-case: `use_case.svg` source rendered to `use_case.png`, plus `.mmd`; ER and architecture: `.mmd` + `.png`) |
| `evidence/` | Saved test output |
| `render.yaml` | Render Blueprint for the online deploy |
| `AI_USAGE.md` | Which AI tools we used, what for, and what we checked |

## Backup and restore
`python src/backup_db.py backup` | `list` | `restore` (asks for YES). Backups go to `backups/` (not in Git). The app also makes a backup automatically: on start, every 24 hours and before every merge (the newest 14 are kept). 

## Known problems / next steps
- No HTTPS when run locally (the Render deploy has HTTPS); card terminal is simulated.
- Real SMS providers are not tested by the team.
- Sessions are kept in memory, so restarting the server logs everyone out.
