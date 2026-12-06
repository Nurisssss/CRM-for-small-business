# Aim and objectives

## Problem and users
Small shops (cafes, tea and coffee stores, kiosks) in Kazakhstan often keep customers and bonus points in paper notebooks or Excel.
Cashiers make mistakes with points, duplicate customers appear, and owners cannot see who their best customers are.
Users: the **cashier (Employee)**, the **shop owner (Manager)** and the **loyalty customer (Client)**.

## Aim
By the Week 15 defense, deliver a web CRM in which a cashier records a loyalty purchase in 3 steps (find customer → add products → pay) in under 1 minute, with every customer's points balance matching the points log (0 mismatches in `seed/check.sql`), in 3 interface languages (EN / RU / KK).

## Objectives (each one has a check)
| # | Objective (what is done) | Measure of success | Check |
|---|---|---|---|
| 1 | **Accounts and roles.** Staff (Employee, Manager) and clients log in; only a Manager can add, edit and delete users and products. | 5 wrong passwords lock the IP for 15 min; every manager-only request from an Employee returns 403 | `tests/test_security.py`, `tests/test_client.py`, `tests/test_admin_crud.py` |
| 2 | **Customers and search.** A cashier finds a customer by phone or part of the name and registers new ones without duplicates; one search box finds customers, products and purchases together; a client opens their account with an SMS code. | One search returns all 3 data types; a second customer with the same phone is refused (409) | `tests/test_app.py`, `tests/test_search.py`, `tests/test_global_search.py`, `tests/test_client.py` |
| 3 | **Purchase in one transaction with the points rule.** Stock, points and the points log are saved together, or nothing is saved. Earn 3 %, spend at most 30 % of a bill, at most 5,000 points per purchase. | 0 half-saved purchases in the failure tests; 0 mismatches in `seed/check.sql` | `tests/test_app.py`, `tests/test_points_rule.py`, `seed/check.sql` |
| 4 | **Manager tools and data safety.** Reports, merge of duplicate customers, automatic backup (on start, every 24 h, before every merge) and restore. | A merge keeps all purchases and points of both cards; a backup can be restored | `tests/test_merge.py`, `tests/test_backup.py` |
| 5 | **Three languages.** The whole interface, including server messages, works in English, Russian and Kazakh. | Switching the language translates every screen with no English text left (checked in the browser) | Manual check in the browser (switcher in the header) |

All automated tests together: 198 tests in 12 files, plus a 50-request load test (`tests/test_load_50.py`).

Full acceptance criteria linked to tests: [acceptance_criteria.md](acceptance_criteria.md). Points rule: [points_rule.md](points_rule.md).
