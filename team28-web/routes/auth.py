"""
The start page (3.1.c): sign in for every user type, and sign up for customers (3.5.a), partners
(3.4.a) and riders (3.4.e). Admins only sign in: a Super Admin creates admin accounts (3.2.d).

A failed sign-in or sign-up shows the start page again on the same tab, with everything the user
typed except the password, and a message that says what to fix. After signing up, the sign-in form
is filled in with the new account's type and username.
"""
import re
from datetime import date

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import get_current_user, home_url_for, pop_flash, set_flash
from db import call_proc, query_all, query_one, query_scalar
from errors import get_error_message

router = APIRouter()

LOGIN_FUNCTIONS = {
    "Customer": "CustomerLoginValidation",
    "Partner": "PartnerLoginValidation",
    "Rider": "RiderLoginValidation",
    "Admin": "AdminLoginValidation",
}
# Column sizes: the database cuts longer text off without an error, so check them first.
ACCOUNT_LIMITS = {"first name": 30, "middle name": 30, "last name": 30, "username": 30, "password": 30, "email": 100}
VEHICLE_MAX, PLATE_MAX, LICENSE_MAX = 30, 15, 20
WRONG_LOGIN = "Wrong username or password. Check both, and that the account type is right, then try again."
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


def _start_page(request: Request, tab: str = "login", flash: dict | None = None,
                login: dict | None = None, forms: dict | None = None):
    """The start page. `login` refills the sign-in form; `forms` refills a sign-up form by tab."""
    zones = query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name")
    pending = pop_flash(request)
    return request.app.state.templates.TemplateResponse(
        request,
        "auth/start.html",
        {
            "request": request,
            "user": None,
            "flash": flash or pending,
            "zones": zones,
            "tab": tab,
            "login": login or {},
            "forms": forms or {},
            "today": date.today(),
        },
    )


@router.get("/")
def start_page(request: Request):
    user = get_current_user(request)
    if user:
        return RedirectResponse(url=home_url_for(user["role"]), status_code=303)
    # After signing up, the sign-in form opens filled in with the new account.
    return _start_page(request, login=request.session.pop("login_prefill", None))


# ---------------------------------------------------------------------------------------------
# Sign in
# ---------------------------------------------------------------------------------------------

@router.post("/login")
def login(
    request: Request,
    role: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
):
    name = username.strip()
    kept = {"role": role, "username": name}
    if role not in LOGIN_FUNCTIONS:
        return _start_page(request, "login", _error("Choose your account type: Customer, Partner, Rider or Admin."), kept)
    if not name or not password:
        return _start_page(request, "login", _error("Enter your username and your password."), kept)
    # A longer value would be cut to 30 characters by the database and could still match.
    if len(name) > ACCOUNT_LIMITS["username"] or len(password) > ACCOUNT_LIMITS["password"]:
        return _start_page(request, "login", _error(WRONG_LOGIN), kept)

    if not query_scalar(f"SELECT dbo.{LOGIN_FUNCTIONS[role]}(?, ?)", (name, password)):
        # The login functions return 0 both for wrong details and for an account that isn't Active.
        return _start_page(request, "login", _error(WRONG_LOGIN), kept)

    user_id = int(query_scalar("SELECT dbo.h_GetUserId(?)", (name,)))
    session_user = {"user_id": user_id, "username": name, "role": role, "name": name}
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

    request.session["user"] = session_user
    set_flash(request, f"Welcome back, {session_user['name']}!", "success")
    return RedirectResponse(url=home_url_for(role), status_code=303)


@router.post("/logout")
@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    set_flash(request, "You have been logged out.", "success")
    return RedirectResponse(url="/", status_code=303)


# ---------------------------------------------------------------------------------------------
# Sign up
# ---------------------------------------------------------------------------------------------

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


def _signed_up(request: Request, role: str, username: str, message: str):
    request.session["login_prefill"] = {"role": role, "username": username}
    set_flash(request, message, "success")
    return RedirectResponse(url="/", status_code=303)


def _sign_up_failed(request: Request, tab: str, form: dict, message: str):
    form = {key: value for key, value in form.items() if key != "password"}
    return _start_page(request, tab, _error(message), forms={tab: form})


def _account_codes(values: tuple) -> dict:
    """The messages of the codes the three sign-up procedures share."""
    birth = values[7]
    return {
        -1: ("Your date of birth can't be in the future." if birth and birth > date.today()
             else "Check your details: first name, last name, username, password and email are required, "
                  "and a phone number needs exactly 11 digits."),
        -2: f"The username {values[3]} or the email {values[5]} {TAKEN}",
    }


@router.post("/register/customer")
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
        return _sign_up_failed(request, "customer", form, problem)
    rc = call_proc("Customer_Register", values)
    if rc == 0:
        return _signed_up(request, "Customer", values[3],
                          f"Your customer account is ready, {values[0]}. Sign in below, then add your address "
                          "to start ordering.")
    return _sign_up_failed(request, "customer", form, get_error_message(rc, _account_codes(values)))


@router.post("/register/partner")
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
        return _sign_up_failed(request, "partner", form, problem)
    rc = call_proc("Partner_Register", values)
    if rc == 0:
        return _signed_up(request, "Partner", values[3],
                          f"Your partner account is ready, {values[0]}. Sign in below, then register your business "
                          "for an admin to approve.")
    return _sign_up_failed(request, "partner", form, get_error_message(rc, _account_codes(values)))


@router.post("/register/rider")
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
        return _sign_up_failed(request, "rider", form, problem)
    vehicle, plate, license_no_ = _text(vehicle_type), _text(plate_no), _text(license_no)
    if not (vehicle and plate and license_no_):
        return _sign_up_failed(request, "rider", form, "Fill in your vehicle type, plate number and license number.")
    for label, value, limit in (("vehicle type", vehicle, VEHICLE_MAX), ("plate number", plate, PLATE_MAX),
                                ("license number", license_no_, LICENSE_MAX)):
        if len(value) > limit:
            return _sign_up_failed(request, "rider", form,
                                   f"Your {label} can have at most {limit} characters, and it has {len(value)}.")
    zone = None
    if zone_id.strip().isdigit():
        zone = query_one("SELECT zone_id, zone_name FROM dbo.h_ZoneList WHERE zone_id = ?", (int(zone_id),))
    if zone is None:
        return _sign_up_failed(request, "rider", form, "Choose the zone you will deliver in.")

    rc = call_proc("Rider_Register", values + (vehicle, plate, license_no_, zone["zone_id"]))
    if rc == 0:
        return _signed_up(request, "Rider", values[3],
                          f"Your rider account is ready, {values[0]}. Sign in below: you are available for "
                          f"deliveries in {zone['zone_name']} from now on.")
    codes = _account_codes(values)
    codes[-2] = (f"The username {values[3]}, the email {values[5]}, the plate number {plate} or the license "
                 f"number {license_no_} is already registered. Check them, or sign in if this account is yours.")
    return _sign_up_failed(request, "rider", form, get_error_message(rc, codes))
