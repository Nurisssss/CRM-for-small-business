# Competitor analysis and SWOT

## Competitors
| Competitor | What they do well | Weak points | How we are different |
|---|---|---|---|
| Bitrix24 CRM | Very many features: sales funnel, tasks, telephony, large ecosystem | Complex for a small shop, many settings, paid plans for full functions | One simple screen for the cash desk; loyalty points built into the sale |
| AmoCRM (kommo) | Strong sales pipeline, messengers integration, good mobile app | Subscription per user; made for B2B sales, not for a retail loyalty card | Loyalty-points ledger and 30 % / 3 % rule built for retail; free and self-hosted |
| iiko / Poster POS loyalty module | Full point-of-sale with discounts and bonuses | Needs special hardware and monthly fee; hard to change | Runs on any computer with Python, no installation of packages; open code for learning |

## SWOT
| Strengths | Weaknesses |
|---|---|
| Simple UI for cashier; one-transaction purchase (no half-saved data) | Prototype: SQLite, one server, no HTTPS by default |
| Points ledger always matches balance (checked by SQL and tests) | Only a simulated card terminal |
| 100+ automated tests; security rules (lock, session timeout, password hashing) | Server error messages are English only |
| No third-party packages needed | No mobile app |

| Opportunities | Threats |
|---|---|
| Many small shops in Kazakhstan still use paper or Excel | Big CRM/POS vendors with free tiers |
| Real SMS and card-terminal integration | Data-protection rules for customer phone numbers |
| Add Kaspi / QR payments and more reports | Shops may not trust a student project |
