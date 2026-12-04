"""
The public pages (3.1.c): the landing page, sign in for every user type, and sign up for
customers (3.5.a), partners (3.4.a) and riders (3.4.e). Admins only sign in: a Super Admin
creates admin accounts (3.2.d).

    GET  /                  landing page (a signed-in user goes straight to their home page)
    GET  /login             sign in;  POST /login
    GET  /signup            choose the account type
    GET  /signup/{kind}     the sign-up form of a customer, partner or rider;  POST /signup/{kind}
    GET|POST /logout

Sign in asks only for the username and password. Usernames are unique across all users
(Users.username is UNIQUE), so the server tries the four given login functions in turn and the
one that returns 1 tells the account type.

A failed sign-in or sign-up shows the form again with everything the user typed except the
password, and a message that says what to fix. A successful sign-up signs the new user in
through the same login function and opens their home page.
"""
import logging
import re
from datetime import date

import pyodbc
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from auth_utils import get_current_user, home_url_for, pop_flash, set_flash
from db import call_proc, query_all, query_one, query_scalar
from errors import get_error_message

router = APIRouter()
logger = logging.getLogger("team28")

# Tried in this order at sign-in; at most one returns 1 because usernames are unique.
LOGIN_FUNCTIONS = {
    "Customer": "CustomerLoginValidation",
    "Partner": "PartnerLoginValidation",
    "Rider": "RiderLoginValidation",
    "Admin": "AdminLoginValidation",
}
SIGNUP_KINDS = {"customer": "Customer", "partner": "Partner", "rider": "Rider"}
# Column sizes: the database cuts longer text off without an error, so check them first.
ACCOUNT_LIMITS = {"first name": 30, "middle name": 30, "last name": 30, "username": 30, "password": 30, "email": 100}
VEHICLE_MAX, PLATE_MAX, LICENSE_MAX = 30, 15, 20
WRONG_LOGIN = ("Wrong username or password. Check both and try again (the username is the one you "
               "chose when you signed up). If your account was blocked, contact support.")
TAKEN = "is already used by another account. Choose another one, or sign in if this account is yours."


def _error(message: str) -> dict:
    return {"message": message, "category": "error"}


def _text(value: str | None) -> str | None:
    """A trimmed form value, or None when it was left empty."""
    value = (value or "").strip()
    return value or None


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _page(request: Request, template: str, flash: dict | None = None, **context):
    pending = pop_flash(request)
    context.update(request=request, user=None, flash=flash or pending, today=date.today())
    return request.app.state.templates.TemplateResponse(request, template, context)


def _signed_in_redirect(request: Request):
    """A signed-in user has no business on the public pages: send them home."""
    user = get_current_user(request)
    if user:
        return RedirectResponse(url=home_url_for(user["role"]), status_code=303)
    return None


# ---------------------------------------------------------------------------------------------
# Landing page
# ---------------------------------------------------------------------------------------------

def _landing_data() -> dict:
    """Real numbers and businesses for the landing page. Empty if the database is down, so the
    page still opens and its sign-in and sign-up buttons still work."""
    try:
        zones = query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name")
        cards = query_all("SELECT * FROM dbo.h28_ActiveBusinessCards ORDER BY business_name")
        ratings = {r["business_id"]: r for r in query_all("SELECT * FROM dbo.BusinessRatingsSummary")}
        categories = query_all("SELECT * FROM dbo.h28_ProductCategories ORDER BY business_count DESC, category")
    except pyodbc.Error:
        logger.warning("The landing page couldn't read the database", exc_info=True)
        return {"zones": [], "businesses": [], "categories": [], "stats": None}
    businesses = []
    for card in cards:
        rating = ratings.get(card["business_id"], {})
        businesses.append({**card, "avg_rating": rating.get("avg_rating"),
                           "ratings_count": rating.get("ratings_count") or 0})
    # Best rated first, then those with more ratings; unrated ones last.
    businesses.sort(key=lambda b: (b["avg_rating"] is None, -(b["avg_rating"] or 0), -b["ratings_count"]))
    fees = [z["delivery_fee"] for z in zones]
    stats = {
        "businesses": len(cards),
        "restaurants": sum(1 for c in cards if c["business_type"] == "Restaurant"),
        "pharmacies": sum(1 for c in cards if c["business_type"] == "Pharmacy"),
        "zones": len(zones),
        "min_fee": min(fees) if fees else None,
        "fastest": min((c["expected_delivery_time"] for c in cards), default=None),
    }
    return {"zones": zones, "businesses": businesses, "categories": categories, "stats": stats}


@router.get("/")
def landing_page(request: Request):
    return _signed_in_redirect(request) or _page(request, "public/landing.html", **_landing_data())


# ---------------------------------------------------------------------------------------------
# Sign in
# ---------------------------------------------------------------------------------------------

def _login_page(request: Request, flash: dict | None = None, username: str = ""):
    return _page(request, "auth/login.html", flash, username=username)


def _sign_in(request: Request, role: str, username: str) -> dict:
    """Put the user in the session, with the name the menus show."""
    user_id = int(query_scalar("SELECT dbo.h_GetUserId(?)", (username,)))
    session_user = {"user_id": user_id, "username": username, "role": role, "name": username}
    if role == "Admin":
        profile = query_one("SELECT * FROM dbo.h_AdminProfile(?)", (user_id,))
        if profile:
            session_user.update(name=profile["admin_name"], admin_role=profile["role"],
                                zone_id=profile["zone_id"], zone_name=profile["zone_name"])
    elif role == "Customer":
        profile = query_one("SELECT customer_name FROM dbo.h_CustomerProfile(?)", (user_id,))
        if profile:
            session_user["name"] = profile["customer_name"]
    elif role == "Rider":
        profile = query_one("SELECT rider_name FROM dbo.h_RiderProfile(?)", (user_id,))
        if profile:
            session_user["name"] = profile["rider_name"]
    elif role == "Partner":
        profile = query_one("SELECT partner_name FROM dbo.h28_PartnerProfile(?)", (user_id,))
        if profile:
            session_user["name"] = profile["partner_name"]
    request.session.pop("user", None)
    request.session["user"] = session_user
    return session_user


def _after_login_url(request: Request, role: str) -> str:
    """The page that sent the user to sign in, if it belongs to their role; else their home."""
    home = home_url_for(role)
    wanted = request.session.pop("after_login", None) or ""
    if wanted.startswith(home) and "//" not in wanted and "\\" not in wanted:
        return wanted
    return home


@router.get("/login")
def login_page(request: Request):
    # After signing up without being signed in automatically, the form opens with the username.
    prefill = request.session.pop("login_prefill", "")
    return _signed_in_redirect(request) or _login_page(request, username=prefill if isinstance(prefill, str) else "")


@router.post("/login")
def login(request: Request, username: str = Form(""), password: str = Form("")):
    name = username.strip()
    if not name or not password:
        return _login_page(request, _error("Enter your username and your password."), name)
    # A longer value would be cut to 30 characters by the database and could still match.
    if len(name) > ACCOUNT_LIMITS["username"] or len(password) > ACCOUNT_LIMITS["password"]:
        return _login_page(request, _error(WRONG_LOGIN), name)

    role = next((r for r, function in LOGIN_FUNCTIONS.items()
                 if query_scalar(f"SELECT dbo.{function}(?, ?)", (name, password))), None)
    if role is None:
        # The login functions return 0 both for wrong details and for an account that isn't Active.
        return _login_page(request, _error(WRONG_LOGIN), name)

    session_user = _sign_in(request, role, name)
    set_flash(request, f"Welcome back, {session_user['name']}!", "success")
    return RedirectResponse(url=_after_login_url(request, role), status_code=303)


@router.post("/logout")
@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    set_flash(request, "You have been signed out. See you soon!", "success")
    return RedirectResponse(url="/", status_code=303)


# ---------------------------------------------------------------------------------------------
# Sign up
# ---------------------------------------------------------------------------------------------

def _signup_form(request: Request, kind: str, flash: dict | None = None, form: dict | None = None):
    zones = query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name") \
        if kind == "rider" else []
    form = {key: value for key, value in (form or {}).items() if key != "password"}
    return _page(request, "auth/signup_form.html", flash, kind=kind, form=form, zones=zones)


def _account(form: dict) -> tuple[tuple | None, str | None]:
    """The account fields of a sign-up form, cleaned for Customer_Register, Partner_Register and
    Rider_Register (first, middle, last, username, password, email, phone, dob), or a message
    saying what to fix."""
    first, middle, last = _text(form["first_name"]), _text(form["middle_name"]), _text(form["last_name"])
    username, email, phone = _text(form["username"]), _text(form["email"]), _text(form["phone"])
    password = form["password"]
    if not (first and last and username and password and email):
        return None, "Fill in your first name, last name, username, password and email."
    for label, value in (("first name", first), ("middle name", middle), ("last name", last),
                         ("username", username), ("password", password), ("email", email)):
        limit = ACCOUNT_LIMITS[label]
        if value and len(value) > limit:
            return None, f"Your {label} can have at most {limit} characters, and it has {len(value)}. Shorten it."
    if re.search(r"\s", username):
        return None, "A username can't contain spaces."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return None, "Enter a valid email address, like name@example.com."
    if phone and not re.fullmatch(r"[0-9]{11}", phone):
        return None, "A phone number must have exactly 11 digits, like 01012345678. Or leave it empty."
    birth = None
    if form["dob"].strip():
        birth = _date(form["dob"])
        if birth is None:
            return None, "Enter your date of birth as a valid date, or leave it empty."
    return (first, middle, last, username, password, email, phone, birth), None


def _account_codes(values: tuple) -> dict:
    """The messages of the codes the three sign-up procedures share."""
    birth = values[7]
    return {
        -1: ("Your date of birth can't be in the future." if birth and birth > date.today()
             else "Check your details: first name, last name, username, password and email are required, "
                  "and a phone number needs exactly 11 digits."),
        -2: f"The username {values[3]} or the email {values[5]} {TAKEN}",
    }


def _signed_up(request: Request, role: str, username: str, password: str, next_step: str):
    """Sign the new account in through its login function, then open its home page."""
    function = LOGIN_FUNCTIONS[role]
    if not query_scalar(f"SELECT dbo.{function}(?, ?)", (username, password)):
        # Not expected right after signing up, but never leave the user stuck: offer the sign-in form.
        request.session["login_prefill"] = username
        set_flash(request, f"Your {role.lower()} account is ready. Sign in to continue.", "success")
        return RedirectResponse(url="/login", status_code=303)
    session_user = _sign_in(request, role, username)
    first = session_user["name"].split()[0]
    set_flash(request, f"Welcome to Node, {first}! Your {role.lower()} account is ready. {next_step}",
              "success")
    return RedirectResponse(url=home_url_for(role), status_code=303)


@router.get("/signup")
def signup_choose(request: Request):
    return _signed_in_redirect(request) or _page(request, "auth/signup_choose.html")


@router.get("/signup/{kind}")
def signup_form(request: Request, kind: str):
    if kind not in SIGNUP_KINDS:
        raise HTTPException(status_code=404)
    return _signed_in_redirect(request) or _signup_form(request, kind)


@router.post("/signup/customer")
def register_customer(
    request: Request,
    first_name: str = Form(""),
    middle_name: str = Form(""),
    last_name: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    dob: str = Form(""),
):
    form = dict(first_name=first_name, middle_name=middle_name, last_name=last_name, username=username,
                password=password, email=email, phone=phone, dob=dob)
    values, problem = _account(form)
    if problem:
        return _signup_form(request, "customer", _error(problem), form)
    rc = call_proc("Customer_Register", values)
    if rc == 0:
        return _signed_up(request, "Customer", values[3], values[4],
                          "Add your delivery address to see the restaurants and pharmacies near you.")
    return _signup_form(request, "customer", _error(get_error_message(rc, _account_codes(values))), form)


@router.post("/signup/partner")
def register_partner(
    request: Request,
    first_name: str = Form(""),
    middle_name: str = Form(""),
    last_name: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    dob: str = Form(""),
):
    form = dict(first_name=first_name, middle_name=middle_name, last_name=last_name, username=username,
                password=password, email=email, phone=phone, dob=dob)
    values, problem = _account(form)
    if problem:
        return _signup_form(request, "partner", _error(problem), form)
    rc = call_proc("Partner_Register", values)
    if rc == 0:
        return _signed_up(request, "Partner", values[3], values[4],
                          "Register your business below; an admin approves it before it goes live.")
    return _signup_form(request, "partner", _error(get_error_message(rc, _account_codes(values))), form)


@router.post("/signup/rider")
def register_rider(
    request: Request,
    first_name: str = Form(""),
    middle_name: str = Form(""),
    last_name: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    dob: str = Form(""),
    vehicle_type: str = Form(""),
    plate_no: str = Form(""),
    license_no: str = Form(""),
    zone_id: str = Form(""),
):
    form = dict(first_name=first_name, middle_name=middle_name, last_name=last_name, username=username,
                password=password, email=email, phone=phone, dob=dob, vehicle_type=vehicle_type,
                plate_no=plate_no, license_no=license_no, zone_id=zone_id)
    values, problem = _account(form)
    if problem:
        return _signup_form(request, "rider", _error(problem), form)
    vehicle, plate, license_no_ = _text(vehicle_type), _text(plate_no), _text(license_no)
    if not (vehicle and plate and license_no_):
        return _signup_form(request, "rider", _error("Fill in your vehicle type, plate number and license number."), form)
    for label, value, limit in (("vehicle type", vehicle, VEHICLE_MAX), ("plate number", plate, PLATE_MAX),
                                ("license number", license_no_, LICENSE_MAX)):
        if len(value) > limit:
            return _signup_form(request, "rider", _error(
                f"Your {label} can have at most {limit} characters, and it has {len(value)}."), form)
    zone = None
    if zone_id.strip().isdigit() and len(zone_id.strip()) < 10:
        zone = query_one("SELECT zone_id, zone_name FROM dbo.h_ZoneList WHERE zone_id = ?", (int(zone_id),))
    if zone is None:
        return _signup_form(request, "rider", _error("Choose the zone you will deliver in."), form)

    rc = call_proc("Rider_Register", values + (vehicle, plate, license_no_, zone["zone_id"]))
    if rc == 0:
        return _signed_up(request, "Rider", values[3], values[4],
                          f"You are available for deliveries in {zone['zone_name']} from now on.")
    codes = _account_codes(values)
    codes[-2] = (f"The username {values[3]}, the email {values[5]}, the plate number {plate} or the license "
                 f"number {license_no_} is already registered. Check them, or sign in if this account is yours.")
    return _signup_form(request, "rider", _error(get_error_message(rc, codes)), form)
