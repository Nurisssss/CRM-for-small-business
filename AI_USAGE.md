# AI usage

Tool used: **Claude (Anthropic)**. We keep this file honest and update it when we use AI again. Every team member must be able to explain the code they submit.

| Area | What the AI did | What we checked or changed |
|---|---|---|
| First prototype (`src/app.py`, `src/index.html`, 15 tests) | Generated the first version from our Task 9 database design | We read the code, ran the tests, changed the demo data, and fixed the wrong file paths and style problems. |
| Points rule and 6-step transaction | Helped to write the rule and the tests (`tests/test_points_rule.py`) | We checked the numbers by hand (e.g. 541 points on $18.00 is refused, 540 is accepted) and by SQL (`seed/check.sql`). |
| Security (login lock, session timeout, shop code, password change) | Suggested the approach and test ideas | We ran `tests/test_security*.py`, changed limits (5 attempts, 15 min, 30 min) and removed the real keys from the code (they are read from environment variables). |
| SMS verification | Suggested providers and code structure | We tested with the `console` provider only. Real providers (Mobizon/Twilio/SMSC) were NOT tested by us. |
| Merge duplicates and backup/restore | Helped with SQL and test cases | We tested on temporary databases (`tests/test_merge.py`, `tests/test_backup.py`). |
| End-term improvements: folder structure, product/customer search, multi-language (EN/RU/KK), merge screen, docs | Wrote the code and documents with our request | We ran all tests and the browser screen ourselves. **Kazakh and Russian texts must be proofread by a native speaker of our team.** Competitor facts must be checked on the websites. |

## What AI did NOT do
- It did not choose our project topic or our database design.
- It did not have our passwords or API keys. No secret is stored in this repository.

## Per-person notes
Each member writes 1-2 lines here about their own AI use (tool, task, what they verified):
- Nurislam Syrgabayev: Used Claude to generate the first version of src/app.py (login, roles, purchase transaction) from our database design, and to suggest the points rule and its tests. I read the code, ran the tests, changed the demo data and fixed errors in app.py and style.css. I adjusted the IP-address login limit and the rule that ends other sessions after a password change, then checked them with tests/test_security.py and tests/test_security_week13.py. I checked the points rule by hand (541 points on $18.00 is refused, 540 is accepted) and with seed/check.sql. I did not use AI for the project topic or for secrets, and no API keys are in the repo.
- Almas: I used Claude to write initial functions and simplify repetitive parts of the code. However, since the AI did not provide a complete solution, I carefully reviewed, debugged, and modified all generated suggestions myself. The main logic and the majority of the project were implemented independently by me.
- Aknur: Used Claude to make the PDF versions of the API document and the ROI document, to explain my teammates' code so I could quickly understand what they did, and to generate the code that connects my part with theirs. I designed the business logic myself without AI. I checked that the PDFs match our API and ROI content, read and tested the connecting code, and ran all the tests myself
- Akbota: I used Claude to help me write tests for tests/test_app.py, to look for bugs in the new code and to write the bug report (evidence/bug_report.md). My tests found 4 bugs, and I fixed 3 of them in src/app.py (BUG-1, BUG-2, BUG-3). I ran all tests myself, checked that the bug tests fail on the old code and pass after the fixes, and I can explain every test and every fix.
- Inkar: - I used Claude to review the database and the merge/backup code, find problems and write tests. With its help I fixed the merge (the online account is kept), added "Find possible duplicates", the merge note, phone change and "Forgot password" for clients, indexes, and an automatic backup (on start, every 24 hours, before every merge). I ran all tests myself (tests/test_merge.py, tests/test_backup.py, tests/test_phone_and_password.py), checked merge and restore on the website, and checked the data with seed/check.sql.
