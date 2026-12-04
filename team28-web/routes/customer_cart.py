"""
Spec 3.5: customer account, cart and checkout.

Pages: the customer home (/customer: what delivers to the active address), addresses, cards,
cart, checkout and the order-placed page, plus two pages of the customer menu that read only:
Insights (/customer/insights, spending from the order history) and Account (/customer/account).
Every change calls the Milestone 2 procedure the spec names under "Uses". This module
only checks the input format, makes sure every ID belongs to the signed-in customer (the cart
procedures don't check that themselves) and turns each return code into a message.

Other sections add products to the cart through POST /customer/cart/add; the form for it is
templates/customer_cart/_add_to_cart.html.
"""
import calendar
import re
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import pop_flash, require_role, set_flash
from db import call_proc, query_all, query_one, query_scalar
from errors import get_error_message

router = APIRouter(prefix="/customer", tags=["Customer Account & Cart"])
require_customer = require_role("Customer")

# Section 3.6 pages linked from these pages (paths agreed in AGENTS.md, "Cross-section links").
LINKS = {
    "browse": "/customer/browse",
    "orders": "/customer/browse/orders",
    "favorites": "/customer/browse/favorites",
}

PAYMENT_METHODS = ("Cash", "Card", "Wallet")
ACCOUNT_MISSING = "We couldn't find your customer account. Log out, sign in again and retry."
ADDRESS_GONE = "That address isn't in your address book anymore. Reload the page and try again."
NO_CART = "You don't have a cart for your active address yet. Start a cart first."

# Create_Cart's codes; also used when adding a product starts a cart.
CREATE_CART_MESSAGES = {
    -1: "You don't have an active address yet. Add an address first, then start a cart.",
    -2: "You already have a cart for your active address. Keep adding products to it.",
    -3: "Your account is blacklisted, so you can't start a cart. Contact support.",
}


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------

def _render(request: Request, page: str, user: dict, flash: dict | None = None, **context):
    """Render customer_cart/<page>. A failed form passes its error as `flash` and re-renders."""
    pending = pop_flash(request)
    context.update(
        request=request,
        user=user,
        flash=flash or pending,
        links=LINKS,
        cart_units=_cart_units(user["user_id"]),
    )
    return request.app.state.templates.TemplateResponse(request, f"customer_cart/{page}", context)


def _error(message: str) -> dict:
    return {"message": message, "category": "error"}


def _redirect(request: Request, url: str, message: str, category: str = "success"):
    set_flash(request, message, category)
    return RedirectResponse(url=url, status_code=303)


def _text(value: str | None) -> str | None:
    """A trimmed form value, or None when it was left empty."""
    value = (value or "").strip()
    return value or None


def _to_int(value: str | None) -> int | None:
    """A whole number that fits the database's INT, or None (a bigger one would overflow there)."""
    try:
        number = int((value or "").strip())
    except ValueError:
        return None
    return number if -2_147_483_648 <= number <= 2_147_483_647 else None


def _month_end(value: str | None) -> date | None:
    """'YYYY-MM' from a month picker -> the last day of that month (cards expire at month end)."""
    try:
        year, month = (int(part) for part in (value or "").strip().split("-"))
        return date(year, month, calendar.monthrange(year, month)[1])
    except ValueError:
        return None


def _safe_next(url: str | None, default: str) -> str:
    """Only send the user back to one of our customer pages, never to another site."""
    url = (url or "").strip()
    if url.startswith("/customer") and "//" not in url and "\\" not in url:
        return url
    return default


def _egp(amount) -> str:
    return f"{amount or 0:,.2f} EGP"


def _hours(opening, closing) -> str:
    if opening == closing:
        return "open 24 hours"
    return f"open {opening:%H:%M} to {closing:%H:%M}"


def _profile(customer_id: int) -> dict | None:
    return query_one("SELECT * FROM dbo.h_CustomerProfile(?)", (customer_id,))


def _cart_id(customer_id: int) -> int | None:
    """The Active cart of the active address (cart IDs never come from the browser)."""
    return query_scalar("SELECT dbo.h_MyActiveCart(?)", (customer_id,))


def _cart_units(customer_id: int) -> int:
    cart_id = _cart_id(customer_id)
    if cart_id is None:
        return 0
    return sum(row["quantity"] for row in query_all("SELECT quantity FROM dbo.h_CartItems(?)", (cart_id,)))


def _load_cart(customer_id: int) -> dict | None:
    """The active cart: its items grouped by business, with the totals the database gives."""
    cart_id = _cart_id(customer_id)
    if cart_id is None:
        return None
    items = query_all("SELECT * FROM dbo.h_CartItems(?) ORDER BY product_name", (cart_id,))
    groups = query_all("SELECT * FROM dbo.h28_CartBreakdown(?) ORDER BY business_name", (cart_id,))
    for group in groups:
        group["items"] = [item for item in items if item["business_id"] == group["business_id"]]
    return {
        "cart_id": cart_id,
        "groups": groups,
        "units": sum(item["quantity"] for item in items),
        "subtotal": sum((group["items_subtotal"] for group in groups), Decimal("0")),
        "fees": sum((group["delivery_fee"] for group in groups), Decimal("0")),
    }


def _cart_issues(cart: dict | None, profile: dict | None) -> list[dict]:
    """What Checkout_Cart would refuse, read from the cart breakdown, in the order it checks.

    Each issue is {"kind": "unavailable" | "zone" | "closed", "message": ...}. The pages show
    them as warnings; the procedure still decides.
    """
    if not cart:
        return []
    zone = profile["active_zone"] if profile else "your zone"
    issues = []
    for group in cart["groups"]:
        name = group["business_name"]
        if group["business_status"] != "Active":
            issues.append({"kind": "unavailable", "message":
                f"{name} isn't taking orders right now. Remove its items from your cart to check out."})
            continue
        unavailable = [item["product_name"] for item in group["items"] if not item["is_available"]]
        if unavailable:
            verb = "is" if len(unavailable) == 1 else "are"
            issues.append({"kind": "unavailable", "message":
                f"{', '.join(unavailable)} from {name} {verb} no longer available. Remove "
                f"{'it' if len(unavailable) == 1 else 'them'} from your cart to check out."})
    for group in cart["groups"]:
        if not group["delivers_here"]:
            issues.append({"kind": "zone", "message":
                f"{group['business_name']} is in {group['business_zone']} and doesn't deliver to your "
                f"active address in {zone}. Remove its items or change your active address."})
    for group in cart["groups"]:
        if not group["is_open_now"]:
            issues.append({"kind": "closed", "message":
                f"{group['business_name']} is closed right now "
                f"({_hours(group['opening_hour'], group['closing_hour'])}). "
                "Check out while it's open, or remove its items."})
    return issues


# ---------------------------------------------------------------------------------------------
# 3.5.a Home
# ---------------------------------------------------------------------------------------------

def _greeting() -> str:
    hour = datetime.now().hour
    return "Good morning" if 5 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 else "Good evening"


@router.get("")
def customer_home(request: Request, user: dict = Depends(require_customer)):
    """The customer's first page: what delivers to the active address, like a delivery app's
    home. Businesses in the active zone, dishes picked for the customer (Recommended_Products),
    deals and best sellers from those businesses, orders on their way, and usable vouchers.
    Everything comes from given objects; Python only combines their rows by ID (rule 2)."""
    customer_id = user["user_id"]
    profile = _profile(customer_id)
    has_address = bool(profile and profile["active_address_id"])
    orders = query_all("SELECT * FROM dbo.My_Order_History(?) ORDER BY order_date DESC", (customer_id,))
    page = {
        "profile": profile,
        "has_address": has_address,
        "greeting": _greeting(),
        "cart": _load_cart(customer_id),
        "vouchers": query_all("SELECT * FROM dbo.h_MyVouchers(?) ORDER BY expiry_date", (customer_id,)),
        "live_orders": [o for o in orders if o["status"] in ("Placed", "In Progress")][:2],
        "categories": query_all("SELECT * FROM dbo.h28_ProductCategories ORDER BY business_count DESC, category"),
        "zones": _zones(),
        "nearby": [], "picked": [], "deals": [], "best_sellers": [], "fee": None, "favorite_ids": set(),
    }
    if not has_address:
        return _render(request, "home.html", user, **page)

    page["fee"] = next((z["delivery_fee"] for z in page["zones"] if z["zone_id"] == profile["active_zone_id"]), None)
    ratings = {r["business_id"]: r for r in query_all("SELECT * FROM dbo.BusinessRatingsSummary")}
    nearby = query_all("SELECT * FROM dbo.h28_ActiveBusinessCards WHERE zone_name = ? ORDER BY business_name",
                       (profile["active_zone"],))
    for business in nearby:
        rating = ratings.get(business["business_id"], {})
        business.update(avg_rating=rating.get("avg_rating"), ratings_count=rating.get("ratings_count") or 0)
    # Open ones first, then the best rated.
    nearby.sort(key=lambda b: (not b["is_open_now"], b["avg_rating"] is None, -(b["avg_rating"] or 0)))
    page["nearby"] = nearby
    page["favorite_ids"] = {r["business_id"] for r in
                            query_all("SELECT business_id FROM dbo.h28_MyFavoriteBusinesses(?)", (customer_id,))}

    # The available products of the businesses that deliver here, by product_id.
    products = {}
    for business in nearby:
        for product in query_all("SELECT * FROM dbo.h_BusinessProducts(?)", (business["business_id"],)):
            products[product["product_id"]] = {**product, "business_id": business["business_id"],
                                               "business_name": business["business_name"]}
    page["deals"] = sorted((p for p in products.values() if p["discount_amount"]),
                           key=lambda p: -p["discount_amount"])[:8]
    page["best_sellers"] = [{**products[row["product_id"]], "units_sold": row["units_sold"]}
                            for row in query_all("SELECT * FROM dbo.TopSellingProducts ORDER BY units_sold DESC")
                            if row["product_id"] in products][:8]
    # Recommended_Products keeps its own order (best first); only products we can show and add.
    page["picked"] = [products[row["product_id"]]
                      for row in query_all("SELECT * FROM dbo.Recommended_Products(?)", (customer_id,))
                      if row["product_id"] in products]
    return _render(request, "home.html", user, **page)


# ---------------------------------------------------------------------------------------------
# Insights and account (extra pages of the customer menu; no spec requirement of their own)
# ---------------------------------------------------------------------------------------------

@router.get("/insights")
def customer_insights(request: Request, user: dict = Depends(require_customer)):
    """Where my money goes: totals, months, businesses and payment methods, added up from
    My_Order_History and h_OrderSubOrders (the order history the spec gives in 3.6.c)."""
    customer_id = user["user_id"]
    orders = query_all("SELECT * FROM dbo.My_Order_History(?) ORDER BY order_date", (customer_id,))
    kept = [o for o in orders if o["status"] != "Cancelled"]
    zero = Decimal("0")

    # Money actually paid: each order's total minus what was refunded on it.
    paid = sum((o["total_amount"] - (o["refunded_amount"] or zero) for o in orders), zero)
    saved = sum((o["discount_amount"] or zero for o in kept), zero)
    refunded = sum((o["refunded_amount"] or zero for o in orders if o["payment_method"] in ("Card", "Wallet")), zero)

    # By month: the last six months that end with the newest order's month.
    months = []
    if orders:
        last = orders[-1]["order_date"]
        year, month = last.year, last.month
        for _ in range(6):
            months.insert(0, (year, month))
            year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    by_month = [{
        "label": date(y, m, 1).strftime("%b"),
        "full": date(y, m, 1).strftime("%B %Y"),
        "amount": sum((o["total_amount"] - (o["refunded_amount"] or zero)
                       for o in orders if (o["order_date"].year, o["order_date"].month) == (y, m)), zero),
        "orders": sum(1 for o in kept if (o["order_date"].year, o["order_date"].month) == (y, m)),
    } for y, m in months]

    # By business: the parts that weren't cancelled (items and that part's delivery fee).
    businesses: dict[int, dict] = {}
    fees = zero
    for order in kept:
        for part in query_all("SELECT * FROM dbo.h_OrderSubOrders(?)", (order["order_id"],)):
            if part["status"] == "Cancelled":
                continue
            entry = businesses.setdefault(part["business_id"], {
                "business_id": part["business_id"], "business_name": part["business_name"],
                "amount": zero, "parts": 0})
            entry["amount"] += part["total_price"]
            entry["parts"] += 1
            fees += part["delivery_fee"] or zero
    by_business = sorted(businesses.values(), key=lambda b: -b["amount"])

    by_method = {}
    for order in kept:
        by_method[order["payment_method"]] = by_method.get(order["payment_method"], zero) + order["total_amount"]
    by_status = {}
    for order in orders:
        by_status[order["status"]] = by_status.get(order["status"], 0) + 1

    return _render(
        request, "insights.html", user,
        orders=orders, order_count=len(kept), paid=paid, saved=saved, refunded=refunded, fees=fees,
        average=(sum((o["total_amount"] for o in kept), zero) / len(kept)) if kept else zero,
        by_month=by_month, by_business=by_business, by_method=by_method, by_status=by_status,
    )


@router.get("/account")
def customer_account(request: Request, user: dict = Depends(require_customer)):
    """My account at a glance: wallet, vouchers, addresses and cards, with links to manage them."""
    customer_id = user["user_id"]
    orders = query_all("SELECT order_id, status FROM dbo.My_Order_History(?)", (customer_id,))
    return _render(
        request, "account.html", user,
        profile=_profile(customer_id),
        vouchers=query_all("SELECT * FROM dbo.h_MyVouchers(?) ORDER BY expiry_date", (customer_id,)),
        addresses=query_all("SELECT * FROM dbo.h_MyAddresses(?) ORDER BY is_active DESC, address_id", (customer_id,)),
        cards=query_all("SELECT * FROM dbo.h_MyCards(?) ORDER BY expiration_date", (customer_id,)),
        order_count=len(orders),
        favorite_count=len(query_all("SELECT product_id FROM dbo.My_Favorites(?)", (customer_id,)))
        + len(query_all("SELECT business_id FROM dbo.h28_MyFavoriteBusinesses(?)", (customer_id,))),
    )


# ---------------------------------------------------------------------------------------------
# 3.5.b Addresses
# ---------------------------------------------------------------------------------------------

def _zones() -> list[dict]:
    return query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name")


def _my_address(customer_id: int, address_id: int | None) -> dict | None:
    if address_id is None:
        return None
    return query_one("SELECT * FROM dbo.h_MyAddresses(?) WHERE address_id = ?", (customer_id, address_id))


def _addresses_page(request: Request, user: dict, flash: dict | None = None, form: dict | None = None):
    addresses = query_all(
        "SELECT * FROM dbo.h_MyAddresses(?) ORDER BY is_active DESC, address_id", (user["user_id"],)
    )
    return _render(request, "addresses.html", user, flash, tab="addresses",
                   addresses=addresses, zones=_zones(), form=form or {})


def _check_address_form(description: str, zone_id: str) -> tuple[str | None, int | None, str | None]:
    """(description, zone_id, error message): the format checks of the add and edit forms."""
    text, zone = _text(description), _to_int(zone_id)
    if text is None or zone is None:
        return text, zone, "Enter a description of the address and choose its zone."
    if len(text) > 150:
        return text, zone, "Keep the description to 150 characters or fewer."
    return text, zone, None


def _zone_name(zone_id: int) -> str:
    return next((z["zone_name"] for z in _zones() if z["zone_id"] == zone_id), "its zone")


@router.get("/addresses")
def addresses_page(request: Request, user: dict = Depends(require_customer)):
    return _addresses_page(request, user)


@router.post("/addresses/add")
def add_address(request: Request, description: str = Form(""), zone_id: str = Form(""),
                user: dict = Depends(require_customer)):
    form = {"id": "add", "description": description, "zone_id": zone_id}
    text, zone, problem = _check_address_form(description, zone_id)
    if problem:
        return _addresses_page(request, user, _error(problem), form)

    rc = call_proc("Add_Customer_Address", (user["user_id"], text, zone))
    if rc == 0:
        return _redirect(request, "/customer/addresses",
                         f'Added "{text}" in {_zone_name(zone)}. It is now your active address, '
                         "so your cart and searches use it.")
    message = get_error_message(rc, {
        -1: "Enter a description of the address and choose its zone from the list.",
        -3: ACCOUNT_MISSING,
    })
    return _addresses_page(request, user, _error(message), form)


@router.post("/addresses/update")
def update_address(request: Request, address_id: str = Form(""), description: str = Form(""),
                   zone_id: str = Form(""), user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    address = _my_address(customer_id, _to_int(address_id))
    if address is None:
        return _redirect(request, "/customer/addresses", ADDRESS_GONE, "error")

    form = {"id": address["address_id"], "description": description, "zone_id": zone_id}
    text, zone, problem = _check_address_form(description, zone_id)
    if problem:
        return _addresses_page(request, user, _error(problem), form)

    rc = call_proc("Update_Delete_Customer_Address",
                   (customer_id, address["address_id"], text, zone, "Update"))
    if rc == 0:
        return _redirect(request, "/customer/addresses", f'Saved "{text}" ({_zone_name(zone)}).')
    message = get_error_message(rc, {
        -1: "Enter a description of the address and choose its zone from the list.",
        -3: ADDRESS_GONE,
        -4: f'"{address["description"]}" has an order on its way, so it can\'t be changed now. '
            "Edit it after that order is delivered or cancelled.",
    })
    return _addresses_page(request, user, _error(message), form)


@router.post("/addresses/delete")
def delete_address(request: Request, address_id: str = Form(""), user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    address = _my_address(customer_id, _to_int(address_id))
    if address is None:
        return _redirect(request, "/customer/addresses", ADDRESS_GONE, "error")

    rc = call_proc("Update_Delete_Customer_Address",
                   (customer_id, address["address_id"], None, None, "Delete"))
    if rc == 0:
        message = f'Deleted "{address["description"]}".'
        if address["is_active"]:
            profile = _profile(customer_id)
            if profile and profile["active_address"]:
                message += f' "{profile["active_address"]}" is now your active address.'
            else:
                message += " Add an address to keep shopping."
        return _redirect(request, "/customer/addresses", message)
    message = get_error_message(rc, {
        -1: ADDRESS_GONE,
        -3: ADDRESS_GONE,
        # -4: the procedure refuses once any cart exists for the address (any status, even empty),
        # and no procedure removes carts. The Cart page shows only the active address's cart,
        # so say where to find it.
        -4: f'"{address["description"]}" can\'t be deleted because it has a cart, and an address '
            "that has a cart (even an empty one, or one already ordered) is kept for your orders. "
            f'To see that cart, choose "Deliver here" on "{address["description"]}". '
            "You can edit the address instead.",
    })
    return _redirect(request, "/customer/addresses", message, "error")


@router.post("/addresses/activate")
def activate_address(request: Request, address_id: str = Form(""), next_url: str = Form(""),
                     user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    back = _safe_next(next_url, "/customer/addresses")
    address = _my_address(customer_id, _to_int(address_id))
    if address is None:
        return _redirect(request, back, ADDRESS_GONE, "error")

    rc = call_proc("Change_Active_Address", (customer_id, address["address_id"]))
    if rc == 0:
        return _redirect(request, back,
                         f'"{address["description"]}" ({address["zone_name"]}) is now your active address. '
                         "Your cart and searches now use it.")
    return _redirect(request, back, get_error_message(rc, {-3: ADDRESS_GONE}), "error")


# ---------------------------------------------------------------------------------------------
# 3.5.c Cards
# ---------------------------------------------------------------------------------------------

def _cards_page(request: Request, user: dict, flash: dict | None = None, form: dict | None = None):
    today = date.today()
    cards = query_all("SELECT * FROM dbo.h_MyCards(?) ORDER BY expiration_date DESC", (user["user_id"],))
    return _render(request, "cards.html", user, flash, tab="cards", cards=cards, today=today,
                   min_month=today.strftime("%Y-%m"), form=form or {})


@router.get("/cards")
def cards_page(request: Request, user: dict = Depends(require_customer)):
    return _cards_page(request, user)


@router.post("/cards/add")
def add_card(request: Request, card_no: str = Form(""), card_holder_name: str = Form(""),
             expiry_month: str = Form(""), user: dict = Depends(require_customer)):
    # The card number is never sent back to the page, not even after an error (3.5.c).
    form = {"card_holder_name": card_holder_name, "expiry_month": expiry_month}
    digits = re.sub(r"[\s-]", "", card_no or "")
    holder = _text(card_holder_name)
    expiry = _month_end(expiry_month)
    if not re.fullmatch(r"[0-9]{16}", digits):
        return _cards_page(request, user, _error("Enter the 16 digits of the card number."), form)
    if holder is None:
        return _cards_page(request, user, _error("Enter the name printed on the card."), form)
    if len(holder) > 100:
        return _cards_page(request, user, _error("Keep the card holder's name to 100 characters or fewer."), form)
    if expiry is None:
        return _cards_page(request, user, _error("Choose the month the card expires."), form)

    rc = call_proc("Add_Card", (user["user_id"], digits, holder, expiry))
    if rc == 0:
        return _redirect(request, "/customer/cards",
                         f"Saved the card ending in {digits[-4:]}. You can pay with it at checkout.")
    message = get_error_message(rc, {
        -1: f"This card expired at the end of {expiry:%m/%Y}. Add a card that is still valid.",
        -2: f"The card ending in {digits[-4:]} is already saved.",
        -3: ACCOUNT_MISSING,
    })
    return _cards_page(request, user, _error(message), form)


# ---------------------------------------------------------------------------------------------
# 3.5.d Cart
# ---------------------------------------------------------------------------------------------

@router.get("/cart")
def cart_page(request: Request, user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    profile = _profile(customer_id)
    cart = _load_cart(customer_id)
    return _render(request, "cart.html", user, tab="cart", profile=profile, cart=cart,
                   issues=_cart_issues(cart, profile))


@router.post("/cart/create")
def create_cart(request: Request, user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    rc = call_proc("Create_Cart", (customer_id,))
    if rc == 0:
        profile = _profile(customer_id)
        return _redirect(request, "/customer/cart",
                         f'Your cart for "{profile["active_address"]}" is ready. '
                         f"Browse businesses in {profile['active_zone']} and add products to it.")
    return _redirect(request, "/customer/cart", get_error_message(rc, CREATE_CART_MESSAGES), "error")


@router.post("/cart/add")
def add_to_cart(request: Request, product_id: str = Form(""), quantity: str = Form("1"),
                notes: str = Form(""), next_url: str = Form(""), user: dict = Depends(require_customer)):
    """Add a product to the active cart, starting the cart first when there is none."""
    customer_id = user["user_id"]
    back = _safe_next(next_url, "/customer/cart")
    pid = _to_int(product_id)
    product = query_one("SELECT * FROM dbo.h28_ProductInfo(?)", (pid,)) if pid is not None else None
    if product is None:
        return _redirect(request, back, "That product no longer exists. Choose another one.", "error")
    qty = _to_int(quantity)
    if qty is None or qty < 1:
        return _redirect(request, back, "Enter a quantity of 1 or more.", "error")
    note = _text(notes)
    if note is not None and len(note) > 255:
        return _redirect(request, back, "Keep the note to 255 characters or fewer.", "error")

    cart_id, started = _cart_id(customer_id), False
    if cart_id is None:
        rc = call_proc("Create_Cart", (customer_id,))
        if rc != 0:
            return _redirect(request, back, get_error_message(rc, CREATE_CART_MESSAGES), "error")
        cart_id, started = _cart_id(customer_id), True

    name, business = product["product_name"], product["business_name"]
    in_cart = query_one("SELECT quantity FROM dbo.h_CartItems(?) WHERE product_id = ?", (cart_id, pid))
    rc = call_proc("Add_To_Cart", (cart_id, pid, qty, note))
    if rc == 0:
        message = f"Added {qty} × {name} from {business} to your cart."
        if started:
            message += " A new cart was started for your active address."
        return _redirect(request, back, message)

    zone = (_profile(customer_id) or {}).get("active_zone") or "your zone"
    message = get_error_message(rc, {
        -1: "Enter a quantity of 1 or more.",
        -4: f"{name} can't be ordered right now: it's unavailable or {business} isn't taking orders. "
            "Choose another product.",
        -5: f"{business} is in {product['business_zone']} and doesn't deliver to your active address "
            f"in {zone}. Change your active address or choose a business in {zone}.",
        -6: (f"You can order at most 10 of one product, and your cart already has "
             f"{in_cart['quantity']} × {name}. Lower the quantity." if in_cart else
             "You can order at most 10 of one product. Lower the quantity."),
    })
    return _redirect(request, back, message, "error")


@router.post("/cart/remove")
def remove_from_cart(request: Request, product_id: str = Form(""), user: dict = Depends(require_customer)):
    cart_id = _cart_id(user["user_id"])
    if cart_id is None:
        return _redirect(request, "/customer/cart", NO_CART, "error")
    pid = _to_int(product_id)
    item = query_one("SELECT product_name FROM dbo.h_CartItems(?) WHERE product_id = ?", (cart_id, pid))
    if item is None:
        return _redirect(request, "/customer/cart", "That product isn't in your cart anymore.", "error")

    rc = call_proc("Remove_From_Cart", (cart_id, pid))
    if rc == 0:
        return _redirect(request, "/customer/cart", f"Removed {item['product_name']} from your cart.")
    message = get_error_message(rc, {
        -1: "That product isn't in your cart anymore.",
        -4: "This cart can't be changed anymore. Reload the page to see your current cart.",
    })
    return _redirect(request, "/customer/cart", message, "error")


# ---------------------------------------------------------------------------------------------
# 3.5.e Checkout
# ---------------------------------------------------------------------------------------------

def _checkout_data(customer_id: int, voucher_id: int | None) -> dict:
    """Everything the checkout page shows: how the total is built, vouchers, cards, warnings."""
    profile = _profile(customer_id)
    cart = _load_cart(customer_id)
    vouchers = query_all("SELECT * FROM dbo.h_MyVouchers(?) ORDER BY expiry_date", (customer_id,))
    voucher = next((v for v in vouchers if v["voucher_id"] == voucher_id), None)
    discount = Decimal("0")
    if cart and voucher:
        discount = query_scalar("SELECT dbo.Calculate_Voucher_Discount(?, ?)",
                                (voucher["voucher_id"], cart["subtotal"]))
    return {
        "profile": profile,
        "cart": cart,
        "vouchers": vouchers,
        "voucher": voucher,
        "discount": discount,
        "total": (cart["subtotal"] + cart["fees"] - discount) if cart else Decimal("0"),
        "cards": query_all("SELECT * FROM dbo.h_MyCards(?) ORDER BY expiration_date DESC", (customer_id,)),
        "issues": _cart_issues(cart, profile),
    }


def _checkout_page(request: Request, user: dict, data: dict, flash: dict | None = None,
                   method: str = "Cash", card_id: int | None = None):
    return _render(request, "checkout.html", user, flash, tab="cart", method=method,
                   card_id=card_id, today=date.today(), **data)


def _checkout_error(rc: int, data: dict, method: str, card: dict | None) -> str:
    """Name the actual reason behind Checkout_Cart's code, using what the page already knows."""
    zone = data["profile"]["active_zone"] if data["profile"] else "your zone"
    voucher = data["voucher"]

    def first_issue(*kinds):
        return next((i["message"] for i in data["issues"] if i["kind"] in kinds), None)

    if rc == -4:
        return (first_issue("unavailable", "closed")
                or (voucher and f"The voucher {voucher['promo_code']} was already used. "
                                "Choose another voucher or none.")
                or "Your cart changed since you opened this page. Check it and try again.")
    if rc == -5:
        return first_issue("zone") or (f"A business in your cart doesn't deliver to {zone}. "
                                       "Remove its items or change your active address.")
    if rc == -7:
        if method == "Wallet":
            balance = data["profile"]["wallet_balance"] if data["profile"] else 0
            return (f"Your wallet balance ({_egp(balance)}) is less than the total "
                    f"({_egp(data['total'])}). Choose Cash or Card.")
        last4 = card["last_four_digits"] if card else "?"
        return (f"The card ending in {last4} has expired. Choose another card, "
                "or pay with Cash or Wallet.")
    return get_error_message(rc, {
        -1: (f"The voucher {voucher['promo_code']} has expired. Choose another voucher or none."
             if voucher else "Your cart couldn't be found. Reload the page and try again."),
        -3: "Your account is blacklisted, so you cannot check out. Contact support.",
        -8: f"No rider is available in {zone} right now. Try again in a few minutes.",
        -9: "Your cart is empty. Add products before checking out.",
    })


@router.get("/checkout")
def checkout_page(request: Request, voucher_id: str = "", payment_method: str = "Cash",
                  card_id: str = "", user: dict = Depends(require_customer)):
    """The preview; changing the voucher reloads it with the new discount (a GET, not an order)."""
    method = payment_method if payment_method in PAYMENT_METHODS else "Cash"
    data = _checkout_data(user["user_id"], _to_int(voucher_id))
    return _checkout_page(request, user, data, method=method, card_id=_to_int(card_id))


@router.post("/checkout")
def checkout(request: Request, voucher_id: str = Form(""), payment_method: str = Form(""),
             card_id: str = Form(""), user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    vid, cid = _to_int(voucher_id), _to_int(card_id)
    method = payment_method if payment_method in PAYMENT_METHODS else "Cash"
    data = _checkout_data(customer_id, vid)

    def retry(message: str):
        return _checkout_page(request, user, data, _error(message), method, cid)

    if payment_method not in PAYMENT_METHODS:
        return retry("Choose how you want to pay: Cash, Card or Wallet.")
    if data["cart"] is None:
        return _redirect(request, "/customer/cart", NO_CART, "error")
    if vid is not None and data["voucher"] is None:
        return retry("That voucher can't be used anymore. Choose another voucher or none.")
    card = None
    if method == "Card":
        card = next((c for c in data["cards"] if c["card_id"] == cid), None)
        if card is None:
            return retry("Choose one of your saved cards, or add a card on the Cards page first.")

    rc = call_proc("Checkout_Cart", (data["cart"]["cart_id"], vid, method, card["card_id"] if card else None))
    if rc != 0:
        return retry(_checkout_error(rc, data, method, card))

    # Checkout_Cart doesn't return the new order's ID: it is my newest order.
    order = query_one("SELECT TOP 1 order_id, total_amount FROM dbo.My_Order_History(?) "
                      "ORDER BY order_id DESC", (customer_id,))
    paid = {
        "Cash": f"Pay {_egp(order['total_amount'])} in cash when it arrives.",
        "Card": f"{_egp(order['total_amount'])} was charged to your card ending in "
                f"{card['last_four_digits'] if card else ''}.",
        "Wallet": f"{_egp(order['total_amount'])} was paid from your wallet.",
    }[method]
    return _redirect(request, f"/customer/checkout/placed/{order['order_id']}",
                     f"Order #{order['order_id']} is placed. {paid}")


@router.get("/checkout/placed/{order_id}")
def order_placed(request: Request, order_id: str, user: dict = Depends(require_customer)):
    customer_id = user["user_id"]
    oid = _to_int(order_id)
    order = query_one("SELECT * FROM dbo.My_Order_History(?) WHERE order_id = ?", (customer_id, oid))
    if order is None:
        return _redirect(request, "/customer", "We couldn't find that order.", "error")
    parts = query_all("SELECT * FROM dbo.h_OrderSubOrders(?) ORDER BY business_name", (oid,))
    return _render(request, "placed.html", user, tab="cart", order=order, parts=parts,
                   profile=_profile(customer_id))
