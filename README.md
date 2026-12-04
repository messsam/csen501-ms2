# Node, a local delivery marketplace: CSEN501 Databases I, Team 28

Milestone 3 of the GUC Databases I project (Winter 2026): a web application for a local delivery marketplace where admins, partners (businesses), riders and customers work on one SQL Server database. The website is in `team28-web/`, a FastAPI backend with server-rendered Jinja2 pages styled with Tailwind. All the business logic stays in the database: every action on the website calls a Milestone 2 procedure, function or view.

| Path | What it is |
|---|---|
| `team28-web/` | The website (FastAPI). |
| `MS3_Database_Solution.sql` | The course's Milestone 2 database, given for Milestone 3. Creates `LocalDeliveryMarketplace_Team_28`. |
| `tests/seed_data.sql` | Seed data to load after the database script. |
| `Team_28.sql` | Our own helper views and functions for the pages. Run it after the seed. |
| `docs/milestone3-spec.md` | Every Milestone 3 requirement with build notes, plus the database contract (signatures, return codes, columns). |
| `AGENTS.md` | Rules and conventions for the team and for AI assistants. |

## 1. Setup to run it locally

You need SQL Server (LocalDB or Express is enough), the ODBC Driver 17 or 18 for SQL Server, and **Python 3.11 or newer** (tested on Python 3.14; the pinned packages have Windows wheels for 3.11 to 3.15).

- Pull the latest changes and open the `team28-web/` folder.
- Make sure you already ran `MS3_Database_Solution.sql`, then `tests/seed_data.sql`, then `Team_28.sql` on `LocalDeliveryMarketplace_Team_28`. Double-check the `USE` line at the top of `seed_data.sql`: it must say `USE LocalDeliveryMarketplace_Team_28;` (our copy already does; a fresh download from CMS says `Team_XX`). With `sqlcmd` (Git Bash, repo root), all three steps look like this:
  ```bash
  SERVER='(localdb)\MSSQLLocalDB'    # or '(localdb)\ProjectModels', 'localhost\SQLEXPRESS'
  sqlcmd -S "$SERVER" -b -i MS3_Database_Solution.sql
  sqlcmd -S "$SERVER" -b -i tests/seed_data.sql
  sqlcmd -S "$SERVER" -b -i Team_28.sql
  ```
  To start over, drop `LocalDeliveryMarketplace_Team_28` and run the three steps again. The database script fails if the database already exists. This drops it (and everything the website changed):
  ```bash
  sqlcmd -S "$SERVER" -b -Q "IF DB_ID('LocalDeliveryMarketplace_Team_28') IS NOT NULL BEGIN ALTER DATABASE LocalDeliveryMarketplace_Team_28 SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE LocalDeliveryMarketplace_Team_28; END"
  ```
- Copy `.env.example` into a new file named `.env` (it's gitignored, so nobody overwrites each other's settings) and put your own SQL Server name in `DB_SERVER` (e.g. `(localdb)\ProjectModels` or `localhost\SQLEXPRESS`).
- Run these inside `team28-web/`:
  1. `py -m venv .venv` (or `python -m venv .venv`)
  2. `.\.venv\Scripts\Activate.ps1` (Mac: `source .venv/bin/activate`). If Windows PowerShell blocks scripts, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
  3. `pip install -r requirements.txt` (if pip times out, add `--default-timeout=120`). Every version in it is pinned to the set we tested, so don't upgrade them: a newer `opentelemetry-api` breaks FastAPI 0.165 on every page.
  4. `uvicorn main:app --reload` (run it from `team28-web/`)
- Open http://127.0.0.1:8000 and test logging in as **Admin** with `mona.hassan` / `Pass@001`. Every seed user's password is `Pass@0NN`, where NN is the user's ID. A few accounts to start with:

  | Role | Username | Password |
  |---|---|---|
  | Super Admin | `mona.hassan` | `Pass@001` |
  | Partner (Koshary El Tahrir) | `tarek.fouad` | `Pass@004` |
  | Rider | `ali.ibrahim` | `Pass@012` |
  | Customer (wallet, vouchers, a cart) | `ahmed.salem` | `Pass@017` |

  AGENTS.md lists more accounts, one for each state worth testing (pending, suspended or rejected business, blacklisted customer, low wallet, ...).
- **Driver heads-up:** if you get a `pyodbc` driver error, change `ODBC Driver 17 for SQL Server` to `ODBC Driver 18 for SQL Server` in `.env` and refresh.

### Where each requirement is

Everything is reached from the menus: the sidebar on a computer, or the bottom bar and its **More** sheet on a phone. The landing page `/` leads to **Sign in** (one page for every role, admins too) and **Sign up**.

| User | Pages |
|---|---|
| Everyone | Landing page `/`; **Sign in** `/login`; **Sign up** `/signup`: choose customer, partner or rider, then fill in that form (3.4.a, 3.4.e, 3.5.a). |
| Admin | **Dashboard** (3.2.a, 3.3.a platform health); **Approvals** and **Businesses**: approve or reject, all businesses with filters, suspend and reinstate (3.2.b, 3.2.c); **Customers** and **Vouchers**: blacklist and vouchers (3.2.e, 3.2.f); **Zones**, **Compare zones**, **Revenue**, **Riders**, **Market** (3.3.b to 3.3.f); **Admins**, Super Admin only (3.2.d); **Password**. |
| Partner | **My business** (3.4.b), **Products** (3.4.c), **Performance** (3.4.d). |
| Rider | **Home** with availability, also a switch in the sidebar (3.4.e); **My deliveries** (3.4.f); **Earnings** (3.4.g). |
| Customer | **Home**: businesses that deliver to you, dishes picked for you, deals (3.5.a, 3.6.b); **Search**: search, categories and business pages (3.6.a); **Favorites** (3.6.b); **Cart** and checkout (3.5.d, 3.5.e); **My orders**: tracking with estimated arrival, cancel, reorder, feedback and rider rating (3.6.c to 3.6.e); **Insights**: my spending; **Account**, **Addresses** and **Payment cards** (3.5.a to 3.5.c). |

## 2. File split (zero merge conflicts)

Only edit your assigned file in `routes/` and put your HTML pages in your own subfolder inside `templates/`:

| Spec section | Route file | Templates | Owner |
|---|---|---|---|
| 3.2 Admin Accounts & Governance | `routes/admin_gov.py` | `templates/admin_gov/` | Mohamed |
| 3.3 Admin Zones & Insights | `routes/admin_insights.py` | `templates/admin_insights/` | |
| 3.4 Partner & Rider | `routes/partner_rider.py` | `templates/partner_rider/` | |
| 3.5 Customer Account, Cart & Checkout | `routes/customer_cart.py` | `templates/customer_cart/` | Mohand |
| 3.6 Customer Browsing, Orders & Feedback | `routes/customer_orders.py` | `templates/customer_orders/` | |

Please don't edit `main.py`, `db.py`, `errors.py`, `auth_utils.py`, `routes/auth.py`, or `templates/base.html` unless we coordinate first. `Team_28.sql` is shared as well: add your helpers in your section's block only.

When your pages need another section's pages (for example an "Add to cart" button on a business page), use the routes listed under "Cross-section links" in AGENTS.md. Don't copy the other section's logic.

## 3. Important heads-ups for Claude / your AI

Claude Code and Codex read `AGENTS.md` by themselves (`CLAUDE.md` points to it). It has the project rules and points to `docs/milestone3-spec.md`, which holds every requirement and the full database contract. If you use a chat assistant instead, upload `db.py`, `errors.py`, `auth_utils.py`, and `templates/base.html` alongside the MS3 PDF (or `docs/milestone3-spec.md`) and include these rules:

- **FastAPI TemplateResponse order:** our FastAPI version requires `request` **first**:
  `request.app.state.templates.TemplateResponse(request, "your_folder/page.html", {"request": request, ...})`
  (Claude defaults to putting the filename first, which crashes with `TypeError: unhashable type: 'dict'`.)
- **Shared layout and modal:** every page must start with `{% extends "base.html" %}` so the navbar, styling, alerts, and confirmation popup (`onsubmit="return confirmAction(event, 'Title', 'Message')"`) match everywhere.
- **DB and error helpers:** always use `query_all`, `query_one`, `query_scalar`, and `call_proc` from `db.py` (`call_proc` already adds `SET NOCOUNT ON`, so `pyodbc` won't crash on stored procedures) and `get_error_message(rc)` from `errors.py` for return codes `-1` to `-9`.
