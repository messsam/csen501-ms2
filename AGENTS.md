# CSEN501 Databases I: Milestone 3 (Team 28)

Web application for the local delivery marketplace (admins, partners, riders, customers, zones), built on the course's Milestone 2 database.
**Deadline: Saturday 05/12/2026, 11:59 PM (postponed from Thursday 03/12/2026). No late submissions.**

Stack (decided 2026-11-30): **FastAPI** with server-rendered **Jinja2** pages, **Tailwind** for styling, plain JavaScript where a page needs it, and **SQL Server** through `pyodbc`. Pages are plain HTML forms. There is no SPA framework and no frontend build step.

## Sources of truth

- [docs/milestone3-spec.md](docs/milestone3-spec.md) has every MS3 requirement with build notes (Part A), plus the contract of the given database (Part B): signatures, parameter order, return codes in the order they're checked, side effects and result columns. **Read the section for the page you're building before writing it.** Don't guess names, parameter order or codes.
- [MS3_Database_Solution.sql](MS3_Database_Solution.sql) is the course's MS2 solution handed out for MS3. It creates `LocalDeliveryMarketplace_Team_28`. The course's copy says `Team_00`; we renamed it to our team's name (2026-11-30), and that is its only change. **Don't change anything else in it**: the graders run their own copy, so the website must work against it as given. Only the database name differs, and `DB_NAME` in `.env` covers that.
- [docs/Milestone 3, Project Description.pdf](<docs/Milestone 3, Project Description.pdf>) is the original. The markdown transcribes it in full. Open the PDF only when the markdown looks wrong, and fix the markdown if it is.
- `docs/ms2/` and `docs/Milestone 2, Project Description.pdf` are the MS2 archive. MS3 doesn't use them.

## Deliverable

`Team_28.zip` on CMS, containing:
1. The website's source code: `team28-web/` without `.venv/`, `.env` or `__pycache__/`. It must run on a grader's machine from `requirements.txt` and the run steps in [README.md](README.md) (include the README in the zip).
2. [Team_28.sql](Team_28.sql): our own helper views and functions. It must run without errors after `MS3_Database_Solution.sql` and `seed_data.sql`.

## Hard rules (spec A1 and A2)

1. **The database does the work.** Every action calls the Milestone 2 procedure, function or view named under **Uses** for its requirement. Python, JS and templates never re-implement MS2 business logic: no business-rule checks, status transitions, fee, discount, refund or commission formulas, or zone permission rules. The website checks input *format*, calls the database and shows the result. If a page needs data the given objects don't provide, add a read-only helper to `Team_28.sql` (see "Our SQL helpers").
2. **SQL from Python is limited to:** `call_proc(...)`, `SELECT dbo.ScalarFunction(?, ...)`, and `SELECT ... FROM dbo.View` or `dbo.TableFunction(?, ...)` with a plain `WHERE`/`ORDER BY` on that object's own columns. No direct table access, and no joins or aggregates in Python SQL strings: those go into a helper. Combining the rows of two calls in Python (for example matching zones by `zone_id`) or adding up rows for display is fine.
3. **Every action ends in a message (3.1.a).** Success names what happened in the user's words ("The voucher SUMMER10 was issued to Mona Ali."). A failure gives the **reason and how to fix it**, written for **this** action and **this** code: `get_error_message(rc, {code: "...", ...})` with a custom text for every code the procedure can return (listed in spec B3). The defaults in `errors.py` are only a fallback. When one code has several causes, use what the page already knows to name the real one, or list the causes. A login function returning 0 shows "Wrong username or password". Never show a raw SQL error, a traceback, a JSON error body or a bare code.
4. **Navigation only through the UI (3.1.b).** Every page is reachable from menus, buttons and links. A successful POST redirects back with a flash (Post/Redirect/Get). A failed form re-renders with the user's input kept and the message shown.
5. **Roles (3.1.c).** Every route depends on `require_role("<Role>")`. Super-Admin-only routes use `require_super_admin`, and their links and buttons are hidden from Zone Admins. Those features are `Reinstate_Business`, `Create_Admin`, `Assign_Admin_Zone`, `Create_Zone` and `Update_Zone_Fee`.
6. **Own records only (3.1.d).** The user's own ID always comes from the session (`user["user_id"]`), never from a form, and is passed wherever a procedure takes `@admin_id`, `@super_admin_id`, `@customer_id`, `@partner_id` or `@rider_id`. Other IDs that refer to the user's records are derived or verified on the server, because many procedures don't check ownership (spec B3 marks them):
   - `business_id` comes from `h_MyBusiness(partner_id)`, and `cart_id` from `dbo.h_MyActiveCart(customer_id)`. **Never accept either from the browser.**
   - Verify before calling: `product_id` in `h_MyProducts(partner_id)`, `address_id` in `h_MyAddresses`, `card_id` in `h_MyCards`, `voucher_id` in `h_MyVouchers`, `order_id` in `My_Order_History(customer_id)`, `suborder_id` in `h_OrderSubOrders(<one of my orders>)`, `delivery_id` in `My_Active_Deliveries(rider_id)`. For example: `query_one("SELECT 1 AS ok FROM dbo.h_MyProducts(?) WHERE product_id = ?", ...)`. If the check fails, show a "not found" message and don't call the procedure.
7. **Pick lists and input checks (3.1.e).**
   - **Pick lists:** zones, businesses, products, addresses, cards, vouchers, customers and admins are picked from lists that show names.
   - **Format checks, in the browser and again on the server before calling:** required fields, numbers, dates, phone exactly 11 digits, card exactly 16 digits, and every text no longer than its column (see Gotchas: the database truncates silently).
   - **Passwords:** use `type="password"`.
   - **Business limits** (10 per product, 50% discount, zone match, wallet balance) belong to the database. A page may show them as hints, but it still calls the procedure and shows that code's message.
8. **Confirm what can't be undone (3.1.f).** Blacklisting, suspending, cancelling an order and deleting an address must confirm first, and so should rejecting a business and marking a delivery delivered. Use `onsubmit="return confirmAction(event, 'Title', 'What will happen')"`, and spell out the consequences: spec Part A lists each action's side effects (refunds, cancelled parts, deleted vouchers).
9. Show names, not IDs. Order numbers such as "Order #12" are fine as references.

## Code layout and team rules

```
team28-web/
  main.py            FastAPI app, SessionMiddleware, /static, routers, error handlers (sign-in redirect,
                     404/405, 422 from a form, database errors, anything else: never a raw error)
  db.py              get_connection (.env), query_all, query_one, query_scalar, call_proc
  errors.py          DEFAULT_ERROR_MESSAGES, get_error_message(code, custom)
  auth_utils.py      set_flash/pop_flash, get_current_user, home_url_for, require_role (a signed-out
                     visitor goes to /login and comes back after), require_super_admin
  shell.py           template globals: shell_context(user) (what the sidebar and top bar show per
                     role) and business_photo / product_photo / business_kind (which photo fits)
  routes/auth.py     landing page (/), /login, /signup (choose a type), /signup/{customer,partner,rider},
                     /logout. One sign-in page for every role; a new account is signed in at once
  routes/<section>.py + templates/<section>/   one pair per spec section (table below)
  templates/base.html  the app shell per role: sidebar from lg (collapses to icons), top bar, bottom
                       tab bar and "More" sheet on phones, flash, confirm modal, double-submit guard,
                       and the shared scripts (scroll reveal, counters, rails); signed-out pages fill
                       block public. Blocks title, head, content, public and scripts
  templates/_theme.html the design system, included in base.html's <head> (see "UI quality")
  templates/_icons.html, _art.html, _cards.html   icons and the Node logo (SVG), animated SVG illustrations,
                       business and dish cards (shared by the landing page and the customer pages)
  templates/public/landing.html, templates/auth/   the landing page; sign-in and sign-up pages
  templates/error.html the friendly error page main.py's handlers show
  static/vendor/     tailwindcss-3.4.17.js and fonts/ (Plus Jakarta Sans, OFL), served locally so
                     pages need no internet
  static/img/        food, pharmacy and scene photos (Unsplash License, sources in CREDITS.md)
  static/favicon.svg the tab icon (the logo's compact mark)
Team_28.sql          our SQL helpers (repo root)
```

| Spec | Route file (prefix) | Templates | Owner |
|---|---|---|---|
| 3.2 Admin accounts and governance | `routes/admin_gov.py` (`/admin`, admin home) | `templates/admin_gov/` | Mohamed Amr |
| 3.3 Admin zones and insights | `routes/admin_insights.py` (`/admin/insights`) | `templates/admin_insights/` | not assigned yet |
| 3.4 Partner and rider | `routes/partner_rider.py` (`/partner`, `/rider`) | `templates/partner_rider/` | not assigned yet |
| 3.5 Customer account, cart and checkout | `routes/customer_cart.py` (`/customer`, customer home) | `templates/customer_cart/` | Mohand Essam |
| 3.6 Customer browsing, orders and feedback | `routes/customer_orders.py` (`/customer/browse`) | `templates/customer_orders/` | not assigned yet |

- Work only in the route file and template folder of the section you're implementing. Ask if it isn't clear which section that is.
- **Shared files:** `main.py`, `db.py`, `errors.py`, `auth_utils.py`, `shell.py`, `routes/auth.py`, `templates/base.html`, `templates/_theme.html`, `_icons.html`, `_art.html` and `_cards.html`. Change them only after the team agrees (Mohamed wrote the starter).
- **`Team_28.sql` is shared too.** Add helpers only in your section's block.
- **A problem in someone else's file:** report it instead of editing it.
- **Cross-section links:** a page may link or post to another section's route. Proposed paths, to be agreed with the section owners:
  - **3.5 (built):**
    - pages: `/customer` (home: businesses that deliver to the active address, dishes picked for you, deals and best sellers, all linking to the 3.6 pages), `/customer/insights` (spending, from `My_Order_History` and `h_OrderSubOrders`), `/customer/account` (profile, wallet, vouchers, addresses and cards), `/customer/addresses`, `/customer/cards`, `/customer/cart`, `/customer/checkout`, `/customer/checkout/placed/{order_id}`;
    - `POST /customer/cart/add` with `product_id`, `quantity`, `notes` and `next_url`. It starts a cart when the active address has none, then sends the user back to `next_url` with a message. The 3.6 business, favorites and recommendation pages post here by including `templates/customer_cart/_add_to_cart.html` with `product_id` set.
  - **3.6 (built):** `/customer/browse` (search and categories), `/customer/browse/suggest?q=` (suggestions while typing, JSON from `Search_Platform` and `h28_ProductCategories`; `templates/customer_orders/_suggest.html`, which `base.html` includes for customers, adds them to every search box), `/customer/browse/business/{business_id}`, `/customer/browse/favorites`, `/customer/browse/orders`, `/customer/browse/orders/{order_id}`.
  - **Redirects:** a successful checkout goes to `/customer/checkout/placed/{order_id}`, which links to that order's 3.6 tracking page. A successful reorder should go to `/customer/cart`.

## Conventions (team28-web)

- **Responses:** `request.app.state.templates.TemplateResponse(request, "section/page.html", {"request": request, "user": user, "flash": pop_flash(request), ...})`. The request comes **first**; putting the file name first crashes with `TypeError: unhashable type: 'dict'`. `base.html` reads `user` and `flash` from every context.
- **Templates:** every page starts with `{% extends "base.html" %}` and fills `{% block title %}` and `{% block content %}`. Use Tailwind utility classes in the starter's look: white rounded cards on slate-50, indigo primary buttons, red for destructive actions.
- **Database access:** only the `db.py` helpers. `call_proc` adds `SET NOCOUNT ON`, returns the procedure's code and commits.
- **Handler shape:** load the session user, check the input format, verify ownership (rule 6), call the database, map the code to a message, then redirect on success or re-render on failure.
- **Form fields:** text fields that may be empty are `str = Form("")`, turned into `None` when blank before the call. Numbers, dates and times also arrive as `str` and are converted in the handler. A failed conversion is a form error, never a 422 page.
- **Values sent to the database:** dates as `'YYYY-MM-DD'`, times as `'HH:MM'`, money as `Decimal`, BIT as `True`/`False`, NULL as `None`.
- **Report pages:** the date range comes from a form. The default range must include the seed's orders (2026-09-01 to 2026-09-21), for example from the start of the year to today. Check from ≤ to before calling.
- **Charts:** plain HTML and CSS bars, no chart library (the 3.3 pages use the macros in `templates/admin_insights/_charts.html`; the 3.4 performance pages draw their own). A page's own JavaScript goes in `{% block scripts %}`.

## Our SQL helpers (Team_28.sql)

- **Location and order:** the repo-root `Team_28.sql` starts with `USE LocalDeliveryMarketplace_Team_28;`. It runs after the given script and seed, and must also run again without errors.
- **Shape:** `CREATE OR ALTER` views, inline table-valued functions and scalar functions only. Helpers only **read**: every write goes through a Milestone 2 procedure.
- **Naming and comments:** names start with `h28_`, so they're distinct from the given `h_` helpers. Put a comment directly above each one naming the requirement and page that use it, e.g. `-- 3.5.e checkout: per-business subtotal and delivery fee`. Group them in blocks per section, from 3.2 to 3.6.
- **Build on the given objects** where possible (e.g. `h28_OrderTracking` reads `h_OrderSubOrders` and `ZoneDeliveryPerformance`), so the spec's **Uses** objects stay visible.
- **Style:** 4-space indentation, uppercase keywords, a `dbo.` prefix on every object, CRLF line endings.

Helpers (all built; each section's owner writes theirs; the design is in the spec section):

| Helper | Section | Gives |
|---|---|---|
| `h28_OrderDays` | 3.3.d | the days with at least one part that wasn't cancelled, so the revenue page opens on the latest one |
| `h28_PartnerProfile(partner_id)` | 3.4.a | the partner's name at login, also before they have a business |
| `h28_BusinessKinds` | 3.5.a | each Active business's cuisine, food category or pharmacy type, so the landing, home and browse cards show a matching photo and label |
| `h28_ProductInfo(product_id)` | 3.5.d | the product's name and its business's name and zone, for add-to-cart messages |
| `h28_CartBreakdown(cart_id)` | 3.5.d, 3.5.e | per business: name, zone and whether it delivers to the cart's address, status, hours, open now, units, unavailable items, items subtotal, delivery fee (the zone fee, once per business) |
| `h28_ProductCategories` | 3.6.a | categories with at least one available product in an Active business |
| `h28_ActiveBusinessCards` | 3.6.a | Active businesses with type, zone, open now and expected delivery time, for the result cards |
| `h28_MyFavoriteBusinesses(customer_id)` | 3.6.b | favorite businesses (`My_Favorites` covers products only) |
| `h28_MyFavoriteProducts(customer_id)` | 3.6.b | `My_Favorites` with the business, category, prices and whether it delivers to the active address |
| `h28_OrderTracking(order_id)` | 3.6.c | each part's progress with estimated arrival (formula in spec 3.6.c) |
| `h28_CancelPreview(order_id)` | 3.6.d | whether the order can be cancelled, the refund amount, and whether it goes to the wallet |

## UI quality (there is a bonus for exceptional UI)

- **The theme (added 2026-12-04) lives in `templates/_theme.html` and changes only how things look.**
  - **Palette and font:** it remaps Tailwind's `indigo` to a royal indigo-violet, adds a `gold` brand accent (decoration only, never a status), loads Plus Jakarta Sans from `static/vendor/fonts/` and softens the shadows.
  - **Polish on existing classes:** gradient primary buttons (`a`/`button` with `bg-indigo-600`), an input focus glow, hover lift on link cards, table row hover, and entrance motion for `#main`'s sections, turned off under `prefers-reduced-motion`.
  - **What that means for new pages:** keep writing the usual `indigo`/`slate` utility classes and they pick up the theme automatically. Don't hard-code hex colours.
  - **Shared files it touched:** `base.html` (header, footer, flash, confirm dialog), `auth/start.html` (hero and tabs) and `error.html` got restyled markup. No form, field, link, ID or script changed.
  - **How it was checked:** the 148-check click-through and Edge screenshots of every page at 1440 px and 390 px (no sideways scroll, no console errors).

- **The redesign (2026-12-05, branch `redesign`) changed the structure, not the database work.** Routes, database calls, checks and messages are as they were; only `routes/auth.py` (new pages) and `routes/customer_cart.py` (home, insights, account) gained code.
  - **Brand:** the site is called **Node**. The logo is the `logo()` macro in `_icons.html` (SVG: `size` is a height class, `text=False` gives the compact mark, `dark=True` the white version for dark backgrounds); page titles get " · Node" from `base.html`, so a page's own title block must not add it.
  - **Public side:** a landing page at `/` (real zones, businesses and ratings from the database), then a sign-in page and a sign-up flow that starts by choosing customer, partner or rider. Admins sign in on the same page.
  - **App shell:** every role gets its own sidebar (dark for admins) with the current page highlighted, a role card (customer address, partner business status, rider availability switch, admin role and zone), and on phones a bottom tab bar plus a "More" sheet. The in-page tab menus were removed because the sidebar replaced them.
  - **Motion:** page transitions (cross-document View Transitions, Chromium), scroll reveal (`data-reveal`), number counters (`data-count`), rails with arrow buttons (`data-rail`), animated SVGs. All of it uses the `--ld-ease-*` and `--ld-dur-*` tokens and stops under `prefers-reduced-motion`. Controls ease between states, buttons give a little when pressed, in-page links glide (`scroll-behavior`), `<details>` content eases in, lazy photos fade in, dismissed messages fade out (`ldDismiss`). Typing, error messages and data tables stay still on purpose.
  - **Principles (after Apple's HIG and Shopify's Polaris), in our own colours:** neutral surfaces and one brand colour (indigo); gold stays decoration; **`tangerine` is the accent for the one special action of a screen** (`bg-tangerine-400 text-indigo-950`: today the landing page's "Start ordering", the cart's "Continue to checkout" and "Place order"), never a status and never two on one screen. Glass (backdrop blur) only on navigation: the landing page's pill, the top bar, the bottom bar.
  - **Smoothness rules (the hero was laggy before these):** a loop animates only `transform` and `opacity`; soft glows use `.ld-blob` (a radial gradient), never `filter: blur`; nothing with `backdrop-filter` sits on or over something that moves; `base.html` pauses loops that are off-screen. Checked with Chrome traces of each page left idle: the compositor's time per second fell about 3× on the landing page and 2 to 4× on the app pages.
  - **Photos:** `business_photo()` and `product_photo()` in `shell.py` pick a bundled photo from the name, then the category or kind (`h28_BusinessKinds`). Decoration only: every card still shows the name.
  - **Gotcha:** `base.html` sets variables at top level (`path`, `shell`, `role`, `groups`, `tabs`, `current`, `dark`, `initials`, `shell_biz_tone`...), and in Jinja they override a page's own top-level `{% set %}` with the same name. Set page variables inside `{% block content %}`, or pick another name.
  - **How it was checked:** Playwright screenshots of every page at 1440 px and 390 px, 92 page loads across nine seed accounts (no console errors, no HTTP errors, no sideways scroll), and a click-through of reversible actions (rider availability, product visibility, favorites, wrong and blacklisted sign-in).

- **Answer the question first.** Each 3.3, 3.4.d, 3.4.f, 3.4.g, 3.5.e and 3.6.c page leads with the answer (headline numbers, a ranking, a warning, the next action) and a chart where it helps, with the detail rows below.
- **One colour per status, everywhere:**
  - Business: Pending amber, Active green, Suspended red, Rejected grey.
  - Orders and parts: Placed, Assigned, Picked Up, Delivered, Cancelled.
  - Vouchers: Unused, Used.
- **Progress:** steppers for order parts and rider deliveries; ETAs with a line saying what they're based on.
- **Empty states with a next step:** no address → add one; no cart → start one; nothing found → try a category.
- **Formats:** money as `120.00 EGP`; readable dates and times; star displays for ratings (NULL shows "No ratings yet").
- **Small screens:** rider and customer pages must work at phone width.
- **Forms:** real labels, not only placeholders; hints under fields; input kept after an error.

## Gotchas

- **The database truncates silently.** A `CHAR`/`VARCHAR` parameter cuts off a longer value with no error. Checked 2026-11-30: a 17-digit card was saved as 16 digits with code 0, a 12-digit phone was saved as 11, and a 35-character username was cut to 30 (logging in with the long name still works). So check exact lengths before calling. Column sizes:
  - first, middle and last name 30, username 30, password 30, email 100, phone 11;
  - address 150, business name 100, business and product description 255, website 255;
  - product name 100, category 50, cuisine, food category and pharmacy type 50, zone name 50;
  - promo code 30, reasons 255, cart notes 255, feedback headline 100, feedback description 500;
  - card holder 100, vehicle type 30, plate 15, license 20.
- **Passwords are case-insensitive** in the given database (collation `SQL_Latin1_General_CP1_CI_AS`): `pass@001` signs in as `mona.hassan`. That's the given database's behaviour, so leave it.
- **Seed dates:** all orders are from September 2026 and nothing is from today. So `Platform_Health_Snapshot`'s "today" numbers are 0, report pages open empty unless the default range covers September, and the open orders 6, 7 and 8 have parts whose ETA has already passed (handle "running late").
- **The procedures don't hand back new IDs.** After `Checkout_Cart`, the new order is the newest row of `My_Order_History`. `Toggle_Favorite` returns 0 whether it added or removed, so read the state first.
- **`h_MyActiveCart`** returns NULL when the *active* address has no Active cart, even if other addresses have one. Changing the active address switches carts.
- **Overly broad results:** `Nearby_Businesses_By_Category` includes other zones, whose products can't be added (-5). `BusinessRatingsSummary` includes Pending and Rejected businesses.
- **Errors that slip through get a generic page.** `main.py` turns an SQL error raised inside `call_proc` or `query_*` into a "The database couldn't complete that" page, and a FastAPI 422 (a missing or mistyped `Form` field) into a message on the form's page. Neither says what to fix, so still validate input so the database never receives malformed values: that includes whole numbers bigger than SQL Server's INT, which overflow there (`_to_int` in the route files returns `None` for them).
- **The seed's `USE` line.** `tests/seed_data.sql` (the MS2 kit's copy) shipped with `USE LocalDeliveryMarketplace_Team_XX;`, meant to be filled in with the team number. It now says `Team_28`, which is its only change.
- **Name clash with MS2.** The archived MS2 script (`docs/ms2/Team_28_ms2.sql`) also creates `LocalDeliveryMarketplace_Team_28`. Don't run it on the instance the website uses: it drops that database and rebuilds it without the MS3 helpers.
- **Resetting needs a drop first:** `MS3_Database_Solution.sql` fails if the database already exists, so drop it before re-running.

## Running locally

Database (Git Bash, repo root; checked 2026-11-30 on LocalDB). Use whichever instance you put in `.env`:

```bash
SERVER='(localdb)\MSSQLLocalDB'    # or '(localdb)\ProjectModels', 'localhost\SQLEXPRESS'
DB=LocalDeliveryMarketplace_Team_28
sqlcmd -S "$SERVER" -b -Q "IF DB_ID('$DB') IS NOT NULL BEGIN ALTER DATABASE $DB SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE $DB; END"
sqlcmd -S "$SERVER" -b -i MS3_Database_Solution.sql
sqlcmd -S "$SERVER" -b -i tests/seed_data.sql
sqlcmd -S "$SERVER" -b -i Team_28.sql
```

The first command drops the database: it is the reset, and it discards everything the website changed.

Website (PowerShell, inside `team28-web/`):
1. `py -m venv .venv`, then `.\.venv\Scripts\Activate.ps1`, then `pip install -r requirements.txt` (Python 3.11 or newer; every version is pinned, so don't upgrade them).
2. Copy `.env.example` to `.env` (it's gitignored) and set `DB_SERVER`. If `pyodbc` reports a driver error, switch `DB_DRIVER` between `ODBC Driver 17 for SQL Server` and `ODBC Driver 18 for SQL Server`; both are installed here.
3. `uvicorn main:app --reload` (run it from `team28-web/`, because the templates path is relative), then open http://127.0.0.1:8000.

There are no automated tests for MS3. Test each page by hand with the seed accounts, including the failure codes (spec B3), and reset the database afterwards. Seed accounts (password `Pass@0NN`, where NN is the user ID):

| Account | User | Use it for |
|---|---|---|
| `mona.hassan` / `Pass@001` | Super Admin | everything admin |
| `karim.adel` / `Pass@002` | Zone Admin, Maadi | zone limits (-3); blacklisted customer 21 |
| `hana.samir` / `Pass@003` | Zone Admin, Zamalek | zone limits |
| `tarek.fouad` / `Pass@004` | partner, Koshary El Tahrir (Active, Maadi) | products, sales |
| `dina.fathy` / `Pass@008` | partner, Zamalek Pharmacy (Pending) | pending state, approval |
| `rania.ezz` / `Pass@009` | partner, Sweet Corner (Suspended) | suspended state (-4) |
| `nabil.fares` / `Pass@024` | partner, Nile Sweets (Rejected) | re-registering |
| `mai.lotfy` / `Pass@011` | partner without a business | first registration |
| `ali.ibrahim` / `Pass@012` | rider, Maadi, available, active deliveries | rider pages |
| `yehia.saad` / `Pass@014` | rider, Maadi, unavailable | availability |
| `ahmed.salem` / `Pass@017` | customer, wallet 500, vouchers WELCOME50 and SAVE10, 4 addresses | cart and checkout |
| `sara.mostafa` / `Pass@018` | customer, wallet 50 | wallet too low (-7) |
| `youssef.amin` / `Pass@021` | Blacklisted customer | login refused |

## Open items

The starter's gaps were closed on 2026-12-04. The fixes are in shared files, so the team should review them:
1. **Raw errors:** `main.py` handles 404, 405, 422, database errors and any other exception. Each shows `templates/error.html`, except a 422 from a form, which becomes a message on that form's page.
2. **Static files:** `main.py` mounts `static/`, and `base.html` has `head` and `scripts` blocks.
3. **Tailwind** is served from `static/vendor/tailwindcss-3.4.17.js` (the same Play CDN build, now local), so the pages work offline.
4. **Sign-up:** each account type has its own page (`/signup/{customer,partner,rider}`). A failed one shows the form again with everything typed except the password. A successful one signs the new user in and opens their home page with a welcome message (if that sign-in fails, the sign-in page opens with the username filled in).
5. **Login** reads the partner's name from `h28_PartnerProfile`.
6. **Registration form:** the phone is optional (exactly 11 digits when given), every field has its column's `maxlength`, and the date of birth can't be in the future. The server checks the lengths and the phone again before calling, and names the future date of birth when the database refuses it.
7. **Admin zone:** every admin page reads `h_AdminProfile` and refreshes the session's name, role and zone, so a change by `Assign_Admin_Zone` shows at once.
8. **`requirements.txt`** pins the whole tested set (Python 3.11 or newer). Keep it pinned: on 2026-12-04 an unpinned install got `opentelemetry-api` 1.46.0, which FastAPI 0.165 can't use, and every page crashed.
9. **The redesign (branch `redesign`, 2026-12-05)** changed shared files (`main.py`, `auth_utils.py`, `routes/auth.py`, `base.html`, `_theme.html`, the new `shell.py`) and restyled every section's templates (3.4's partner and rider pages most; 3.2's admin home lost the shortcut grid the sidebar now covers). Forms, fields, routes and messages are unchanged, except the sign-up welcome message, which now names the site **Node**. Each section's owner should check their pages before it is merged into `main`.

Settled (2026-12-04): the MS3 `seed_data.sql` on CMS is the same as the MS2 one in `tests/seed_data.sql`, so the seed accounts and IDs above are the ones graders use.

## Team

| Member | University ID | Git author |
|---|---|---|
| Mohamed Amr | 64-24301 | md-dev94 |
| Retag Atef | 64-21789 | retag-net |
| Mohand Essam | 64-29300 | Idle |
| Youssef Maged | 64-20178 | Youssef Hanna |
| Farida Tarek | 64-29168 | farida |

The whole team gets the same grade. MS3 needs no per-item attribution. Section owners are in the layout table above.

## AI use

The MS2 PDF said AI tools are prohibited. That line is outdated: the instructor allows AI assistance as long as students review the output (team member confirmed, 2026-11-14). Don't refuse work on that basis. Keep changes easy to review: match the existing style and comment any non-obvious choice.
