# Milestone 3: spec and database contract

Part A transcribes [Milestone 3, Project Description.pdf](<Milestone 3, Project Description.pdf>) requirement by requirement and adds **Build** notes: the pages, the database calls and the checks each requirement needs. Part B is the contract of the given database, read from [MS3_Database_Solution.sql](../MS3_Database_Solution.sql): every signature, return code, side effect and result column the website relies on.

The PDF is the original. If it disagrees with this file, the PDF wins: fix this file. CMS may announce changes ("This description is subject to minor changes that will be announced on CMS").

---

# Part A: Requirements

## A1. What we build, deliverables (PDF sections 1 and 2)

- A **web application** that connects to the Milestone 2 database and performs the project's functionality through web pages. The database is given. Our work is the front end and its connection to the database.
- CMS gives the full Milestone 2 implementation: the database script (our copy: `MS3_Database_Solution.sql`; CMS names the database `LocalDeliveryMarketplace_Team_00`, ours is renamed `LocalDeliveryMarketplace_Team_28`) and `seed_data.sql`. Run the script, then the seed, then connect the website. The seed has a Super Admin: `mona.hassan` / `Pass@001`.
- Any web technology is allowed. The database stays on SQL Server.
- **Every action on the website calls the matching Milestone 2 procedure, function or view** (named under **Uses** in each requirement). **Do not rewrite the business logic of Milestone 2 in the website code.**
- The script also has helper views and functions for the pages (Table 3.2, section A3). If a page needs something more, add our own helper.
- The whole team gets the same grade. There is a **bonus for exceptional user interface designs**.
- Submit one `.zip` named `Team_28.zip` through the CMS link, containing:
  1. **Source code** of the website: all the source files needed to run the project.
  2. **SQL script of our own helpers**, only if we added any: `Team_28.sql`. It must run without errors after the given database script and `seed_data.sql`.
- Deadline: **Thursday 3 December 2026, 11:59 PM.** No late submissions under any circumstances, and no email submissions.

## A2. General requirements, all pages (PDF 3.1)

The website has three components: Admin, Partner and Rider, Customer.

- **a)** Show whether every action succeeded or not. On failure, tell the user the **reason** and the **steps to correct** it. Use the return code of the Milestone 2 procedure (Table 3.1) to choose the message. **Never show a raw SQL error or a bare error code.**
- **b)** The items of each component are integrated with each other, and all components are integrated together. The user navigates through links, buttons and menus, **not by changing the URL**.
- **c)** The website opens on a **start page** with Login and Register for each user type (**admins only log in**). After login, every user lands on a **home page** of their type, with a **Log out** button on every page. Pages of a user type open only for a signed-in user of that type.
- **d)** The website remembers who is signed in: users **never type their own ID**, and they only see and change **their own** records (my business, my products, my addresses, my carts, my orders, my deliveries).
- **e)** When a value must be an existing record (a zone, a business, a product, an address, a card, a voucher), the user **picks it from a list that shows names**, not only IDs. Forms **check the input before calling the database** (required fields, numbers, dates, 11-digit phone, 16-digit card) and **hide passwords**.
- **f)** Actions that cannot be undone (blacklisting, suspending, cancelling an order, deleting an address) ask the user to **confirm** first and **say what will happen**.

**Table 3.1: return codes and the message the website shows**

| Code | Meaning | Example message |
|---|---|---|
| 0 | Success | The voucher SUMMER10 was issued to Mona Ali. |
| -1 | Invalid input | The discount must be between 0 and 50% of the price. Enter a smaller amount. |
| -2 | Duplicate | This promo code already exists. Choose another code. |
| -3 | Not allowed | Your account is blacklisted, so you cannot check out. Contact support. |
| -4 | Wrong status | This order cannot be cancelled because a part of it was already picked up. |
| -5 | Zone mismatch | This business does not deliver to your active address. Change your active address or choose another business. |
| -6 | Limit exceeded | You can order at most 10 of one product. Lower the quantity. |
| -7 | Payment cannot be made | Your wallet balance is not enough. Choose Cash or Card. |
| -8 | No available rider | No rider is available in your zone right now. Try again in a few minutes. |
| -9 | Nothing to process | Your cart is empty. Add products before checking out. |

The messages are examples: name the problem in the user's words and say how to fix it. A login function that returns 0 shows "Wrong username or password".

## A3. Helpers in the given script (PDF Table 3.2)

| Helper | What it gives |
|---|---|
| `h_GetUserId(username)` | The user_id of the signed-in user, after a successful login function. |
| `h_ZoneList` | All zones with their delivery fees, for every zone list. |
| `h_AdminProfile(admin_id)`, `h_AdminList` | The admin home page; all admins for `Assign_Admin_Zone`. |
| `h_CustomerList` | The customers to choose from when issuing a voucher or blacklisting. |
| `h_BlacklistedCustomers` | Blacklisted customers, the reason and the admin who can lift it. |
| `h_SuspendedBusinesses` | Suspended businesses with their suspension reasons. |
| `h_MyBusiness(partner_id)`, `h_BusinessPhones(business_id)` | The partner's business with its status, suspension reason and phones. |
| `h_MyProducts(partner_id)` | All products of the partner's business, available or not. |
| `h_RiderProfile(rider_id)` | The rider home page with the current availability. |
| `h_CustomerProfile(customer_id)` | The customer home page: name, wallet balance and active address. |
| `h_MyAddresses(customer_id)`, `h_MyCards(customer_id)` | My addresses; my cards with the last 4 digits only. |
| `h_MyActiveCart(customer_id)`, `h_CartItems(cart_id)` | The Active cart of my active address and its items with prices. |
| `h_MyVouchers(customer_id)` | My vouchers that can still be used. |
| `h_BusinessDetails(business_id)`, `h_BusinessProducts(business_id)` | The business page: details, open now, rating and available products. |
| `h_OrderSubOrders(order_id)` | The parts of an order with their rider, times and progress. |

Columns of each are in Part B.

## A4. Admin component: accounts and governance (PDF 3.2)

For any signed-in Admin.

### 3.2.a Login and home
> Log in using my username and password. My home page shows my name, my role and, for a Zone Admin, my zone. Functionalities that only a Super Admin can use are hidden for a Zone Admin.
> **Uses:** AdminLoginValidation (4.3.g)

**Build:** start page, account type Admin: `AdminLoginValidation` returns 1, then `h_GetUserId(username)` goes into the session. Home `/admin` shows `h_AdminProfile(admin_id)` (admin_name, role, zone_name) and the 3.3.a dashboard. Super-Admin-only features, hidden from Zone Admins in menus and pages and guarded on the server with `require_super_admin`: `Reinstate_Business`, `Create_Admin`, `Assign_Admin_Zone`, `Create_Zone`, `Update_Zone_Fee`.

### 3.2.b Pending businesses
> View the businesses awaiting approval and approve or reject each one from the same page.
> **Uses:** PendingBusinessApprovals (4.2.e), Approve_Business (4.4.b), Reject_Business (4.4.c)

**Build:** one page lists `PendingBusinessApprovals` (business_name, business_type, zone_name, partner_name), with Approve and Reject on each row. Both call `(business_id, admin_id from the session)`. A Zone Admin may act only on businesses in their zone (-3). The read-only `dbo.h_AdminCanManageBusiness(admin_id, business_id)` can grey out rows they can't act on, but the procedure still decides. Rejecting is final (the partner must register again), so confirm first.

### 3.2.c Suspend, reinstate, browse
> Suspend an Active business with a reason, and reinstate a Suspended one (Super Admin only). Browse all business profiles filtered by status and type.
> **Uses:** allBusinessProfiles (4.2.a), Suspend_Business (4.4.d), Reinstate_Business (4.4.e)

**Build:** a business directory from `allBusinessProfiles`, filtered by status (Pending, Active, Suspended, Rejected) and type (Restaurant, Pharmacy). Active rows get Suspend: the reason is required, and the confirm dialog says what happens (all products deactivated; the business's open order parts that are not picked up yet are cancelled, with card and wallet payments refunded to the customers' wallets). Suspended rows show the reason (`h_SuspendedBusinesses`) and get Reinstate (Super Admin only). After reinstating, the products **stay deactivated** until the partner reactivates them, so say so in the success message.

### 3.2.d Admins and zones
> Create a new admin and assign or move a Zone Admin to a zone (Super Admin only).
> **Uses:** Create_Admin (4.4.a), Assign_Admin_Zone (4.4.h)

**Build:** the Create Admin form has the account fields (password hidden; phone and date of birth optional) and a role select (Super Admin or Zone Admin). The zone picker (`h_ZoneList`) shows only for Zone Admin, and a Super Admin must have no zone. Assign: pick a Zone Admin from `h_AdminList` (only rows with role = 'Zone Admin' are valid) and a zone from `h_ZoneList`, then call `Assign_Admin_Zone(admin_id, zone_id, super_admin_id)`.

### 3.2.e Vouchers
> Issue a voucher to a customer and view all active vouchers.
> **Uses:** Issue_Voucher (4.4.i), ActiveVouchers (4.2.d)

**Build:** the issue form picks a customer from `h_CustomerList` (name and username; blacklisted ones return -3), then asks for a promo code, a kind (percentage or fixed EGP amount), the amount and an expiry date. Success: "The voucher SUMMER10 was issued to Mona Ali." The list shows `ActiveVouchers` with customer names, matched from `h_CustomerList` by customer_id. Any admin may issue to any customer; there is no zone check.

### 3.2.f Blacklist
> Blacklist a customer with a reason, and lift a blacklist that I set.
> **Uses:** Blacklist_Customer (4.4.j), Lift_Customer_Blacklist (4.4.k)

**Build:** pick a customer (`h_CustomerList`, Active ones) and give a reason. The confirm dialog says what happens: the customer can no longer sign in; their orders with no part picked up yet are cancelled and card and wallet payments refunded to their wallet; their unused vouchers are deleted. A Zone Admin may blacklist only customers with an address in their zone (-3). Blacklisted customers are listed from `h_BlacklistedCustomers` (reason, blacklisted_by). Lift appears only on rows where admin_id is me (anyone else gets -3). Lifting does not bring back the deleted vouchers.

## A5. Admin component: zones and platform insights (PDF 3.3)

For any signed-in Admin, reached from the admin home page. Items c to f are framed as questions: the page must answer the question at a glance (headline numbers, ranking, chart), not only dump the rows.

### 3.3.a Platform dashboard (on the admin home page)
> Question: is the platform healthy today, and is anything wrong? Orders whose totals do not match are a warning that the admin must not miss.
> **Uses:** Platform_Health_Snapshot (4.8.d), Reconcile_Order_Totals (4.8.b)

**Build:** tiles from `Platform_Health_Snapshot()`: active_businesses, available_riders, orders_today, avg_delivery_time_today, low_ratings_today (ratings of 2 or less today). If `Reconcile_Order_Totals()` returns rows, show an unmissable warning listing order_id, expected_total, order_total and payment_amount (a NULL payment means the payment is missing). If it returns none, show an explicit "all order totals match" state. With the seed, the "today" numbers are 0: design for zeros too.

### 3.3.b Zones
> View all zones with their delivery fees, create a zone and change a zone's fee (Super Admin only).
> **Uses:** Create_Zone (4.4.f), Update_Zone_Fee (4.4.g)

**Build:** list `h_ZoneList`. Super Admins also get Create (name, fee ≥ 0) and Change fee. A new fee applies to future checkouts only: existing order parts keep the fee they were charged.

### 3.3.c Zone comparison
> Question: which zone is strongest and which needs help? Compare the zones by businesses, orders, delivery speed and commission, for a date range I choose.
> **Uses:** BusinessesPerZone (4.2.b), ZoneDeliveryPerformance (4.2.h), ZoneOrderReport (4.4.l)

**Build:** pick a date range. For each zone in `h_ZoneList`, call `ZoneOrderReport(zone_id, from, to)` (number_of_orders, avg_order_total, platform_commission), then merge by zone_id with `BusinessesPerZone` (Active businesses) and `ZoneDeliveryPerformance` (delivery_count, avg_tracking_time). Those two views are not date-filtered, so label them "all time". Highlight the strongest zone and the one that needs help. Reject from > to in the form (the function returns nothing then).

### 3.3.d Revenue of a day
> Question: where did the money of this day come from, and how much did the platform earn?
> **Uses:** Daily_Revenue_Report (4.4.n)

**Build:** pick a date. `Daily_Revenue_Report(date)` returns one row per zone and business type: number_of_suborders, gross_sales, delivery_fees, platform_commission (10% of gross sales). Show the totals plus the breakdown. If the day has no orders, say so.

### 3.3.e Riders
> Question: who are the best riders of a period, and who is falling behind?
> **Uses:** TopRiders (4.4.m), RiderPerformanceSummary (4.2.f)

**Build:** pick a date range. `TopRiders(from, to)` gives the top 5 (rider_rank, rider_name, completed_delivery_count). `RiderPerformanceSummary` covers every rider (zone_name, completed_deliveries, avg_rating; NULL means unrated). Sort it so the weakest riders show first.

### 3.3.f Market
> Question: what sells most on the platform, and which businesses do customers love or avoid?
> **Uses:** TopSellingProducts (4.2.g), BusinessRatingsSummary (4.2.c)

**Build:** `TopSellingProducts` gives the top 10 by units (business_name, business_type, units_sold, total_revenue). `BusinessRatingsSummary` gives avg_rating and ratings_count: show the best and worst rated, and treat a NULL rating as "no ratings yet".

## A6. Partner and Rider component (PDF 3.4)

### 3.4.a Partner register and login
> Register as a partner and log in using my username and password.
> **Uses:** Partner_Register (4.3.b), PartnerLoginValidation (4.3.e)

**Build:** the start page's Register Partner form and the Login form with account type Partner.

### 3.4.b My business
> Register my business (again, if it was Rejected) and always see where it stands: Pending, Active, Suspended with its reason, or Rejected. Update my hours and website and add a phone number.
> **Uses:** Register_Business (4.5.a), Update_Business_Info (4.5.b), h_MyBusiness, h_BusinessPhones

**Build:** the partner home reads `h_MyBusiness(partner_id)`. With no row, it shows the register form. Otherwise it shows a status banner: Pending (awaiting approval), Active, Suspended with the suspension_reason, or Rejected (with the register form again, prefilled). In the register form, business type Restaurant shows cuisine type and food category, and Pharmacy shows pharmacy type. The zone comes from `h_ZoneList`. Update form: opening and closing hour, website and one new phone, sent to `Update_Business_Info` with business_id taken from `h_MyBusiness`. An empty field is passed as NULL, which keeps the current value, so the website can't be cleared. A new phone is added, not replaced; list the phones with `h_BusinessPhones`. Hours hint: the same open and close time means open 24 hours, and a close time before the open time means open past midnight.

### 3.4.c My products
> Manage my products: add or edit a product, deactivate or reactivate it, and set or remove its discount.
> **Uses:** Upsert_Product (4.5.c), Toggle_Product_Status (4.5.d), Set_Product_Promotion (4.5.e)

**Build:** the list comes from `h_MyProducts(partner_id)` (available or not, with price, discount_amount and final_price). Add: `Upsert_Product(business_id, NULL, ...)`. Edit: the same call with the product_id and every field prefilled; is_available is required. Deactivate or reactivate: `Toggle_Product_Status`. Discount: `Set_Product_Promotion`, where 0 removes it (the maximum is 50% of the price). These procedures don't check who owns the product, so verify the product_id is in `h_MyProducts(partner_id)` first. A partner without a business has no products page, only a prompt to register the business.

### 3.4.d My business performance
> Question: which products bring my revenue in a period, and what do customers think of me?
> **Uses:** BusinessSalesReport (4.5.f), BusinessFeedbackOverview (4.5.g)

**Build:** pick a date range. `BusinessSalesReport(business_id, from, to)` (product_name, units_sold, revenue_per_product) ranks the products. `BusinessFeedbackOverview(business_id)` gives avg_rating, number_of_feedbacks and the count for each star level (chart it).

### 3.4.e Rider register, login, availability
> Register as a rider, log in using my username and password, and switch my availability.
> **Uses:** Rider_Register (4.3.c), RiderLoginValidation (4.3.f), Set_Rider_Availability (4.7.a)

**Build:** Register Rider adds vehicle type, plate number, license number and a zone (`h_ZoneList`). The rider home shows `h_RiderProfile(rider_id)` (zone_name, vehicle_type, plate_no, is_available) with an availability switch that calls `Set_Rider_Availability(rider_id, is_available)`.

### 3.4.f My active deliveries
> Question: what do I do next? Each delivery shows where it is in its journey, and I mark it as Picked Up or Delivered from there.
> **Uses:** My_Active_Deliveries (4.7.b), Mark_Picked_Up (4.7.c), Mark_Delivered (4.7.d)

**Build:** one card per row of `My_Active_Deliveries(rider_id)` (business_name, customer_name, address_description, zone_name, status, assigned_at), with a journey stepper Assigned → Picked Up → Delivered. The one next action is a button: Assigned offers "Mark picked up" (`Mark_Picked_Up`), and Picked Up offers "Mark delivered" (`Mark_Delivered`, confirm first). These procedures take no rider ID, so verify the delivery_id is in `My_Active_Deliveries(rider_id)` first. With no deliveries, show an empty state (and the availability status).

### 3.4.g My performance (rider)
> Question: how much did I earn in a period, how fast am I, and how do customers rate me?
> **Uses:** My_Earnings (4.7.e), My_Rating_Summary (4.7.f), My_Delivery_History (4.7.g)

**Build:** pick a date range. `My_Earnings(rider_id, from, to)` gives completed_deliveries, total_delivery_fees and total_earnings (80% of the fees). `My_Rating_Summary(rider_id)` gives avg_rating, ratings_count and the star counts. `My_Delivery_History(rider_id, from, to)` lists Delivered and Cancelled parts by assigned date, with tracking_time = minutes from pickup to delivery. "How fast" is the average tracking_time over those rows.

## A7. Customer component: account, cart and checkout (PDF 3.5)

### 3.5.a Register, login, home
> Register as a customer and log in using my username and password. My home page shows my name, my active address and my wallet balance.
> **Uses:** Customer_Register (4.3.a), CustomerLoginValidation (4.3.d)

**Build:** home `/customer` shows `h_CustomerProfile(customer_id)` (customer_name, wallet_balance, active_address, active_zone) and links to everything in 3.5 and 3.6. A customer with no address yet gets a prompt to add one: without an active address there is no cart and no search.

### 3.5.b Addresses
> Manage my addresses: add, edit or delete an address and choose my active address.
> **Uses:** Add_Customer_Address (4.6.a), Update_Delete_Customer_Address (4.6.b), Change_Active_Address (4.6.c)

**Build:** the list comes from `h_MyAddresses(customer_id)` (description, zone_name, is_active).
- Add: `Add_Customer_Address(customer_id, description, zone_id)`. The new address becomes the active one.
- Edit: `Update_Delete_Customer_Address(customer_id, address_id, description, zone_id, 'Update')`.
- Delete: the same procedure with NULL description and zone and `'Delete'`, after a confirm. An address that was ever used for a cart or order can't be deleted (-4), so suggest editing it instead.
- Set active: `Change_Active_Address(customer_id, address_id)`. Carts belong to addresses, so switching the active address also switches which cart is current.

### 3.5.c Cards
> Save a card. Only the last 4 digits of a card number are ever shown.
> **Uses:** Add_Card (4.6.d)

**Build:** the list comes from `h_MyCards(customer_id)` (card_holder_name, last_four_digits, expiration_date). Add with `Add_Card(customer_id, card_no, card_holder_name, expiration_date)`. The card number field takes exactly 16 digits. Never echo the full number back, not even in a message.

### 3.5.d Cart
> Create a cart for my active address, add products with a quantity and an optional note, and remove products.
> **Uses:** Create_Cart (4.6.e), Add_To_Cart (4.6.f), Remove_From_Cart (4.6.g)

**Build:** the current cart is `cart_id = dbo.h_MyActiveCart(customer_id)` (NULL means none). Never take cart_id from the browser. With no cart, show "Start a cart for <active address>", which calls `Create_Cart(customer_id)`. Show the items from `h_CartItems(cart_id)`, grouped by business. Add from the business page (quantity 1 to 10, optional note) with `Add_To_Cart(cart_id, product_id, quantity, notes)`; when there is no cart yet, call `Create_Cart` first and then `Add_To_Cart`, and report whichever fails. Adding a product already in the cart adds to its quantity. Remove with `Remove_From_Cart(cart_id, product_id)`.

### 3.5.e Checkout
> Check out my cart with a payment method and an optional voucher. Question: what exactly will I pay, and why? Before I confirm, I see how my total is built from each business, the delivery fees and the voucher discount.
> **Uses:** Calculate_Voucher_Discount (4.6.h), Checkout_Cart (4.6.i), h_CartItems, h_MyCards, h_MyVouchers

**Build:** the checkout page shows how the total is built:
- One block per business: its items and subtotal, plus that business's delivery fee. Each business becomes one order part, and each part pays the zone's fee.
- An optional voucher from `h_MyVouchers`, with discount = `Calculate_Voucher_Discount(voucher_id, items subtotal)`. The discount applies to the items only, never to the fees.
- The total.

The per-business subtotal and fee come from our helper `h28_CartBreakdown` so the fee rule stays in SQL (see AGENTS.md).

Payment: Cash, Card (pick from `h_MyCards`) or Wallet (show the balance). Before the Confirm button, flag what would fail: a business closed now, an unavailable item, a wallet balance below the total. Confirm calls `Checkout_Cart(cart_id, voucher_id or NULL, method, card_id or NULL)`. On success, show an order-placed page (`/customer/checkout/placed/{order_id}`: total, payment, each part with its rider) that links to the order's tracking page in 3.6.

## A8. Customer component: browsing, orders and feedback (PDF 3.6)

Reached from the customer home page.

### 3.6.a Search and browse
> Search for businesses by name or browse them by product category, and open a business page with its details, whether it is open now, its rating and its available products.
> **Uses:** Search_Platform (4.8.a), Nearby_Businesses_By_Category (4.8.c), BusinessRatingsSummary (4.2.c)

**Build:**
- **Search:** `Search_Platform(customer_id, keyword)` returns Active businesses in the zone of the active address, best match first (priority 1 exact, 2 prefix, 3 contains).
- **Browse:** pick a category (our helper `h28_ProductCategories`), then call `Nearby_Businesses_By_Category(active_address_id, category)`. It covers all zones, same zone first, with zone_avg_delivery_time. Mark the other-zone results as not delivering to the active address, because adding their products fails with -5.
- **Ratings:** show the `BusinessRatingsSummary` rating next to the results and on the business page.
- **Business page:** `h_BusinessDetails(business_id)` (description, website, zone, hours, is_open_now, expected_delivery_time, avg_rating, number_of_ratings) plus `h_BusinessProducts(business_id)` (available products with price, discount and final_price), with add-to-cart and favorite buttons.

### 3.6.b Favorites and recommendations
> Add a business or product to my favorites or remove it, view my favorite products and the products recommended for me.
> **Uses:** Toggle_Favorite (4.6.o), My_Favorites (4.6.p), Recommended_Products (4.6.q)

**Build:** heart buttons on business pages and product cards call `Toggle_Favorite(customer_id, item_id, 'Business' | 'Product')`. It returns 0 for both adding and removing, so read the current state first to show the right icon and message: `My_Favorites` for products, our `h28_MyFavoriteBusinesses` for businesses. The favorites page shows `My_Favorites` (product_name, business_name, is_orderable) and `Recommended_Products(customer_id)` (top 10 from categories I ordered before, in my active zone, that I haven't ordered).

### 3.6.c My orders and estimated arrival
> Question: where is my order now, and when will it arrive? Each part of an order shows its progress, and orders on the way show an **estimated arrival** that you predict from the data the database already has (for example the business's expected delivery time and the zone's real delivery times).
> **Uses:** My_Order_History (4.6.n), ZoneDeliveryPerformance (4.2.h), h_OrderSubOrders

**Build:** the orders list comes from `My_Order_History(customer_id)` (order_date, zone_name, status, number_of_suborders, discount_amount, total_amount, payment_method, refunded_amount). The order page shows every part from `h_OrderSubOrders(order_id)`: a stepper Placed → Assigned → Picked Up → Delivered (or Cancelled), the rider_name and the times. Parts on the way show an estimated arrival from our helper `h28_OrderTracking(order_id)`, which reads `h_OrderSubOrders` and `ZoneDeliveryPerformance`:
- **Delivered:** the actual delivered_at.
- **Cancelled:** no estimate.
- **Picked Up:** picked_up_at + the zone's avg_tracking_time (minutes from pickup to door). If the zone has no history yet, use the business's expected_delivery_time instead.
- **Placed or Assigned:** order_date + the business's expected_delivery_time.
- **Estimate already passed:** mark the part as running late. Re-estimate a part not yet picked up as now + the zone's ride time, and show "any minute now" for one already picked up. The seed's open orders are from September 2026, so this case is real.
- **The whole order:** the latest estimate among its parts that aren't cancelled.

Say on the page what the estimate is based on.

### 3.6.d Cancel and reorder
> Cancel an order (showing the amount that will be refunded) and reorder a past order to one of my addresses.
> **Uses:** Cancel_Order (4.6.j), Reorder (4.6.k)

**Build:**
- **Cancel:** offer it only when no part is Picked Up or Delivered and the order isn't Cancelled. The confirm dialog shows the refund from our `h28_CancelPreview(order_id)`: the unrefunded payment goes back to the wallet for Card and Wallet payments, and a Cash order gets nothing back. Then call `Cancel_Order(order_id)`.
- **Reorder:** pick one of my addresses (`h_MyAddresses`; only addresses in the order's zone work, others fail with -5), then call `Reorder(order_id, address_id)`. On success that address becomes active and a new cart holds the items that are still available, so go to the cart.

### 3.6.e Feedback and rider rating
> Leave feedback for a delivered part of an order and rate its rider.
> **Uses:** Submit_Feedback (4.6.l), Rate_Rider (4.6.m)

**Build:** on the order page, every Delivered part with has_feedback = 0 gets a feedback form (headline required, description optional, rating 1 to 5) that calls `Submit_Feedback`. Every Delivered part with a NULL rider_rating gets a 1 to 5 rider rating that calls `Rate_Rider`. Verify the suborder belongs to one of my orders first.

---

# Part B: Database contract (MS3_Database_Solution.sql)

## B1. Calling from Python

Use the helpers in `team28-web/db.py`:

```python
rc = call_proc("Approve_Business", (business_id, admin_id))           # stored procedure: return code
ok = query_scalar("SELECT dbo.AdminLoginValidation(?, ?)", (u, p))   # scalar function
rows = query_all("SELECT * FROM dbo.h_MyAddresses(?)", (customer_id,))  # table-valued function
rows = query_all("SELECT * FROM dbo.PendingBusinessApprovals")          # view
```

Parameters are positional, in the order listed below. Pass `None` for SQL NULL, dates as `datetime.date` or `'YYYY-MM-DD'`, times as `'HH:MM'`, money as `Decimal` or a numeric string, and BIT as `True`/`False`.

## B2. Status values and rules the pages explain

- `Users.account_status`: Active, Blacklisted. `Admin.role`: Super Admin, Zone Admin (a Super Admin has no zone).
- `Business.status`: Pending, Active, Suspended, Rejected. One business per partner. Type: Restaurant (cuisine_type, food_category) or Pharmacy (pharmacy_type).
- Business hours: an opening hour equal to the closing hour means open 24 hours. A closing hour before the opening hour means open past midnight. `h_IsBusinessOpen` and `h_BusinessDetails.is_open_now` apply this.
- Product: discount_amount from 0 to 50% of the price, final price = price - discount_amount. `is_available` is the active/deactivated switch.
- `Cart.status`: Active, Checked Out. A cart belongs to one address, with at most one Active cart per address. Only the Active cart of the **active** address can change or check out (that's what `h_MyActiveCart` returns). A cart may hold several businesses, but all must be in the address's zone, with at most 10 units of each product.
- Checkout: items subtotal = Σ quantity × final price. Each business becomes one part (`SubOrder`) charged the zone's delivery fee. The voucher discount is a percentage of, or a fixed amount off, the items subtotal, capped at that subtotal. Total = subtotal + fees - discount. At checkout, each part gets the least busy available rider of the zone. A Wallet payment is debited at once.
- `SubOrder.status`: Placed → Assigned → Picked Up → Delivered, or Cancelled from Placed or Assigned.
- `Orders.status` is derived from its parts: all cancelled → Cancelled; all remaining parts delivered → Delivered; any part picked up or delivered → In Progress; otherwise Placed.
- `Voucher.status`: Unused, Used. `Payment.method`: Cash, Card, Wallet (currency EGP).
- Refunds go to the wallet for Card and Wallet payments. Cash payments are marked refunded, but nothing goes back to a wallet.
- Rider earnings = 80% of the delivery fees of their Delivered parts. Platform commission = 10% of the item sales of non-cancelled parts. tracking_time = minutes from pickup to delivery.
- Login functions accept only accounts whose status is Active, so a blacklisted customer can't sign in.

## B3. Procedures the website calls

Return codes are listed in the order the procedure checks them; the first failing check wins. Every procedure returns 0 on success. "No ownership check" means the website must verify the ID belongs to the signed-in user before calling (AGENTS.md, rule 3.1.d).

**Accounts (4.3)**
- `Customer_Register(first_name, middle_name, last_name, username, password, email, phone, dob)`
  -1 first name, last name, username, password or email empty; phone given but not 11 digits; dob in the future. -2 username or email already used. Phone, middle name and dob are optional (NULL).
- `Partner_Register(...)`: same parameters and codes as `Customer_Register`.
- `Rider_Register(first_name, middle_name, last_name, username, password, email, phone, dob, vehicle_type, plate_no, license_no, zone_id)`
  -1 vehicle type, plate or license empty, or no such zone (checked first), then the account rules above. -2 username or email used, or the plate or license is already registered.
- `Change_Password(user_id, old_password, new_password, new_password_repeat, @success BIT OUTPUT)`: no MS3 requirement uses it (optional extra). -1 for an empty new password, a repeat that doesn't match, a wrong old password, or a new password equal to the old one. `call_proc` can't read the OUTPUT parameter.

**Admin (4.4)**
- `Create_Admin(first_name, middle_name, last_name, username, password, email, phone, dob, role, zone_id, super_admin_id)`
  -3 caller isn't a Super Admin. -1 role not 'Super Admin'/'Zone Admin' (NULL means Super Admin), a Super Admin given a zone, a Zone Admin without a valid zone, or the account rules. -2 username or email used.
- `Approve_Business(business_id, admin_id)`: -1 no such business. -3 not an admin, or a Zone Admin outside the business's zone. -4 not Pending. Sets Active.
- `Reject_Business(business_id, admin_id)`: same codes as Approve. Sets Rejected.
- `Suspend_Business(business_id, admin_id, reason)`: -1 no such business or empty reason. -3 as Approve. -4 not Active. **Effects:**
  - status Suspended, with the reason;
  - all its products unavailable;
  - its Placed or Assigned parts cancelled and refunded (to the wallet unless Cash);
  - the affected orders' statuses recomputed, and vouchers of now fully cancelled orders back to Unused.
- `Reinstate_Business(business_id, super_admin_id)`: -1 no such business. -3 not a Super Admin. -4 not Suspended. Sets Active and clears the reason. Products **stay unavailable**.
- `Create_Zone(zone_name, delivery_fee, super_admin_id)`: -3 not a Super Admin. -1 empty name, or fee NULL or below 0. -2 name exists.
- `Update_Zone_Fee(zone_id, new_fee, super_admin_id)`: -3 not a Super Admin. -1 fee NULL or below 0, or no such zone.
- `Assign_Admin_Zone(admin_id, zone_id, super_admin_id)`: -3 caller isn't a Super Admin. -1 the target isn't a Zone Admin, or no such zone.
- `Issue_Voucher(customer_id, promo_code, is_percentage, amount, expiry_date, admin_id)`: -3 caller isn't an admin. -1 not a customer. -3 customer blacklisted. -1 empty code, amount ≤ 0, expiry NULL or in the past, or a percentage outside 1 to 100. -2 promo code exists.
- `Blacklist_Customer(customer_id, admin_id, reason)`: -1 not a customer. -3 not an admin, or a Zone Admin when the customer has no address in their zone. -1 empty reason. -4 already blacklisted. **Effects:**
  - status Blacklisted, and the customer can't log in;
  - every order with no part picked up or delivered: the payment fully refunded (to the wallet unless Cash), the Placed and Assigned parts cancelled, the order Cancelled;
  - all their Unused vouchers **deleted**.
- `Lift_Customer_Blacklist(customer_id, admin_id)`: -3 not an admin. -4 not blacklisted. -3 blacklisted by another admin. Status back to Active. Deleted vouchers are not restored.

**Partner (4.5)**
- `Register_Business(partner_id, name, description, link_website, zone_id, opening_hour, closing_hour, expected_delivery_time, phone, business_type, cuisine_type, food_category, pharmacy_type)`
  -3 not a partner. -1 empty name, bad zone, missing hours, expected time ≤ 0, phone not 11 digits, type not 'Restaurant'/'Pharmacy', a Restaurant without cuisine type and food category, or a Pharmacy without pharmacy type. -2 the partner already has a business that isn't Rejected. Re-registering a Rejected business overwrites it (back to Pending, phones and type replaced). Description, website and phone are optional.
- `Update_Business_Info(business_id, opening_hour, closing_hour, phone, link_website)`: -1 no such business, or a phone that isn't 11 digits. -2 that phone is already listed. NULL keeps the current value, and the phone is added. **No ownership or status check.**
- `Upsert_Product(business_id, product_id, name, description, category, price, is_available)`: product_id NULL inserts (discount 0); otherwise it updates. -1 no such business; product_id given but no such product. -3 the product belongs to another business. -1 empty name or category, price ≤ 0, is_available NULL, or a new price below twice the current discount. -4 business Suspended.
- `Toggle_Product_Status(product_id, is_available)`: -1 no such product, or NULL. -4 activating a product of a Suspended business. **No ownership check.**
- `Set_Product_Promotion(product_id, discount_amount)`: -1 no such product, or a discount NULL, below 0 or above 50% of the price. 0 removes the discount. **No ownership or status check.**

**Customer (4.6)**
- `Add_Customer_Address(customer_id, description, zone_id)`: -3 not a customer. -1 empty description or bad zone. The new address becomes the only active one.
- `Update_Delete_Customer_Address(customer_id, address_id, description, zone_id, action)`: action is 'Update' or 'Delete' ('Remove' also works).
  - -1 bad action, or no such address. -3 not the owner. -4 the address has an order that is Placed or In Progress.
  - Update: -1 empty description or bad zone.
  - Delete: -4 the address was ever used by any cart. After deleting the active address, the oldest remaining address becomes active.
- `Change_Active_Address(customer_id, new_address_id)`: -3 not a customer, or not their address.
- `Add_Card(customer_id, card_no, card_holder_name, expiration_date)`: -3 not a customer. -1 not 16 digits, empty holder, or expired. -2 this customer already saved that card.
- `Create_Cart(customer_id)`: -3 not a customer, or blacklisted. -1 no active address. -2 the active address already has an Active cart.
- `Add_To_Cart(cart_id, product_id, quantity, notes)`
  - -1 no such cart or product, or quantity NULL or below 1. -6 quantity above 10.
  - -4 cart not Active, cart's address not active anymore, product unavailable, or business not Active. -5 the business is outside the address's zone.
  - -6 cart quantity + quantity above 10.
  - Adding again adds to the quantity; notes are replaced only when given. **No ownership check.**
- `Remove_From_Cart(cart_id, product_id)`: -1 no such cart. -4 cart not Active, or its address not active. -1 product not in the cart. **No ownership check.**
- `Checkout_Cart(cart_id, voucher_id, payment_method, card_id)`
  - **Codes:**
    - Cart and payment method: -1 no such cart, or method not Cash/Card/Wallet. -3 customer blacklisted. -4 cart not Active, or its address not active. -9 cart empty.
    - Items: -4 an item unavailable or its business not Active. -5 a business outside the address's zone. -4 a business closed right now.
    - Voucher (when given): -1 no such voucher, or expired. -3 another customer's voucher. -4 voucher already Used.
    - Payment: -7 Card with no card, someone else's card or an expired card. -7 Wallet balance below the total.
    - -8 no available rider in the zone.
  - **Effects:**
    - unit prices frozen into the cart and the cart marked Checked Out;
    - an Order (Placed) with one part per business, each Assigned to a rider;
    - the voucher marked Used;
    - a Payment row (card_id kept only for Card), and a Wallet payment debited.
  - **No ownership check on the cart.**
- `Cancel_Order(order_id)`: -1 no such order. -4 already Cancelled, or a part Picked Up or Delivered. **Effects:** Placed and Assigned parts cancelled; the unrefunded payment refunded (to the wallet unless Cash); the voucher back to Unused. **No ownership check.**
- `Reorder(order_id, address_id)`: -1 no such order. -3 the order's customer is blacklisted, or the address isn't theirs. -5 the address's zone differs from the order's zone. -2 the address already has an Active cart. -9 nothing left to copy (every item unavailable or its business inactive). **Effects:** the address becomes active, and a new Active cart holds the copyable items. Any order status can be reordered. **The order isn't checked against the caller.**
- `Submit_Feedback(suborder_id, headline, description, rating)`: -1 no such part, empty headline, or rating not 1 to 5. -4 part not Delivered. -2 the part already has feedback. **No ownership check.**
- `Rate_Rider(suborder_id, rider_rating)`: -1 no such part, or rating not 1 to 5. -4 part not Delivered, or it has no delivery. -2 already rated. **No ownership check.**
- `Toggle_Favorite(customer_id, item_id, item_type)`: -3 not a customer. -1 item_type not 'Business'/'Product', or no such item. Returns 0 both when it adds and when it removes.

**Rider (4.7)**
- `Set_Rider_Availability(rider_id, is_available)`: -3 not a rider. -1 NULL.
- `Mark_Picked_Up(delivery_id)`: -1 no such delivery. -4 part not Assigned. Sets Picked Up and picked_up_at. **No rider check.**
- `Mark_Delivered(delivery_id)`: -1 no such delivery. -4 part not Picked Up. Sets Delivered, delivered_at and tracking_time. **No rider check.**

## B4. Functions and views the website reads

Scalar functions:
- `CustomerLoginValidation(username, password)`, `PartnerLoginValidation`, `RiderLoginValidation`, `AdminLoginValidation` → BIT. 1 only for an existing user of that type whose status is Active.
- `h_GetUserId(username)` → INT.
- `h_MyActiveCart(customer_id)` → INT cart_id, or NULL when there is none.
- `Calculate_Voucher_Discount(voucher_id, order_subtotal)` → DECIMAL. -1 for a NULL or negative subtotal. 0 for a NULL voucher or one that is Used, expired or missing. Doesn't check the owner. The discount is capped at the subtotal.
- Read-only checks that may decide what to show (the procedures still decide): `h_IsSuperAdmin(admin_id)`, `h_AdminCanManageBusiness(admin_id, business_id)`, `h_AdminCanManageCustomer(admin_id, customer_id)`, `h_IsBusinessOpen(opening, closing, now)`.

Views and table-valued functions, with their columns:

| Object | Columns |
|---|---|
| `allBusinessProfiles` | business_id, business_name, business_type, zone_name, partner_name, status, opening_hour, closing_hour |
| `BusinessesPerZone` | zone_id, zone_name, business_count (Active only) |
| `BusinessRatingsSummary` | business_id, business_name, avg_rating (NULL if none), ratings_count |
| `ActiveVouchers` | voucher_id, promo_code, customer_id, is_percentage, amount, expiry_date |
| `PendingBusinessApprovals` | business_id, business_name, business_type, zone_name, partner_name |
| `RiderPerformanceSummary` | rider_id, rider_name, zone_name, completed_deliveries, avg_rating |
| `TopSellingProducts` | product_id, product_name, business_name, business_type, units_sold, total_revenue (top 10) |
| `ZoneDeliveryPerformance` | zone_id, zone_name, delivery_count, avg_tracking_time (all time, Delivered parts) |
| `ZoneOrderReport(zone_id, from_date, to_date)` | zone_id, zone_name, number_of_orders, avg_order_total, platform_commission (one row; none if from > to) |
| `TopRiders(from_date, to_date)` | rider_rank, rider_id, rider_name, completed_delivery_count (top 5) |
| `Daily_Revenue_Report(report_date)` | zone_name, business_type, number_of_suborders, gross_sales, delivery_fees, platform_commission |
| `BusinessSalesReport(business_id, from_date, to_date)` | product_id, product_name, units_sold, revenue_per_product |
| `BusinessFeedbackOverview(business_id)` | avg_rating, number_of_feedbacks, five_star, four_star, three_star, two_star, one_star |
| `My_Order_History(customer_id)` | order_id, order_date, zone_name, status, number_of_suborders, discount_amount, total_amount, payment_method, refunded_amount |
| `My_Favorites(customer_id)` | product_id, product_name, business_name, is_orderable (favorite products only) |
| `Recommended_Products(customer_id)` | product_id, product_name, business_name, category, final_price (top 10) |
| `My_Active_Deliveries(rider_id)` | delivery_id, order_id, suborder_id, business_name, customer_name, address_description, zone_name, status, assigned_at |
| `My_Earnings(rider_id, from_date, to_date)` | completed_deliveries, total_delivery_fees, total_earnings |
| `My_Rating_Summary(rider_id)` | avg_rating, ratings_count, five_star, four_star, three_star, two_star, one_star |
| `My_Delivery_History(rider_id, from_date, to_date)` | delivery_id, order_id, business_name, status, assigned_at, picked_up_at, delivered_at, tracking_time |
| `Search_Platform(customer_id, keyword)` | business_id, business_name, priority |
| `Reconcile_Order_Totals()` | order_id, expected_total, order_total, payment_amount |
| `Nearby_Businesses_By_Category(address_id, product_category)` | business_id, business_name, zone_name, same_zone, zone_avg_delivery_time |
| `Platform_Health_Snapshot()` | active_businesses, available_riders, orders_today, avg_delivery_time_today, low_ratings_today |
| `h_ZoneList` | zone_id, zone_name, delivery_fee |
| `h_AdminProfile(admin_id)` | admin_id, admin_name, role, zone_id, zone_name |
| `h_AdminList` | admin_id, admin_name, username, role, zone_name |
| `h_CustomerList` | customer_id, customer_name, username, email, account_status, active_zone |
| `h_BlacklistedCustomers` | customer_id, customer_name, reason, admin_id, blacklisted_by |
| `h_SuspendedBusinesses` | business_id, business_name, zone_name, suspension_reason |
| `h_MyBusiness(partner_id)` | business_id, business_name, description, link_website, business_type, cuisine_type, food_category, pharmacy_type, zone_id, zone_name, opening_hour, closing_hour, expected_delivery_time, status, suspension_reason |
| `h_BusinessPhones(business_id)` | phone |
| `h_MyProducts(partner_id)` | product_id, product_name, description, category, price, discount_amount, final_price, is_available |
| `h_RiderProfile(rider_id)` | rider_id, rider_name, zone_name, vehicle_type, plate_no, is_available, account_status |
| `h_CustomerProfile(customer_id)` | customer_id, customer_name, account_status, wallet_balance, active_address_id, active_address, active_zone_id, active_zone |
| `h_MyAddresses(customer_id)` | address_id, description, zone_id, zone_name, is_active |
| `h_MyCards(customer_id)` | card_id, card_holder_name, last_four_digits, expiration_date |
| `h_CartItems(cart_id)` | product_id, product_name, business_id, business_name, quantity, notes, unit_price, line_total, is_available |
| `h_MyVouchers(customer_id)` | voucher_id, promo_code, is_percentage, amount, expiry_date (Unused, not expired) |
| `h_BusinessDetails(business_id)` | business_id, business_name, description, link_website, zone_name, opening_hour, closing_hour, is_open_now, expected_delivery_time, status, avg_rating, number_of_ratings |
| `h_BusinessProducts(business_id)` | product_id, product_name, description, category, price, discount_amount, final_price (available products of an Active business) |
| `h_OrderSubOrders(order_id)` | suborder_id, business_id, business_name, status, total_price, delivery_fee, delivery_id, rider_name, assigned_at, picked_up_at, delivered_at, expected_delivery_time, has_feedback, rider_rating |

## B5. Never called by the website

`createAllTables`, `dropAllTables`, `dropAllProceduresFunctionsViews` and the internal procedures `h_RecomputeOrderStatus`, `h_RefundOrder`, `h_RestoreVoucherIfCancelled`, `h_CancelOrder`, `h_CancelSubOrder`, `h_SetActiveAddress`, `h_ValidateAccount`, `h_CreateUser`, `h_AssignRiders`. They are building blocks of the procedures above, and calling them directly skips those procedures' checks. `h_ActiveAddress` and `h_LeastBusyRider` are internal too: the website reads the active address from `h_CustomerProfile`.
