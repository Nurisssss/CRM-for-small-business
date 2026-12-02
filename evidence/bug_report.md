# Bug report: bugs found while writing tests 57-66

**Project:** CRM for Small Business · **Team:** #8 · **Date:** 2026-12-02
**Prepared by:** Akbota (`abduova`), automated tests
**Code version tested:** `main` after commit `329204f` (Inkar's merge request #3)
**Status:** all 4 bugs are fixed; all 74 tests in `tests/test_app.py` pass

While writing 10 new tests (`tests/test_app.py`, tests 57-66) we found 4 bugs in `src/app.py`.
For each bug this report gives:
- what is wrong;
- how we found it;
- which test shows it;
- how it was fixed.

BUG-4 was fixed by Inkar in her merge update. BUG-1, BUG-2 and BUG-3 were fixed by Akbota in `src/app.py`; every change is marked with a `BUG-n fix` comment.

## Summary

| ID | Bug | Severity | Status | Tests |
|---|---|---|---|---|
| BUG-1 | Quantity `1.9` is silently saved as `1`; `true` is accepted as `1` | **High (money)** | **Fixed** by Akbota | A-57, A-58 |
| BUG-2 | Merging an old profile into a newer one brings the OLD phone back | Medium (customer data) | **Fixed** by Akbota | A-60 |
| BUG-3 | The 1-100 quantity rule is not checked after joining lines (30 + 80 = 110) | Low (business rule) | **Fixed** by Akbota | A-59 |
| BUG-4 | A client who signed up online lost the account after a merge | **High (account loss)** | **Fixed** by Inkar, commit `a2bada1` | A-61, A-62 |

Test names: `A-nn` = `tests/test_app.py`, test number nn.

**How we looked for bugs:**
1. We read the new code from the last commits (discount, search, merge screen, session rules).
2. We sent "unusual but possible" inputs to it on a temporary database: fractions, `true`, the same product twice, merging in the opposite direction, merging a web client.
3. For every problem we wrote a test that fails while the bug exists.

---

## BUG-1: Fractional or boolean quantity was accepted (High: money). Fixed
- **Where:** `record_purchase()` in `src/app.py`.
  ```python
  product_id = int(item["product_id"])
  quantity = int(item["quantity"])
  ```
- **Problem:** in Python `int(1.9)` is `1` and `int(True)` is `1`. `int()` cuts the number down and does not check it. A request with `"quantity": 1.9` is saved as **1 item without any error**. A broken or changed front-end could sell a different quantity than the cashier typed. `product_id` has the same problem: `1.5` sells product 1.
- **How we found it:** the request `{"product_id": 2, "quantity": 1.9}` returned 201 and a receipt with 1 Tea box.
- **Tests:**
  - A-57: quantity `1.9`, `"2.5"`, `true`, `null` must give 400, and the database must not change. **Before the fix: 201.** Now passes.
  - A-58: product id `1.5` must give 400. **Before the fix: 201.** Now passes.
- **Fix:** a new function `whole_number()` accepts only a JSON whole number or digit text and refuses `bool`, `float` and other types (answer 400, nothing saved). The web page sends whole numbers (`parseInt`), so normal purchases are not affected:
  ```python
  def whole_number(value):
      if isinstance(value, bool) or not isinstance(value, (int, str)):
          raise ValueError
      return int(value)
  # in record_purchase:
  product_id = whole_number(item["product_id"])
  quantity = whole_number(item["quantity"])
  ```

## BUG-2: Merge brought the old phone back (Medium: customer data). Fixed
- **Where:** `merge_customers()` in `src/app.py`.
  ```python
  new_phone = src["phone"]
  ```
- **Problem:** the comment says "keep newer phone", but the code always takes the phone of the **source** profile (the one that is deleted). If a manager merges an OLD profile into the NEW one (the other direction from the demo), the customer gets the old phone back and can no longer be found by the current number.
- **How we found it:** we merged an old profile (phone `...00 01`, last updated 2025-05-01) into a new one (phone `...00 02`, last updated 2026-11-20). The result had phone `...00 01`, the old one.
- **Test:** A-60 expects the newer phone. **Before the fix: the old phone.** Now passes.
- **Fix:** take the phone of the profile with the later `last_updated` date. When the dates are equal, take the source, as before, so the demo merge 5 → 4 does not change:
  ```python
  newer = src if (src["last_updated"] or "") >= (tgt["last_updated"] or "") else tgt
  new_phone = newer["phone"]
  ```

## BUG-3: The 1-100 rule was not checked after lines were joined (Low: business rule). Fixed
- **Where:** `record_purchase()` in `src/app.py`.
  ```python
  if not (1 <= quantity <= 100): raise ValueError
  items[product_id] = items.get(product_id, 0) + quantity
  ```
- **Problem:** each line is checked (1-100), and then the lines of the same product are added together. `30 + 80` becomes one line of **110**, more than the rule allows. Only the stock check stops it, and with the wrong error (409 "Not enough stock" instead of 400).
- **Test:** A-59 sends 30 + 80 coffee and expects 400 with "1-100" in the error. **Before the fix: 409.** Now passes.
- **Fix:** check again after the loop:
  ```python
  if any(q > 100 for q in items.values()):
      raise ValueError
  ```

## BUG-4: A web client lost the account after a merge (High: account loss). Fixed
- **Problem:** `merge_customers()` deleted the source customer row and did not copy `password_hash`. A client who had signed up on the website could no longer log in after the merge (401). An open client session kept pointing to the deleted customer (404 "Customer not found").
- **How we found it:** we signed up a client and merged it into customer 3. Logging in then gave 401, and the old session gave 404.
- **Fixed by:** Inkar, commit `a2bada1`. The merge now keeps `password_hash` and closes the open client sessions of the deleted profile.
- **Tests:**
  - A-61: the client logs in after the merge with the same phone and password and sees the summed points. **Passes.**
  - A-62: the old client session gets 401. **Passes.**

---

## The 10 new tests (A-57 ... A-66)

| # | Test | What it proves | Expected | Result |
|---|---|---|---|---|
| 57 | `test_57_bug1_fractional_or_boolean_quantity_refused` | quantity `1.9`, `"2.5"`, `true`, `null` refused; nothing saved (BUG-1) | 400 | ok |
| 58 | `test_58_bug1_fractional_product_id_refused` | product id `1.5` refused (BUG-1) | 400 | ok |
| 59 | `test_59_bug3_joined_lines_over_100_refused` | 30 + 80 of one product = 110 refused (BUG-3) | 400 | ok |
| 60 | `test_60_bug2_merge_keeps_the_newer_phone` | old profile merged into new one keeps the new phone (BUG-2) | 200 | ok |
| 61 | `test_61_bug4_merge_keeps_the_client_account` | web client can log in after the merge and sees the summed points (BUG-4) | 200 | ok |
| 62 | `test_62_bug4_merge_closes_the_old_client_session` | old client session of the deleted profile is closed (BUG-4) | 401 | ok |
| 63 | `test_63_discount_purchase_saved_end_to_end` | $5,000 order with enough points: 10 % discount ($500), pay $4,500, discount saved in `Purchase`, no points spent by the discount, earn cap 5,000, both `checks` empty | 201 | ok |
| 64 | `test_64_points_limit_uses_the_discounted_bill` | the 30 % limit is counted on the bill **after** the discount: 135,001 points refused, 135,000 accepted, pay $3,150 | 400 / 201 | ok |
| 65 | `test_65_top_report_counts_money_after_discount` | a $6,000 order shows as $5,400 in the top-customer report, not $6,000 | 200 | ok |
| 66 | `test_66_client_cannot_use_new_search_routes` | a client account cannot use the new staff search (`/api/customers/search`, `/api/products?q=`) | 403 | ok |

Tests 57-62 check the 4 bugs. Tests 63-66 check the new end-term features through the real API. Before, the discount rule was tested only as a function (`DiscountBusinessLogicTests`), not through a real purchase. Every new test also works when run alone (`python tests/test_app.py CrmTests.test_NN_...`).

### Test run (2026-12-02, Python 3.13)

Before the fixes (code at commit `329204f`), `python tests/test_app.py`:
```
test_57_bug1_fractional_or_boolean_quantity_refused ... FAIL
test_58_bug1_fractional_product_id_refused ... FAIL
test_59_bug3_joined_lines_over_100_refused ... FAIL
test_60_bug2_merge_keeps_the_newer_phone ... FAIL
test_61_bug4_merge_keeps_the_client_account ... ok      (already fixed by Inkar)
test_62_bug4_merge_closes_the_old_client_session ... ok (already fixed by Inkar)
Ran 74 tests
FAILED (failures=4)
```

After the fixes:
```
test_57_bug1_fractional_or_boolean_quantity_refused ... ok
test_58_bug1_fractional_product_id_refused ... ok
test_59_bug3_joined_lines_over_100_refused ... ok
test_60_bug2_merge_keeps_the_newer_phone ... ok
test_61_bug4_merge_keeps_the_client_account ... ok
test_62_bug4_merge_closes_the_old_client_session ... ok
test_63_discount_purchase_saved_end_to_end ... ok
test_64_points_limit_uses_the_discounted_bill ... ok
test_65_top_report_counts_money_after_discount ... ok
test_66_client_cannot_use_new_search_routes ... ok
Ran 74 tests in 3.454s
OK
```

Other test files after the fixes:

| File | Result |
|---|---|
| `tests/test_backup.py` | 14 tests OK |
| `tests/test_client.py` | 24 tests OK |
| `tests/test_merge.py` | 14 tests OK |
| `tests/test_phone_and_password.py` | 7 tests OK |
| `tests/test_points_rule.py` | 7 tests OK |
| `tests/test_search.py` | 8 tests OK |
| `tests/test_security.py` | 4 tests OK |
| `tests/test_security_week13.py` | 9 tests OK |
| `tests/test_load_50.py` | 50/50 requests HTTP 200 |

## Files changed by this work
- `src/app.py`: fixes for BUG-1, BUG-2, BUG-3 (each marked with a `BUG-n fix` comment). Nothing else in the file was changed.
- `tests/test_app.py`: 10 new tests (57-66) and 4 small helpers (`add_row`, `rich_customer`, `expensive_product`, `client_signup`).
- `evidence/bug_report.md`: this report.

AI use: the review was made with Claude (see `AI_USAGE.md`). We ran every test ourselves.
