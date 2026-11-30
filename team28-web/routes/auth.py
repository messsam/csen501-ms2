from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import get_current_user, home_url_for, pop_flash, set_flash
from db import call_proc, query_all, query_one, query_scalar
from errors import get_error_message

router = APIRouter()

LOGIN_FUNCTIONS = {
    "Admin": "AdminLoginValidation",
    "Partner": "PartnerLoginValidation",
    "Rider": "RiderLoginValidation",
    "Customer": "CustomerLoginValidation",
}


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _is_valid_phone(phone: str) -> bool:
    return len(phone) == 11 and phone.isdigit()


@router.get("/")
def start_page(request: Request):
    user = get_current_user(request)
    if user:
        return RedirectResponse(url=home_url_for(user["role"]), status_code=303)

    zones = query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name")
    return request.app.state.templates.TemplateResponse(
    request,
    "auth/start.html",
        {
            "request": request,
            "user": None,
            "flash": pop_flash(request),
            "zones": zones,
        },
    )


@router.post("/login")
def login(
    request: Request,
    role: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
):
    if role not in LOGIN_FUNCTIONS:
        set_flash(request, "Please select a valid account type.", "error")
        return RedirectResponse(url="/", status_code=303)

    fn = LOGIN_FUNCTIONS[role]
    is_valid = query_scalar(f"SELECT dbo.{fn}(?, ?)", (username.strip(), password))
    if not is_valid:
        set_flash(request, "Wrong username or password.", "error")
        return RedirectResponse(url="/", status_code=303)

    user_id = query_scalar("SELECT dbo.h_GetUserId(?)", (username.strip(),))
    session_user = {
        "user_id": int(user_id),
        "username": username.strip(),
        "role": role,
        "name": username.strip(),
    }

    if role == "Admin":
        profile = query_one("SELECT * FROM dbo.h_AdminProfile(?)", (user_id,))
        if profile:
            session_user["name"] = profile["admin_name"]
            session_user["admin_role"] = profile["role"]
            session_user["zone_id"] = profile["zone_id"]
            session_user["zone_name"] = profile["zone_name"]
    elif role == "Customer":
        profile = query_one("SELECT * FROM dbo.h_CustomerProfile(?)", (user_id,))
        if profile:
            session_user["name"] = profile["customer_name"]
    elif role == "Rider":
        profile = query_one("SELECT * FROM dbo.h_RiderProfile(?)", (user_id,))
        if profile:
            session_user["name"] = profile["rider_name"]
    elif role == "Partner":
        row = query_one(
            "SELECT first_name + ' ' + last_name AS full_name FROM dbo.Users WHERE user_id = ?",
            (user_id,),
        )
        if row:
            session_user["name"] = row["full_name"]

    request.session["user"] = session_user
    set_flash(request, f"Welcome back, {session_user['name']}!", "success")
    return RedirectResponse(url=home_url_for(role), status_code=303)


@router.post("/register/customer")
def register_customer(
    request: Request,
    first_name: str = Form(...),
    middle_name: str = Form(""),
    last_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    dob: str = Form(""),
):
    phone = phone.strip()
    if not _is_valid_phone(phone):
        set_flash(request, "Phone number must be exactly 11 digits. Fix it and try again.", "error")
        return RedirectResponse(url="/", status_code=303)

    rc = call_proc(
        "Customer_Register",
        (
            first_name.strip(),
            _clean_optional(middle_name),
            last_name.strip(),
            username.strip(),
            password,
            email.strip(),
            phone,
            _clean_optional(dob),
        ),
    )
    if rc == 0:
        set_flash(request, "Customer account created! You can now sign in.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Check your details: required fields cannot be empty, phone must be 11 digits, and date of birth cannot be in the future.",
                -2: "That username or email is already registered. Choose another one.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/", status_code=303)


@router.post("/register/partner")
def register_partner(
    request: Request,
    first_name: str = Form(...),
    middle_name: str = Form(""),
    last_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    dob: str = Form(""),
):
    phone = phone.strip()
    if not _is_valid_phone(phone):
        set_flash(request, "Phone number must be exactly 11 digits. Fix it and try again.", "error")
        return RedirectResponse(url="/", status_code=303)

    rc = call_proc(
        "Partner_Register",
        (
            first_name.strip(),
            _clean_optional(middle_name),
            last_name.strip(),
            username.strip(),
            password,
            email.strip(),
            phone,
            _clean_optional(dob),
        ),
    )
    if rc == 0:
        set_flash(request, "Partner account created! Sign in to register your business.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Check your details: required fields cannot be empty, phone must be 11 digits, and date of birth cannot be in the future.",
                -2: "That username or email is already registered. Choose another one.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/", status_code=303)


@router.post("/register/rider")
def register_rider(
    request: Request,
    first_name: str = Form(...),
    middle_name: str = Form(""),
    last_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    dob: str = Form(""),
    vehicle_type: str = Form(...),
    plate_no: str = Form(...),
    license_no: str = Form(...),
    zone_id: int = Form(...),
):
    phone = phone.strip()
    if not _is_valid_phone(phone):
        set_flash(request, "Phone number must be exactly 11 digits. Fix it and try again.", "error")
        return RedirectResponse(url="/", status_code=303)

    rc = call_proc(
        "Rider_Register",
        (
            first_name.strip(),
            _clean_optional(middle_name),
            last_name.strip(),
            username.strip(),
            password,
            email.strip(),
            phone,
            _clean_optional(dob),
            vehicle_type.strip(),
            plate_no.strip(),
            license_no.strip(),
            zone_id,
        ),
    )
    if rc == 0:
        set_flash(request, "Rider account created! You can now sign in.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Check your details: all required fields must be filled, phone must be 11 digits, and select a valid zone.",
                -2: "That username, email, plate number, or license number is already registered. Use unique values.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/", status_code=303)


@router.post("/logout")
@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    set_flash(request, "You have been logged out.", "success")
    return RedirectResponse(url="/", status_code=303)