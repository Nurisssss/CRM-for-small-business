# Aim and objectives

## Problem and users
Small shops (cafes, tea and coffee stores, kiosks) in Kazakhstan often keep customers and bonus points in paper notebooks or Excel.
Cashiers make mistakes with points, duplicate customers appear, and owners cannot see who their best customers are.

## Aim
Build a simple web CRM with a loyalty-points cash desk that lets a small shop record purchases, manage customers and bonus points correctly, and see basic reports.

## Objectives
1. **Accounts and roles:** staff (Employee, Manager) and clients can log in; a wrong password 5 times locks the IP for 15 minutes. *Check:* `tests/test_security.py`, `tests/test_client.py`.
2. **Customers:** a cashier finds a customer by phone or by part of the name, and can register a new one without duplicates. *Check:* `tests/test_app.py`, `tests/test_search.py`.
3. **Purchase transaction:** a purchase saves stock, bonus points and the points log in ONE transaction, or nothing is saved. *Check:* `tests/test_app.py`, `tests/test_points_rule.py`.
4. **Points rule:** earn 3 % of the money paid, spend at most 30 % of a bill, at most 5,000 points earned per purchase. *Check:* `tests/test_points_rule.py`.
5. **Manager tools and safety:** reports, user management, merge of duplicate customers and database backup/restore. *Check:* `tests/test_merge.py`, `tests/test_backup.py`.
6. **Languages:** the interface works in English, Russian and Kazakh (switcher in the header, to be implemented soon).

Full acceptance criteria linked to tests: [acceptance_criteria.md](acceptance_criteria.md). Points rule: [points_rule.md](points_rule.md).
