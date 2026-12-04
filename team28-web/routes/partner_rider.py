"""
Spec 3.4: partner and rider component.

Partner pages: my business (/partner), my products (/partner/products) and my performance
(/partner/performance). Rider pages: home with availability (/rider), my active deliveries
(/rider/deliveries) and my performance (/rider/performance). Partner and rider sign-up and login
live in routes/auth.py.

Every change calls the Milestone 2 procedure the spec names under "Uses". This module only checks
the input format, makes sure every ID belongs to the signed-in partner or rider (several
procedures don't check that themselves) and turns each return code into a message.
"""
import re
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import pop_flash, require_role, set_flash
from db import call_proc, query_all, query_one
from errors import get_error_message

router = APIRouter(tags=["Partner & Rider"])
require_partner = require_role("Partner")
require_rider = require_role("Rider")

BUSINESS_TYPES = ("Restaurant", "Pharmacy")
PARTNER_MISSING = "We couldn't find your partner account. Log out, sign in again and retry."
RIDER_MISSING = "We couldn't find your rider account. Log out, sign in again and retry."
NO_BUSINESS = "Register your business first. Your products, sales and feedback belong to it."
PRODUCT_GONE = "That product isn't in your catalog anymore. Reload the page and try again."
DELIVERY_GONE = ("That delivery isn't in your active list anymore. It may have been cancelled. "
                 "Reload the page to see your current deliveries.")


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------

def _render(request: Request, page: str, user: dict, flash: dict | None = None, **context):
    """Render partner_rider/<page>. A failed form passes its error as `flash` and re-renders."""
    pending = pop_flash(request)
    context.update(request=request, user=user, flash=flash or pending)
    return request.app.state.templates.TemplateResponse(request, f"partner_rider/{page}", context)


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


def _money(value: str | None) -> Decimal | None:
    """An amount like 12 or 12.50 (at most 2 decimals), or None when it isn't one."""
    text = (value or "").strip()
    if not re.fullmatch(r"[0-9]{1,8}(\.[0-9]{1,2})?", text):
        return None
    return Decimal(text)


def _hhmm(value: str | None) -> str | None:
    """'HH:MM' from a time input, or None when it isn't a valid time."""
    text = (value or "").strip()
    return text if re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", text) else None


def _phone_ok(phone: str) -> bool:
    return re.fullmatch(r"[0-9]{11}", phone) is not None


def _egp(amount) -> str:
    return f"{amount or 0:,.2f} EGP"


def _date_range(from_text: str, to_text: str) -> tuple[date, date, str | None]:
    """The range a report page asks for. The default runs from the start of the year to today,
    so it covers the seed's September orders. Returns (from, to, problem message or None)."""
    today = date.today()
    default = (date(today.year, 1, 1), today)
    if not (from_text.strip() or to_text.strip()):
        return default[0], default[1], None
    try:
        start = date.fromisoformat(from_text.strip()) if from_text.strip() else default[0]
        end = date.fromisoformat(to_text.strip()) if to_text.strip() else default[1]
    except ValueError:
        return default[0], default[1], "Choose valid dates. Showing the default range instead."
    if start > end:
        return default[0], default[1], ("The start date must be on or before the end date. "
                                        "Showing the default range instead.")
    return start, end, None


def _star_rows(row: dict | None, total: int) -> list[dict]:
    """The five star counts of a feedback or rating summary, with a bar width for each."""
    if not row or not total:
        return []
    keys = ((5, "five_star"), (4, "four_star"), (3, "three_star"), (2, "two_star"), (1, "one_star"))
    return [{"stars": n, "count": row[key], "pct": int(row[key] * 100 / total)} for n, key in keys]


def _clock(value) -> str:
    return value.strftime("%H:%M") if value else ""


# ---------------------------------------------------------------------------------------------
# 3.4.b My business
# ---------------------------------------------------------------------------------------------

def _my_business(partner_id: int) -> dict | None:
    """The partner's own business (business IDs never come from the browser)."""
    return query_one("SELECT * FROM dbo.h_MyBusiness(?)", (partner_id,))


def _prefill(business: dict | None) -> dict:
    """The register form filled with a Rejected business's old data, so the partner can fix it."""
    if not business:
        return {}
    return {
        "name": business["business_name"],
        "description": business["description"] or "",
        "link_website": business["link_website"] or "",
        "zone_id": business["zone_id"],
        "opening_hour": _clock(business["opening_hour"]),
        "closing_hour": _clock(business["closing_hour"]),
        "expected_delivery_time": business["expected_delivery_time"],
        "phone": "",
        "business_type": business["business_type"],
        "cuisine_type": business["cuisine_type"] or "",
        "food_category": business["food_category"] or "",
        "pharmacy_type": business["pharmacy_type"] or "",
    }


def _home_page(request: Request, user: dict, business: dict | None, flash: dict | None = None,
               reg: dict | None = None, upd: dict | None = None):
    phones = []
    if business:
        phones = query_all("SELECT phone FROM dbo.h_BusinessPhones(?) ORDER BY phone",
                           (business["business_id"],))
        if reg is None and business["status"] == "Rejected":
            reg = _prefill(business)
        if upd is None:
            upd = {"opening_hour": _clock(business["opening_hour"]),
                   "closing_hour": _clock(business["closing_hour"]),
                   "link_website": business["link_website"] or "", "phone": ""}
    zones = query_all("SELECT zone_id, zone_name FROM dbo.h_ZoneList ORDER BY zone_name")
    return _render(request, "partner_home.html", user, flash, tab="business", business=business,
                   phones=phones, zones=zones, reg=reg or {}, upd=upd or {})


def _check_business_form(form: dict) -> tuple[dict | None, str | None]:
    """Format checks of the register form -> (clean values, error message)."""
    name = _text(form["name"])
    if name is None or len(name) > 100:
        return None, "Enter the business name (100 characters or fewer)."
    description, website = _text(form["description"]), _text(form["link_website"])
    if description and len(description) > 255:
        return None, "Keep the description to 255 characters or fewer."
    if website and len(website) > 255:
        return None, "Keep the website address to 255 characters or fewer."
    zone = _to_int(form["zone_id"])
    if zone is None:
        return None, "Choose the zone your business is in."
    opening, closing = _hhmm(form["opening_hour"]), _hhmm(form["closing_hour"])
    if opening is None or closing is None:
        return None, "Enter the opening and closing hours, for example 09:00 and 23:00."
    minutes = _to_int(form["expected_delivery_time"])
    if minutes is None or not 1 <= minutes <= 99999:
        return None, "Enter the expected delivery time as whole minutes, 1 or more."
    phone = _text(form["phone"])
    if phone and not _phone_ok(phone):
        return None, "The phone number must be exactly 11 digits."
    business_type = form["business_type"]
    if business_type not in BUSINESS_TYPES:
        return None, "Choose whether your business is a Restaurant or a Pharmacy."

    cuisine = category = pharmacy = None
    if business_type == "Restaurant":
        cuisine, category = _text(form["cuisine_type"]), _text(form["food_category"])
        if cuisine is None or category is None:
            return None, "A restaurant needs a cuisine type (for example Egyptian) and a food category (for example Grills)."
        if len(cuisine) > 50 or len(category) > 50:
            return None, "Keep the cuisine type and the food category to 50 characters or fewer."
    else:
        pharmacy = _text(form["pharmacy_type"])
        if pharmacy is None:
            return None, "A pharmacy needs a pharmacy type (for example Retail, Hospital or Online)."
        if len(pharmacy) > 50:
            return None, "Keep the pharmacy type to 50 characters or fewer."

    return {"name": name, "description": description, "website": website, "zone": zone,
            "opening": opening, "closing": closing, "minutes": minutes, "phone": phone,
            "type": business_type, "cuisine": cuisine, "category": category,
            "pharmacy": pharmacy}, None


@router.get("/partner")
def partner_home(request: Request, user: dict = Depends(require_partner)):
    return _home_page(request, user, _my_business(user["user_id"]))


@router.post("/partner/business/register")
def register_business(
    request: Request,
    name: str = Form(""), description: str = Form(""), link_website: str = Form(""),
    zone_id: str = Form(""), opening_hour: str = Form(""), closing_hour: str = Form(""),
    expected_delivery_time: str = Form(""), phone: str = Form(""), business_type: str = Form(""),
    cuisine_type: str = Form(""), food_category: str = Form(""), pharmacy_type: str = Form(""),
    user: dict = Depends(require_partner),
):
    partner_id = user["user_id"]
    existing = _my_business(partner_id)
    form = {"name": name, "description": description, "link_website": link_website,
            "zone_id": zone_id, "opening_hour": opening_hour, "closing_hour": closing_hour,
            "expected_delivery_time": expected_delivery_time, "phone": phone,
            "business_type": business_type, "cuisine_type": cuisine_type,
            "food_category": food_category, "pharmacy_type": pharmacy_type}

    clean, problem = _check_business_form(form)
    if problem:
        return _home_page(request, user, existing, _error(problem), reg=form)

    rc = call_proc("Register_Business", (
        partner_id, clean["name"], clean["description"], clean["website"], clean["zone"],
        clean["opening"], clean["closing"], clean["minutes"], clean["phone"], clean["type"],
        clean["cuisine"], clean["category"], clean["pharmacy"],
    ))
    if rc == 0:
        again = "again " if existing else ""
        return _redirect(request, "/partner",
                         f'Your business "{clean["name"]}" was submitted {again}and is Pending. '
                         "An admin has to approve it before customers can see it.")
    owned = (f'You already have a business ("{existing["business_name"]}", {existing["status"]}). '
             "A partner can own only one business, and only a Rejected one can be registered again. "
             "Update its details below instead." if existing else
             "You already have a business. A partner can own only one.")
    message = get_error_message(rc, {
        -1: "Some details were not accepted. Check the name, zone, hours, delivery time, phone "
            "(11 digits) and the restaurant or pharmacy fields, then try again.",
        -2: owned,
        -3: PARTNER_MISSING,
    })
    return _home_page(request, user, existing, _error(message), reg=form)


@router.post("/partner/business/update")
def update_business(
    request: Request,
    opening_hour: str = Form(""), closing_hour: str = Form(""),
    link_website: str = Form(""), phone: str = Form(""),
    user: dict = Depends(require_partner),
):
    business = _my_business(user["user_id"])
    if business is None:
        return _redirect(request, "/partner", NO_BUSINESS, "error")
    upd = {"opening_hour": opening_hour, "closing_hour": closing_hour,
           "link_website": link_website, "phone": phone}

    def retry(message: str):
        return _home_page(request, user, business, _error(message), upd=upd)

    opening, closing = _hhmm(opening_hour), _hhmm(closing_hour)
    if (opening_hour.strip() and opening is None) or (closing_hour.strip() and closing is None):
        return retry("Enter the hours like 09:00 and 23:00.")
    website, new_phone = _text(link_website), _text(phone)
    if website and len(website) > 255:
        return retry("Keep the website address to 255 characters or fewer.")
    if new_phone and not _phone_ok(new_phone):
        return retry("The phone number must be exactly 11 digits.")
    if not (opening or closing or website or new_phone):
        return retry("Enter something to change: the hours, the website or a new phone number.")

    rc = call_proc("Update_Business_Info",
                   (business["business_id"], opening, closing, new_phone, website))
    if rc == 0:
        changed = []
        if opening or closing:
            changed.append("hours")
        if website:
            changed.append("website")
        if new_phone:
            changed.append(f"new phone {new_phone}")
        return _redirect(request, "/partner",
                         f"Updated your business information ({', '.join(changed)}).")
    message = get_error_message(rc, {
        -1: "The phone number must be exactly 11 digits.",
        -2: f"The phone {new_phone} is already listed for your business. Enter a different number.",
    })
    return retry(message)


# ---------------------------------------------------------------------------------------------
# 3.4.c My products
# ---------------------------------------------------------------------------------------------

def _my_product(partner_id: int, product_id: int | None) -> dict | None:
    """One of the partner's own products, or None. Several procedures don't check the owner."""
    if product_id is None:
        return None
    return query_one("SELECT * FROM dbo.h_MyProducts(?) WHERE product_id = ?", (partner_id, product_id))


def _products_page(request: Request, user: dict, flash: dict | None = None, form: dict | None = None):
    partner_id = user["user_id"]
    business = _my_business(partner_id)
    products = []
    if business:
        products = query_all("SELECT * FROM dbo.h_MyProducts(?) ORDER BY category, product_name",
                             (partner_id,))
    return _render(request, "partner_products.html", user, flash, tab="products",
                   business=business, products=products, form=form or {})


@router.get("/partner/products")
def products_page(request: Request, user: dict = Depends(require_partner)):
    return _products_page(request, user)


@router.post("/partner/products/save")
def save_product(
    request: Request,
    product_id: str = Form(""), name: str = Form(""), description: str = Form(""),
    category: str = Form(""), price: str = Form(""), is_available: str = Form(""),
    user: dict = Depends(require_partner),
):
    partner_id = user["user_id"]
    business = _my_business(partner_id)
    if business is None:
        return _redirect(request, "/partner", NO_BUSINESS, "error")

    pid, current = None, None
    if product_id.strip():
        pid = _to_int(product_id)
        current = _my_product(partner_id, pid)
        if current is None:
            return _redirect(request, "/partner/products", PRODUCT_GONE, "error")

    form = {"id": pid if pid is not None else "add", "mode": "details", "name": name,
            "description": description, "category": category, "price": price,
            "is_available": is_available}

    def retry(message: str):
        return _products_page(request, user, _error(message), form)

    product_name, product_category = _text(name), _text(category)
    product_description, amount = _text(description), _money(price)
    if product_name is None or len(product_name) > 100:
        return retry("Enter the product name (100 characters or fewer).")
    if product_category is None or len(product_category) > 50:
        return retry("Enter the product category (50 characters or fewer), for example Main Dishes.")
    if product_description and len(product_description) > 255:
        return retry("Keep the description to 255 characters or fewer.")
    if amount is None or amount <= 0:
        return retry("Enter the price in EGP as a number above 0, like 45 or 45.50.")

    rc = call_proc("Upsert_Product", (business["business_id"], pid, product_name,
                                      product_description, product_category, amount,
                                      is_available == "1"))
    if rc == 0:
        message = (f'Saved the changes to "{product_name}".' if current
                   else f'Added "{product_name}" to your catalog. Use Discount on the product if you want a promotion.')
        return _redirect(request, "/partner/products", message)

    too_low = current and amount < 2 * current["discount_amount"]
    message = get_error_message(rc, {
        -1: (f'The price can\'t be lower than twice the current discount '
             f'({_egp(current["discount_amount"])}). Lower or remove the discount first, '
             "or enter a higher price." if too_low else
             "Check the product: the name and category are required and the price must be above 0 EGP."),
        -3: "That product doesn't belong to your business, so it wasn't changed.",
        -4: "Your business is Suspended, so products can't be added or changed. "
            "Ask an admin to reinstate it first.",
    })
    return retry(message)


@router.post("/partner/products/toggle")
def toggle_product(request: Request, product_id: str = Form(""), make_available: str = Form(""),
                   user: dict = Depends(require_partner)):
    product = _my_product(user["user_id"], _to_int(product_id))
    if product is None:
        return _redirect(request, "/partner/products", PRODUCT_GONE, "error")
    available = make_available == "1"

    rc = call_proc("Toggle_Product_Status", (product["product_id"], available))
    name = product["product_name"]
    if rc == 0:
        message = (f'"{name}" is available again. Customers can order it.' if available else
                   f'"{name}" is hidden from customers. It stays in your sales history.')
        return _redirect(request, "/partner/products", message)
    message = get_error_message(rc, {
        -1: PRODUCT_GONE,
        -4: f'"{name}" can\'t be reactivated while your business is Suspended. '
            "Ask an admin to reinstate it first.",
    })
    return _redirect(request, "/partner/products", message, "error")


@router.post("/partner/products/discount")
def set_discount(request: Request, product_id: str = Form(""), discount_amount: str = Form(""),
                 user: dict = Depends(require_partner)):
    pid = _to_int(product_id)
    product = _my_product(user["user_id"], pid)
    if product is None:
        return _redirect(request, "/partner/products", PRODUCT_GONE, "error")

    form = {"id": product["product_id"], "mode": "discount", "discount": discount_amount}
    amount = _money(discount_amount)
    if amount is None:
        return _products_page(request, user, _error(
            "Enter the discount as an amount in EGP, like 5 or 12.50. Enter 0 to remove it."), form)

    rc = call_proc("Set_Product_Promotion", (product["product_id"], amount))
    name, price = product["product_name"], product["price"]
    if rc == 0:
        if amount == 0:
            message = f'Removed the discount on "{name}". It sells for {_egp(price)} again.'
        else:
            # The price customers pay is the database's final_price, not computed here (rule 1).
            updated = _my_product(user["user_id"], product["product_id"])
            message = (f'"{name}" now has a {_egp(amount)} discount: customers pay '
                       f'{_egp(updated["final_price"])}.')
        return _redirect(request, "/partner/products", message)
    limit = (price / 2).quantize(Decimal("0.01"))
    message = get_error_message(rc, {
        -1: f'The discount for "{name}" can be at most 50% of its price ({_egp(price)}), '
            f"so {_egp(limit)}. Enter a smaller amount, or 0 to remove the discount.",
    })
    return _products_page(request, user, _error(message), form)


# ---------------------------------------------------------------------------------------------
# 3.4.d My business performance
# ---------------------------------------------------------------------------------------------

@router.get("/partner/performance")
def partner_performance(request: Request, from_date: str = "", to_date: str = "",
                        user: dict = Depends(require_partner)):
    business = _my_business(user["user_id"])
    start, end, problem = _date_range(from_date, to_date)
    sales, feedback, stars = [], None, []
    if business:
        sales = query_all(
            "SELECT * FROM dbo.BusinessSalesReport(?, ?, ?) ORDER BY revenue_per_product DESC",
            (business["business_id"], start, end))
        feedback = query_one("SELECT * FROM dbo.BusinessFeedbackOverview(?)", (business["business_id"],))
        stars = _star_rows(feedback, feedback["number_of_feedbacks"] if feedback else 0)
    top = max((row["revenue_per_product"] for row in sales), default=Decimal("0"))
    for row in sales:
        row["pct"] = int(row["revenue_per_product"] * 100 / top) if top else 0
    return _render(request, "partner_performance.html", user, _error(problem) if problem else None,
                   tab="performance", business=business, start=start, end=end, sales=sales,
                   revenue=sum((row["revenue_per_product"] for row in sales), Decimal("0")),
                   units=sum(row["units_sold"] for row in sales), feedback=feedback, stars=stars)


# ---------------------------------------------------------------------------------------------
# 3.4.e Rider home and availability
# ---------------------------------------------------------------------------------------------

def _rider_profile(rider_id: int) -> dict | None:
    return query_one("SELECT * FROM dbo.h_RiderProfile(?)", (rider_id,))


@router.get("/rider")
def rider_home(request: Request, user: dict = Depends(require_rider)):
    rider_id = user["user_id"]
    active = query_all("SELECT delivery_id, status FROM dbo.My_Active_Deliveries(?)", (rider_id,))
    return _render(request, "rider_home.html", user, tab="home", profile=_rider_profile(rider_id),
                   waiting=sum(1 for d in active if d["status"] == "Assigned"),
                   on_the_way=sum(1 for d in active if d["status"] == "Picked Up"))


@router.post("/rider/availability")
def set_availability(request: Request, available: str = Form(""), user: dict = Depends(require_rider)):
    if available not in ("1", "0"):
        return _redirect(request, "/rider", "Choose Available or Unavailable.", "error")

    rc = call_proc("Set_Rider_Availability", (user["user_id"], available == "1"))
    if rc == 0:
        message = ("You are available. New deliveries in your zone can be assigned to you." if available == "1"
                   else "You are unavailable. You keep your current deliveries, but you won't get new ones.")
        return _redirect(request, "/rider", message)
    message = get_error_message(rc, {
        -1: "Choose Available or Unavailable.",
        -3: RIDER_MISSING,
    })
    return _redirect(request, "/rider", message, "error")


# ---------------------------------------------------------------------------------------------
# 3.4.f My active deliveries
# ---------------------------------------------------------------------------------------------

def _my_delivery(rider_id: int, delivery_id: int | None) -> dict | None:
    """One of the rider's own active deliveries, or None. Mark_* don't check who the rider is."""
    if delivery_id is None:
        return None
    return query_one("SELECT * FROM dbo.My_Active_Deliveries(?) WHERE delivery_id = ?",
                     (rider_id, delivery_id))


@router.get("/rider/deliveries")
def deliveries_page(request: Request, user: dict = Depends(require_rider)):
    rider_id = user["user_id"]
    deliveries = query_all("SELECT * FROM dbo.My_Active_Deliveries(?) ORDER BY assigned_at", (rider_id,))
    return _render(request, "rider_deliveries.html", user, tab="deliveries",
                   deliveries=deliveries, profile=_rider_profile(rider_id))


@router.post("/rider/deliveries/pickup")
def mark_picked_up(request: Request, delivery_id: str = Form(""), user: dict = Depends(require_rider)):
    delivery = _my_delivery(user["user_id"], _to_int(delivery_id))
    if delivery is None:
        return _redirect(request, "/rider/deliveries", DELIVERY_GONE, "error")

    rc = call_proc("Mark_Picked_Up", (delivery["delivery_id"],))
    if rc == 0:
        return _redirect(request, "/rider/deliveries",
                         f'Picked up the order from {delivery["business_name"]}. '
                         f'Deliver it to {delivery["customer_name"]} at {delivery["address_description"]}.')
    message = get_error_message(rc, {
        -1: DELIVERY_GONE,
        -4: "This delivery can't be marked as picked up anymore: it was already picked up or it "
            "was cancelled. Reload the page to see where it stands.",
    })
    return _redirect(request, "/rider/deliveries", message, "error")


@router.post("/rider/deliveries/deliver")
def mark_delivered(request: Request, delivery_id: str = Form(""), user: dict = Depends(require_rider)):
    delivery = _my_delivery(user["user_id"], _to_int(delivery_id))
    if delivery is None:
        return _redirect(request, "/rider/deliveries", DELIVERY_GONE, "error")

    rc = call_proc("Mark_Delivered", (delivery["delivery_id"],))
    if rc == 0:
        return _redirect(request, "/rider/deliveries",
                         f'Delivered the order from {delivery["business_name"]} to '
                         f'{delivery["customer_name"]}. Well done!')
    message = get_error_message(rc, {
        -1: DELIVERY_GONE,
        -4: "This delivery can't be marked as delivered: it has to be picked up first, or it "
            "was cancelled. Reload the page to see where it stands.",
    })
    return _redirect(request, "/rider/deliveries", message, "error")


# ---------------------------------------------------------------------------------------------
# 3.4.g My performance (rider)
# ---------------------------------------------------------------------------------------------

@router.get("/rider/performance")
def rider_performance(request: Request, from_date: str = "", to_date: str = "",
                      user: dict = Depends(require_rider)):
    rider_id = user["user_id"]
    start, end, problem = _date_range(from_date, to_date)
    earnings = query_one("SELECT * FROM dbo.My_Earnings(?, ?, ?)", (rider_id, start, end))
    rating = query_one("SELECT * FROM dbo.My_Rating_Summary(?)", (rider_id,))
    history = query_all("SELECT * FROM dbo.My_Delivery_History(?, ?, ?) ORDER BY assigned_at DESC",
                        (rider_id, start, end))
    minutes = [row["tracking_time"] for row in history if row["tracking_time"] is not None]
    return _render(request, "rider_performance.html", user, _error(problem) if problem else None,
                   tab="performance", start=start, end=end, earnings=earnings, rating=rating,
                   stars=_star_rows(rating, rating["ratings_count"] if rating else 0),
                   history=history, avg_minutes=round(sum(minutes) / len(minutes)) if minutes else None)
