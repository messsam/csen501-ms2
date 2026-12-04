"""
Spec 3.2: admin accounts and governance, for any signed-in admin.

  /admin              3.2.a  home: my name, role and zone, and the platform dashboard of 3.3.a
  /admin/approvals    3.2.b  businesses awaiting approval: approve or reject each one
  /admin/businesses   3.2.c  every business, filtered by status and type: suspend an Active one, and
                             (Super Admin only) reinstate a Suspended one
  /admin/customers    3.2.f  blacklist a customer with a reason, and lift a blacklist I set
  /admin/vouchers     3.2.e  issue a voucher to a customer, and see all active vouchers
  /admin/admins       3.2.d  Super Admin only: create an admin, and move a Zone Admin to a zone
  /admin/password     change my password (an extra: Change_Password, which no MS3 item requires)

Every action calls the Milestone 2 procedure the spec names under "Uses", with the admin_id from the
session. The procedures decide what each admin may do (a Zone Admin acts only in their own zone,
and Super-Admin-only actions return -3); this module checks the input format, names the business,
customer or admin in every message, and explains each return code.
"""
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import pop_flash, require_role, require_super_admin, set_flash
from db import call_proc, query_all, query_one, query_scalar
from errors import get_error_message
from routes.admin_insights import platform_health, refresh_admin_profile

router = APIRouter(prefix="/admin", tags=["Admin Governance"])
require_admin = require_role("Admin")

STATUSES = ("Pending", "Active", "Suspended", "Rejected")
BUSINESS_TYPES = ("Restaurant", "Pharmacy")
ROLES = ("Zone Admin", "Super Admin")
# Column sizes: the database cuts longer text off without an error, so check them first.
NAME_MAX, USERNAME_MAX, PASSWORD_MAX, EMAIL_MAX, REASON_MAX, PROMO_MAX = 30, 30, 30, 100, 255, 30
SUPER_ONLY = "Only a Super Admin can do this. Sign in with a Super Admin account."
BUSINESS_GONE = "We couldn't find that business. Reload the page: it may have changed."
CUSTOMER_GONE = "We couldn't find that customer. Reload the page and choose them from the list again."


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------

def _render(request: Request, page: str, user: dict, flash: dict | None = None, **context):
    """Render admin_gov/<page>. A failed form passes its error as `flash` and re-renders."""
    profile = refresh_admin_profile(request, user)
    pending = pop_flash(request)
    context.update(request=request, user=user, flash=flash or pending, profile=profile,
                   is_super=user.get("admin_role") == "Super Admin")
    return request.app.state.templates.TemplateResponse(request, f"admin_gov/{page}", context)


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


def _amount(value: str | None) -> Decimal | None:
    """An amount like 10, 12.5 or -3 (at most 2 decimals), or None when it isn't a number.
    Zero and negative amounts are passed on: Issue_Voucher's own rule rejects them (-1)."""
    text = (value or "").strip()
    if not re.fullmatch(r"-?[0-9]{1,8}(\.[0-9]{1,2})?", text):
        return None
    return Decimal(text)


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _egp(amount) -> str:
    return f"{amount or 0:,.2f} EGP"


def _number(value: Decimal) -> str:
    """10 or 12.5, without trailing zeros."""
    return f"{value:f}".rstrip("0").rstrip(".") if "." in f"{value:f}" else f"{value:f}"


def _back(value: str | None, default: str) -> str:
    """Where to go after an action: the admin page the form came from, never another site."""
    value = (value or "").strip()
    if re.fullmatch(r"/admin(/[A-Za-z0-9_/-]*)?(\?[A-Za-z0-9_=&%+.-]*)?", value):
        return value
    return default


def _business(business_id: int | None) -> dict | None:
    """The business's profile (name, type, zone, partner, status), to name it in messages."""
    if business_id is None:
        return None
    return query_one("SELECT * FROM dbo.allBusinessProfiles WHERE business_id = ?", (business_id,))


def _customer(customer_id: int | None) -> dict | None:
    if customer_id is None:
        return None
    return query_one("SELECT * FROM dbo.h_CustomerList WHERE customer_id = ?", (customer_id,))


def _zone(zone_id: int | None) -> dict | None:
    if zone_id is None:
        return None
    return query_one("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList WHERE zone_id = ?", (zone_id,))


def _pending_count() -> int:
    return len(query_all("SELECT business_id FROM dbo.PendingBusinessApprovals"))


def _outside_zone(name: str, zone_name: str, user: dict, action: str) -> str:
    """The -3 message of a Zone Admin acting on a business outside their zone."""
    return (f"{name} is in {zone_name}, outside your zone ({user.get('zone_name') or 'none'}). Only the "
            f"Zone Admin of {zone_name} or a Super Admin can {action} it.")


# ---------------------------------------------------------------------------------------------
# 3.2.a Home (with the 3.3.a platform dashboard)
# ---------------------------------------------------------------------------------------------

@router.get("")
def admin_home(request: Request, user: dict = Depends(require_admin)):
    pending = query_all("SELECT business_id, business_name, zone_name FROM dbo.PendingBusinessApprovals "
                        "ORDER BY business_name")
    for row in pending:
        row["can_manage"] = bool(query_scalar("SELECT dbo.h_AdminCanManageBusiness(?, ?)",
                                              (user["user_id"], row["business_id"])))
    suspended = query_all("SELECT business_id FROM dbo.h_SuspendedBusinesses")
    blacklisted = query_all("SELECT customer_id, admin_id FROM dbo.h_BlacklistedCustomers")
    return _render(
        request, "home.html", user,
        health=platform_health(),
        pending=pending,
        my_pending=sum(1 for row in pending if row["can_manage"]),
        suspended_count=len(suspended),
        blacklisted_count=len(blacklisted),
        my_blacklisted=sum(1 for row in blacklisted if row["admin_id"] == user["user_id"]),
    )


# ---------------------------------------------------------------------------------------------
# 3.2.b Pending businesses
# ---------------------------------------------------------------------------------------------

@router.get("/approvals")
def approvals(request: Request, user: dict = Depends(require_admin)):
    rows = query_all("SELECT * FROM dbo.PendingBusinessApprovals ORDER BY business_name")
    for row in rows:
        # Read-only check, to grey out what a Zone Admin can't decide; the procedure still decides.
        row["can_manage"] = bool(query_scalar("SELECT dbo.h_AdminCanManageBusiness(?, ?)",
                                              (user["user_id"], row["business_id"])))
    return _render(request, "approvals.html", user, rows=rows, pending_count=len(rows))


@router.post("/businesses/approve")
def approve_business(request: Request, business_id: str = Form(""), next_url: str = Form(""),
                     user: dict = Depends(require_admin)):
    return _decide(request, user, business_id, next_url, approve=True)


@router.post("/businesses/reject")
def reject_business(request: Request, business_id: str = Form(""), next_url: str = Form(""),
                    user: dict = Depends(require_admin)):
    return _decide(request, user, business_id, next_url, approve=False)


def _decide(request: Request, user: dict, business_id: str, next_url: str, approve: bool):
    """Approve_Business or Reject_Business, which take the same parameters and return the same codes."""
    back = _back(next_url, "/admin/approvals")
    bid = _to_int(business_id)
    business = _business(bid)
    if business is None:
        return _redirect(request, back, BUSINESS_GONE, "error")
    name, zone_name = business["business_name"], business["zone_name"]

    rc = call_proc("Approve_Business" if approve else "Reject_Business", (bid, user["user_id"]))
    if rc == 0:
        if approve:
            message = (f"{name} is approved and now Active. Customers in {zone_name} can find it, and "
                       f"{business['partner_name']} can manage it and its products.")
        else:
            message = (f"{name} was rejected. {business['partner_name']} can register a business again "
                       "from their partner account.")
        return _redirect(request, back, message)
    now = _business(bid) or business
    message = get_error_message(rc, {
        -1: BUSINESS_GONE,
        -3: _outside_zone(name, zone_name, user, "approve" if approve else "reject"),
        -4: (f"{name} isn't waiting for approval anymore: it is {now['status']}. Another admin may "
             "have decided already."),
    })
    return _redirect(request, back, message, "error")


# ---------------------------------------------------------------------------------------------
# 3.2.c Suspend, reinstate, browse
# ---------------------------------------------------------------------------------------------

def _businesses_page(request: Request, user: dict, status: str = "", business_type: str = "",
                     flash: dict | None = None, suspend_form: dict | None = None):
    status = status if status in STATUSES else ""
    business_type = business_type if business_type in BUSINESS_TYPES else ""
    where, params = [], []
    if status:
        where.append("status = ?")
        params.append(status)
    if business_type:
        where.append("business_type = ?")
        params.append(business_type)
    sql = "SELECT * FROM dbo.allBusinessProfiles"
    if where:
        sql += " WHERE " + " AND ".join(where)
    rows = query_all(sql + " ORDER BY business_name", tuple(params))

    # The counts on the status filters (for the chosen type), and the reasons of suspended businesses.
    every = query_all("SELECT status FROM dbo.allBusinessProfiles"
                      + (" WHERE business_type = ?" if business_type else ""),
                      (business_type,) if business_type else ())
    counts = Counter(row["status"] for row in every)
    reasons = {row["business_id"]: row["suspension_reason"]
               for row in query_all("SELECT business_id, suspension_reason FROM dbo.h_SuspendedBusinesses")}
    for row in rows:
        row["reason"] = reasons.get(row["business_id"])
        row["can_manage"] = bool(query_scalar("SELECT dbo.h_AdminCanManageBusiness(?, ?)",
                                              (user["user_id"], row["business_id"])))
    def link(status_key: str, type_key: str) -> str:
        filters = {k: v for k, v in (("status", status_key), ("business_type", type_key)) if v}
        return "/admin/businesses" + ("?" + urlencode(filters) if filters else "")

    status_links = [{"key": "", "label": "All", "count": len(every), "url": link("", business_type)}]
    status_links += [{"key": s, "label": s, "count": counts.get(s, 0), "url": link(s, business_type)}
                     for s in STATUSES]
    type_links = [{"key": t, "label": label, "url": link(status, t)}
                  for t, label in (("", "All types"), ("Restaurant", "Restaurants"), ("Pharmacy", "Pharmacies"))]
    singular, plural = {"Restaurant": ("restaurant", "restaurants"),
                        "Pharmacy": ("pharmacy", "pharmacies")}.get(business_type, ("business", "businesses"))
    summary = f"{len(rows)} {status.lower() + ' ' if status else ''}{singular if len(rows) == 1 else plural}"
    return _render(request, "businesses.html", user, flash, rows=rows, status=status,
                   business_type=business_type, status_links=status_links, type_links=type_links,
                   summary=summary, here=link(status, business_type), suspend_form=suspend_form or {},
                   pending_count=_pending_count())


def _businesses_again(request: Request, user: dict, back: str, flash: dict, suspend_form: dict | None = None):
    """Re-render the directory with the filters the form came from, and the admin's input kept."""
    query = parse_qs(urlsplit(back).query)
    return _businesses_page(request, user, query.get("status", [""])[0], query.get("business_type", [""])[0],
                            flash, suspend_form)


@router.get("/businesses")
def businesses(request: Request, status: str = "", business_type: str = "", user: dict = Depends(require_admin)):
    return _businesses_page(request, user, status, business_type)


@router.post("/businesses/suspend")
def suspend_business(
    request: Request,
    business_id: str = Form(""),
    reason: str = Form(""),
    next_url: str = Form(""),
    user: dict = Depends(require_admin),
):
    back = _back(next_url, "/admin/businesses")
    bid = _to_int(business_id)
    business = _business(bid)
    if business is None:
        return _redirect(request, back, BUSINESS_GONE, "error")
    name = business["business_name"]
    form = {"business_id": bid, "reason": reason}
    text = _text(reason)
    if not text:
        return _businesses_again(request, user, back, _error(
            f"Write why you are suspending {name}. Its partner sees the reason on their business page."), form)
    if len(text) > REASON_MAX:
        return _businesses_again(request, user, back, _error(
            f"The reason can have at most {REASON_MAX} characters, and yours has {len(text)}. Shorten it."), form)

    rc = call_proc("Suspend_Business", (bid, user["user_id"], text))
    if rc == 0:
        return _redirect(request, back,
                         f"{name} is suspended. Its products are hidden from customers, its order parts that "
                         "weren't picked up yet were cancelled, and card and wallet payments for them went back "
                         "to the customers' wallets. Its partner sees your reason.")
    now = _business(bid) or business
    message = get_error_message(rc, {
        -1: BUSINESS_GONE,
        -3: _outside_zone(name, business["zone_name"], user, "suspend"),
        -4: f"{name} is {now['status']}, not Active, so it can't be suspended.",
    })
    return _businesses_again(request, user, back, _error(message), form)


@router.post("/businesses/reinstate")
def reinstate_business(
    request: Request,
    business_id: str = Form(""),
    next_url: str = Form(""),
    user: dict = Depends(require_super_admin),
):
    back = _back(next_url, "/admin/businesses")
    bid = _to_int(business_id)
    business = _business(bid)
    if business is None:
        return _redirect(request, back, BUSINESS_GONE, "error")
    name = business["business_name"]

    rc = call_proc("Reinstate_Business", (bid, user["user_id"]))
    if rc == 0:
        return _redirect(request, back,
                         f"{name} is Active again. Its products stay hidden until {business['partner_name']} "
                         "turns them back on from their Products page.")
    now = _business(bid) or business
    message = get_error_message(rc, {
        -1: BUSINESS_GONE,
        -3: SUPER_ONLY,
        -4: f"{name} is {now['status']}, not Suspended, so there is nothing to reinstate.",
    })
    return _redirect(request, back, message, "error")


# ---------------------------------------------------------------------------------------------
# 3.2.f Blacklist
# ---------------------------------------------------------------------------------------------

def _customers_page(request: Request, user: dict, flash: dict | None = None, form: dict | None = None):
    customers = query_all("SELECT * FROM dbo.h_CustomerList ORDER BY customer_name")
    for row in customers:
        # Read-only check, to mark the customers a Zone Admin can't blacklist; the procedure still decides.
        row["can_manage"] = bool(query_scalar("SELECT dbo.h_AdminCanManageCustomer(?, ?)",
                                              (user["user_id"], row["customer_id"])))
    blacklisted = query_all("SELECT * FROM dbo.h_BlacklistedCustomers ORDER BY customer_name")
    return _render(request, "customers.html", user, flash, customers=customers, blacklisted=blacklisted,
                   form=form or {})


@router.get("/customers")
def customers(request: Request, customer: str = "", user: dict = Depends(require_admin)):
    # ?customer=<id> comes from a "Blacklist" link on a customer's row and preselects them.
    return _customers_page(request, user, form={"customer_id": _to_int(customer)})


@router.post("/customers/blacklist")
def blacklist_customer(
    request: Request,
    customer_id: str = Form(""),
    reason: str = Form(""),
    user: dict = Depends(require_admin),
):
    cid = _to_int(customer_id)
    form = {"customer_id": cid, "reason": reason}
    customer = _customer(cid)
    if customer is None:
        return _customers_page(request, user, _error("Choose the customer to blacklist from the list."), form)
    name = customer["customer_name"]
    text = _text(reason)
    if not text:
        return _customers_page(request, user, _error(f"Write why you are blacklisting {name}."), form)
    if len(text) > REASON_MAX:
        return _customers_page(request, user, _error(
            f"The reason can have at most {REASON_MAX} characters, and yours has {len(text)}. Shorten it."), form)

    rc = call_proc("Blacklist_Customer", (cid, user["user_id"], text))
    if rc == 0:
        return _redirect(request, "/admin/customers",
                         f"{name} is blacklisted and can no longer sign in. Their orders that nothing was picked "
                         "up from yet were cancelled and card and wallet payments refunded to their wallet, and "
                         "their unused vouchers were deleted.")
    message = get_error_message(rc, {
        -1: CUSTOMER_GONE,
        -3: (f"{name} has no address in your zone ({user.get('zone_name') or 'none'}). Only a Super Admin, or "
             f"the Zone Admin of a zone where {name} has an address, can blacklist them."),
        -4: f"{name} is already blacklisted.",
    })
    return _customers_page(request, user, _error(message), form)


@router.post("/customers/lift")
def lift_blacklist(request: Request, customer_id: str = Form(""), user: dict = Depends(require_admin)):
    cid = _to_int(customer_id)
    customer = _customer(cid)
    if customer is None:
        return _redirect(request, "/admin/customers", CUSTOMER_GONE, "error")
    name = customer["customer_name"]
    entry = query_one("SELECT * FROM dbo.h_BlacklistedCustomers WHERE customer_id = ?", (cid,))

    rc = call_proc("Lift_Customer_Blacklist", (cid, user["user_id"]))
    if rc == 0:
        return _redirect(request, "/admin/customers",
                         f"{name} isn't blacklisted anymore and can sign in and order again. The vouchers deleted "
                         "when they were blacklisted don't come back; issue new ones on the Vouchers page if needed.")
    message = get_error_message(rc, {
        -3: (f"Only {entry['blacklisted_by']}, who blacklisted {name}, can lift it." if entry
             else f"Only the admin who blacklisted {name} can lift it."),
        -4: f"{name} isn't blacklisted anymore.",
    })
    return _redirect(request, "/admin/customers", message, "error")


# ---------------------------------------------------------------------------------------------
# 3.2.e Vouchers
# ---------------------------------------------------------------------------------------------

def _vouchers_page(request: Request, user: dict, flash: dict | None = None, form: dict | None = None):
    customers = query_all("SELECT * FROM dbo.h_CustomerList ORDER BY customer_name")
    by_id = {row["customer_id"]: row for row in customers}
    vouchers = query_all("SELECT * FROM dbo.ActiveVouchers ORDER BY expiry_date, promo_code")
    today = date.today()
    for voucher in vouchers:
        # ActiveVouchers has the customer's ID only: match the name from h_CustomerList.
        owner = by_id.get(voucher["customer_id"], {})
        voucher["customer_name"] = owner.get("customer_name", "A customer")
        voucher["username"] = owner.get("username", "")
        voucher["days_left"] = (voucher["expiry_date"] - today).days
    return _render(request, "vouchers.html", user, flash, customers=customers, vouchers=vouchers,
                   form=form or {"kind": "percent"}, today=today)


@router.get("/vouchers")
def vouchers(request: Request, customer: str = "", user: dict = Depends(require_admin)):
    # ?customer=<id> comes from an "Issue voucher" link on a customer's row and preselects them.
    return _vouchers_page(request, user, form={"customer_id": _to_int(customer), "kind": "percent"})


@router.post("/vouchers/issue")
def issue_voucher(
    request: Request,
    customer_id: str = Form(""),
    promo_code: str = Form(""),
    kind: str = Form(""),
    amount: str = Form(""),
    expiry_date: str = Form(""),
    user: dict = Depends(require_admin),
):
    cid = _to_int(customer_id)
    code = (promo_code or "").strip().upper()
    form = {"customer_id": cid, "promo_code": code, "kind": kind, "amount": amount, "expiry_date": expiry_date}

    def again(message: str):
        return _vouchers_page(request, user, _error(message), form)

    customer = _customer(cid)
    if customer is None:
        return again("Choose the customer who gets the voucher.")
    if not code:
        return again("Enter a promo code, like SUMMER10.")
    if len(code) > PROMO_MAX:
        return again(f"A promo code can have at most {PROMO_MAX} characters, and this one has {len(code)}.")
    if not re.fullmatch(r"[A-Z0-9_-]+", code):
        return again("Use only letters, digits, - and _ in the promo code, with no spaces.")
    if kind not in ("percent", "fixed"):
        return again("Choose whether the voucher takes a percentage or a fixed amount off.")
    value = _amount(amount)
    if value is None:
        return again("Enter the amount as a number, like 10 or 25.50.")
    expiry = _date(expiry_date)
    if expiry is None:
        return again("Choose the day the voucher expires.")

    name = customer["customer_name"]
    percent = kind == "percent"
    rc = call_proc("Issue_Voucher", (cid, code, percent, value, expiry, user["user_id"]))
    if rc == 0:
        off = f"{_number(value)}% off the items" if percent else f"{_egp(value)} off the items"
        return _redirect(request, "/admin/vouchers",
                         f"The voucher {code} was issued to {name}. It takes {off} of one order and can be "
                         f"used until {expiry.strftime('%d %b %Y')}.")
    if value <= 0:
        invalid = "The amount must be more than 0."
    elif percent and not 1 <= value <= 100:
        invalid = "A percentage must be between 1 and 100."
    elif expiry < date.today():
        invalid = "That expiry date has passed. Choose today or a later day."
    else:
        invalid = CUSTOMER_GONE
    message = get_error_message(rc, {
        -1: invalid,
        -2: f"The promo code {code} already exists. Choose another code.",
        -3: (f"{name} is blacklisted, so they can't get vouchers. Lift their blacklist on the Customers page "
             "first if they should get one."),
    })
    return again(message)


# ---------------------------------------------------------------------------------------------
# 3.2.d Admins and zones (Super Admin only)
# ---------------------------------------------------------------------------------------------

def _admins_page(request: Request, user: dict, flash: dict | None = None,
                 form: dict | None = None, assign: dict | None = None):
    admins = query_all("SELECT * FROM dbo.h_AdminList")
    admins.sort(key=lambda a: (a["role"] != "Super Admin", a["admin_name"]))
    zones = query_all("SELECT zone_id, zone_name FROM dbo.h_ZoneList ORDER BY zone_name")
    return _render(request, "admins.html", user, flash, admins=admins, zones=zones,
                   form=form or {"role": "Zone Admin"}, assign=assign or {}, today=date.today())


@router.get("/admins")
def admins(request: Request, user: dict = Depends(require_super_admin)):
    return _admins_page(request, user)


def _account_problem(first: str | None, middle: str | None, last: str | None, username: str | None,
                     password: str, email: str | None, phone: str | None, dob_text: str) -> str | None:
    """Format checks of the account fields, before Create_Admin is called."""
    if not (first and last and username and password and email):
        return "Fill in the first name, last name, username, password and email."
    for label, value, limit in (("first name", first, NAME_MAX), ("middle name", middle, NAME_MAX),
                                ("last name", last, NAME_MAX), ("username", username, USERNAME_MAX),
                                ("password", password, PASSWORD_MAX), ("email", email, EMAIL_MAX)):
        if value and len(value) > limit:
            return f"The {label} can have at most {limit} characters, and yours has {len(value)}. Shorten it."
    if re.search(r"\s", username):
        return "A username can't contain spaces."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return "Enter a valid email address, like name@example.com."
    if phone and not re.fullmatch(r"[0-9]{11}", phone):
        return "A phone number must have exactly 11 digits, like 01012345678. Or leave it empty."
    if dob_text.strip() and _date(dob_text) is None:
        return "Enter the date of birth as a valid date, or leave it empty."
    return None


@router.post("/admins/create")
def create_admin(
    request: Request,
    first_name: str = Form(""),
    middle_name: str = Form(""),
    last_name: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    dob: str = Form(""),
    role: str = Form(""),
    zone_id: str = Form(""),
    user: dict = Depends(require_super_admin),
):
    first, middle, last = _text(first_name), _text(middle_name), _text(last_name)
    login, mail, phone_no = _text(username), _text(email), _text(phone)
    form = {"first_name": first_name, "middle_name": middle_name, "last_name": last_name, "username": username,
            "email": email, "phone": phone, "dob": dob, "role": role, "zone_id": _to_int(zone_id)}

    def again(message: str):
        return _admins_page(request, user, _error(message), form=form)

    problem = _account_problem(first, middle, last, login, password, mail, phone_no, dob)
    if problem:
        return again(problem)
    if role not in ROLES:
        return again("Choose the new admin's role: Zone Admin or Super Admin.")
    zone = None
    if role == "Zone Admin":
        zone = _zone(_to_int(zone_id))
        if zone is None:
            return again("Choose the zone this Zone Admin will manage.")
    birth = _date(dob)

    rc = call_proc("Create_Admin", (first, middle, last, login, password, mail, phone_no, birth, role,
                                    zone["zone_id"] if zone else None, user["user_id"]))
    if rc == 0:
        what = f"the Zone Admin of {zone['zone_name']}" if zone else "a Super Admin"
        return _redirect(request, "/admin/admins",
                         f"{first} {last} is now {what}. They can sign in as {login} with the password you set.")
    message = get_error_message(rc, {
        -1: ("The date of birth can't be in the future." if birth and birth > date.today()
             else "Check the details: the name, username, password and email are required, a phone needs "
                  "exactly 11 digits, and a Zone Admin needs a zone."),
        -2: f"The username {login} or the email {mail} is already used by another account. Choose different ones.",
        -3: SUPER_ONLY,
    })
    return again(message)


@router.post("/admins/assign-zone")
def assign_admin_zone(
    request: Request,
    admin_id: str = Form(""),
    zone_id: str = Form(""),
    user: dict = Depends(require_super_admin),
):
    aid, zid = _to_int(admin_id), _to_int(zone_id)
    assign = {"admin_id": aid, "zone_id": zid}
    target = query_one("SELECT * FROM dbo.h_AdminList WHERE admin_id = ?", (aid,)) if aid is not None else None
    if target is None:
        return _admins_page(request, user, _error("Choose the Zone Admin to move."), assign=assign)
    zone = _zone(zid)
    if zone is None:
        return _admins_page(request, user, _error(f"Choose the zone {target['admin_name']} will manage."),
                            assign=assign)
    name = target["admin_name"]

    rc = call_proc("Assign_Admin_Zone", (aid, zid, user["user_id"]))
    if rc == 0:
        if target["zone_name"] == zone["zone_name"]:
            message = f"{name} already manages {zone['zone_name']}, so nothing changed."
        else:
            message = (f"{name} now manages {zone['zone_name']} instead of {target['zone_name'] or 'no zone'}. "
                       "They see the change on their next page.")
        return _redirect(request, "/admin/admins", message)
    message = get_error_message(rc, {
        -1: (f"{name} is a Super Admin, and Super Admins have no zone. Only Zone Admins can be moved."
             if target["role"] != "Zone Admin" else f"{zone['zone_name']} doesn't exist anymore. Reload the page."),
        -3: SUPER_ONLY,
    })
    return _admins_page(request, user, _error(message), assign=assign)


# ---------------------------------------------------------------------------------------------
# Change my password (Change_Password; an extra that no MS3 item requires)
# ---------------------------------------------------------------------------------------------

@router.get("/password")
def password_page(request: Request, user: dict = Depends(require_admin)):
    return _render(request, "password.html", user)


@router.post("/password")
def change_password(
    request: Request,
    old_password: str = Form(""),
    new_password: str = Form(""),
    new_password_repeat: str = Form(""),
    user: dict = Depends(require_admin),
):
    def again(message: str):
        return _render(request, "password.html", user, _error(message))

    if not old_password:
        return again("Enter your current password.")
    if not new_password:
        return again("Enter the new password.")
    if len(old_password) > PASSWORD_MAX or len(new_password) > PASSWORD_MAX:
        return again(f"A password can have at most {PASSWORD_MAX} characters.")

    # The last parameter is the procedure's @success OUTPUT flag; its return code says the same.
    rc = call_proc("Change_Password", (user["user_id"], old_password, new_password, new_password_repeat, False))
    if rc == 0:
        return _redirect(request, "/admin", "Your password was changed. Use the new one the next time you sign in.")
    # Change_Password returns -1 for every problem. Passwords are compared without regard to case.
    if new_password.casefold() != new_password_repeat.casefold():
        cause = "The two new passwords don't match. Type the same new password twice."
    elif new_password.casefold() == old_password.casefold():
        cause = ("The new password must be different from your current one (capital and small letters "
                 "count as the same). If it is, check that you typed your current password correctly.")
    else:
        cause = "Your current password isn't right. Type it again."
    return again(get_error_message(rc, {-1: cause}))
