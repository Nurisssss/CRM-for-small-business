# Competitor analysis and SWOT

## Competitors
We compared 3 real products that a small shop in Kazakhstan could use instead of our system.

### Comparison by criteria
| Criterion | Bitrix24 CRM | Kommo (amoCRM) | iiko / Poster (POS with loyalty) | **Our CRM** |
|---|---|---|---|---|
| Made for retail loyalty (not B2B sales) | No, general business CRM | No, sales pipeline / messengers | Yes | **Yes** |
| Bonus points built into the sale | Only with add-ons / setup | No | Yes | **Yes (3 % earn, max 30 % spend)** |
| Monthly fee | Paid plans for full functions | Paid per user | Paid subscription | **Free** |
| Extra hardware needed | No | No | Usually a POS terminal / tablet | **No (any computer with Python)** |
| Setup effort for a small shop | High (many settings) | Medium | Medium–high | **Low (one command)** |
| Open code we can change | No | No | No | **Yes** |
| Data stays on the shop's own computer | No (cloud) | No (cloud) | Mostly cloud | **Yes (SQLite + automatic backups)** |
| Interface in Kazakh / Russian / English | RU/EN, KK partly | RU/EN | RU, others partly | **EN / RU / KK** |

*Competitor facts are from their public websites at the time of writing; prices and plans change, so check before the presentation.*

### Short description
| Competitor | What they do well | Weak points | How we are different |
|---|---|---|---|
| Bitrix24 CRM | Very many features: sales funnel, tasks, telephony, large ecosystem | Complex for a small shop, many settings, paid plans for full functions | One simple screen for the cash desk; loyalty points built into the sale |
| Kommo (amoCRM) | Strong sales pipeline, messengers integration, good mobile app | Subscription per user; made for B2B sales, not for a retail loyalty card | Points ledger and 3 % / 30 % rule built for retail; free and self-hosted |
| iiko / Poster POS loyalty module | Full point-of-sale with discounts and bonuses | Needs hardware and a monthly fee; hard to change | Runs on any computer with Python, nothing to install; open code |

## SWOT
| Strengths | Weaknesses |
|---|---|
| Simple cashier screen; purchase saved in ONE transaction (no half-saved data) | Prototype: SQLite, one server, no HTTPS by default |
| Points log always matches the balance (checked by `seed/check.sql` and tests) | Sessions are kept in memory (a restart logs everyone out) |
| 198 automated tests; security rules (IP lock, session timeout, password hashing, roles) | SMS tested only with the console provider; card terminal is simulated |
| Full EN / RU / KK interface, server messages included; admin panel with CRUD; one search box for customers, products and purchases | No mobile app |
| No third-party packages needed; automatic backups | |

| Opportunities | Threats |
|---|---|
| Many small shops in Kazakhstan still use paper or Excel | Big CRM/POS vendors with free tiers |
| Real SMS provider and Kaspi QR payments | Data-protection rules for customer phone numbers |
| More reports (visits per month, sleeping customers) | Shops may not trust a student project |

## Decision
**GO: continue the project as a free, self-hosted loyalty cash desk for small shops in Kazakhstan.**
- **S–O:** our simple screen and built-in points rule fit shops that now use paper or Excel, which the big CRMs do not target.
- **W–O:** before real use we add HTTPS (reverse proxy), a real SMS provider and Kaspi QR payments.
- **S–T:** against big vendors we compete on price (free), simplicity and 3 languages; against the trust problem we offer open code and automatic backups, so the shop keeps its own data.
- **W–T:** customer phone numbers stay on the shop's own computer, and access is limited by roles and the IP lock.
