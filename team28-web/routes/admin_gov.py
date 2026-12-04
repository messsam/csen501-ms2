from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import pop_flash, require_role, set_flash
from db import call_proc, get_connection, query_all
from errors import get_error_message

router = APIRouter(prefix="/admin", tags=["Admin Governance"])


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _is_valid_phone(phone: str) -> bool:
    return len(phone) == 11 and phone.isdigit()


def _call_change_password(user_id: int, old_pw: str, new_pw: str, repeat_pw: str) -> int:
    """Call Change_Password which uses an @success BIT OUTPUT parameter."""
    sql = (
        "SET NOCOUNT ON; "
        "DECLARE @rc INT, @success BIT; "
        "EXEC @rc = dbo.Change_Password ?, ?, ?, ?, @success OUTPUT; "
        "SELECT @rc AS rc;"
    )
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, (user_id, old_pw, new_pw, repeat_pw))
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row and row[0] is not None else -1


@router.get("")
def admin_dashboard(
    request: Request,
    tab: str = "businesses",
    user: dict = Depends(require_role("Admin")),
):
    admin_id = user["user_id"]
    valid_tabs = {"businesses", "customers", "admins", "security"}
    active_tab = tab if tab in valid_tabs else "businesses"

    zones = query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name")

    businesses = query_all(
        """
        SELECT b.*,
               sb.suspension_reason,
               dbo.h_AdminCanManageBusiness(?, b.business_id) AS can_manage
        FROM dbo.allBusinessProfiles b
        LEFT JOIN dbo.h_SuspendedBusinesses sb ON sb.business_id = b.business_id
        ORDER BY CASE b.status
                   WHEN 'Pending' THEN 1
                   WHEN 'Active' THEN 2
                   WHEN 'Suspended' THEN 3
                   ELSE 4
                 END,
                 b.business_id
        """,
        (admin_id,),
    )

    customers = query_all(
        """
        SELECT c.*,
               dbo.h_AdminCanManageCustomer(?, c.customer_id) AS can_manage
        FROM dbo.h_CustomerList c
        ORDER BY c.customer_id
        """,
        (admin_id,),
    )

    blacklisted = query_all(
        "SELECT * FROM dbo.h_BlacklistedCustomers ORDER BY customer_id"
    )

    vouchers = query_all(
        """
        SELECT v.voucher_id,
               v.promo_code,
               v.customer_id,
               u.first_name + ' ' + u.last_name AS customer_name,
               u.username,
               v.is_percentage,
               v.amount,
               v.expiry_date
        FROM dbo.ActiveVouchers v
        JOIN dbo.Users u ON u.user_id = v.customer_id
        ORDER BY v.expiry_date ASC, v.voucher_id DESC
        """
    )

    admins = query_all(
        "SELECT * FROM dbo.h_AdminList ORDER BY CASE role WHEN 'Super Admin' THEN 1 ELSE 2 END, admin_id"
    )

    return request.app.state.templates.TemplateResponse(
        request,
        "admin_gov/dashboard.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "active_tab": active_tab,
            "zones": zones,
            "businesses": businesses,
            "customers": customers,
            "blacklisted": blacklisted,
            "vouchers": vouchers,
            "admins": admins,
        },
    )


# ---------------------------------------------------------------------------
# Business Governance (4.4.b - 4.4.e)
# ---------------------------------------------------------------------------

@router.post("/businesses/{business_id}/approve")
def approve_business(
    business_id: int,
    request: Request,
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Approve_Business", (business_id, user["user_id"]))
    if rc == 0:
        set_flash(request, f"Business #{business_id} has been approved and is now Active.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "That business does not exist.",
                -3: "You do not have permission to manage businesses outside your assigned zone.",
                -4: "Only Pending businesses can be approved.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=businesses", status_code=303)


@router.post("/businesses/{business_id}/reject")
def reject_business(
    business_id: int,
    request: Request,
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Reject_Business", (business_id, user["user_id"]))
    if rc == 0:
        set_flash(request, f"Business #{business_id} has been rejected.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "That business does not exist.",
                -3: "You do not have permission to manage businesses outside your assigned zone.",
                -4: "Only Pending businesses can be rejected.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=businesses", status_code=303)


@router.post("/businesses/{business_id}/suspend")
def suspend_business(
    business_id: int,
    request: Request,
    reason: str = Form(...),
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Suspend_Business", (business_id, user["user_id"], reason.strip()))
    if rc == 0:
        set_flash(
            request,
            f"Business #{business_id} has been suspended and unpicked orders were cancelled/refunded.",
            "success",
        )
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Please provide a valid business and a non-empty suspension reason.",
                -3: "You do not have permission to manage businesses outside your assigned zone.",
                -4: "Only Active businesses can be suspended.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=businesses", status_code=303)


@router.post("/businesses/{business_id}/reinstate")
def reinstate_business(
    business_id: int,
    request: Request,
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Reinstate_Business", (business_id, user["user_id"]))
    if rc == 0:
        set_flash(request, f"Business #{business_id} has been reinstated to Active.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "That business does not exist.",
                -3: "Only Super Admins can reinstate suspended businesses.",
                -4: "Only Suspended businesses can be reinstated.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=businesses", status_code=303)


# ---------------------------------------------------------------------------
# Customer Governance & Vouchers (4.4.i - 4.4.k)
# ---------------------------------------------------------------------------

@router.post("/customers/{customer_id}/blacklist")
def blacklist_customer(
    customer_id: int,
    request: Request,
    reason: str = Form(...),
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Blacklist_Customer", (customer_id, user["user_id"], reason.strip()))
    if rc == 0:
        set_flash(
            request,
            f"Customer #{customer_id} has been blacklisted, active orders cancelled/refunded, and unused vouchers removed.",
            "success",
        )
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Please select a valid customer and enter a non-empty blacklist reason.",
                -3: "You can only blacklist customers with an address in your assigned zone.",
                -4: "This customer is already blacklisted.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=customers", status_code=303)


@router.post("/customers/{customer_id}/lift-blacklist")
def lift_blacklist(
    customer_id: int,
    request: Request,
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Lift_Customer_Blacklist", (customer_id, user["user_id"]))
    if rc == 0:
        set_flash(request, f"Blacklist lifted for Customer #{customer_id}. Account is now Active.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -3: "Only the exact admin who blacklisted this customer can lift the blacklist.",
                -4: "This customer is not currently blacklisted.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=customers", status_code=303)


@router.post("/vouchers/issue")
def issue_voucher(
    request: Request,
    customer_id: int = Form(...),
    promo_code: str = Form(...),
    is_percentage: int = Form(...),
    amount: float = Form(...),
    expiry_date: str = Form(...),
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc(
        "Issue_Voucher",
        (
            customer_id,
            promo_code.strip(),
            1 if is_percentage == 1 else 0,
            amount,
            expiry_date,
            user["user_id"],
        ),
    )
    if rc == 0:
        set_flash(request, f"Voucher '{promo_code.strip()}' issued to Customer #{customer_id}.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Invalid voucher details: check customer, positive amount (1–100 if percentage), and non-past expiry date.",
                -2: "That promo code already exists. Choose a unique code.",
                -3: "Cannot issue a voucher to a blacklisted customer (or invalid admin account).",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=customers", status_code=303)


# ---------------------------------------------------------------------------
# Admin Accounts Management (4.4.a & 4.4.h)
# ---------------------------------------------------------------------------

@router.post("/admins/create")
def create_admin(
    request: Request,
    first_name: str = Form(...),
    middle_name: str = Form(""),
    last_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(...),
    phone: str = Form(""),
    dob: str = Form(""),
    role: str = Form(...),
    zone_id: str = Form(""),
    user: dict = Depends(require_role("Admin")),
):
    cleaned_phone = _clean_optional(phone)
    if cleaned_phone and not _is_valid_phone(cleaned_phone):
        set_flash(request, "Phone number must be exactly 11 digits (or leave it blank).", "error")
        return RedirectResponse(url="/admin?tab=admins", status_code=303)

    parsed_zone_id = int(zone_id) if zone_id.strip() else None

    rc = call_proc(
        "Create_Admin",
        (
            first_name.strip(),
            _clean_optional(middle_name),
            last_name.strip(),
            username.strip(),
            password,
            email.strip(),
            cleaned_phone,
            _clean_optional(dob),
            role.strip(),
            parsed_zone_id,
            user["user_id"],
        ),
    )
    if rc == 0:
        set_flash(request, f"Admin '{username.strip()}' ({role}) created successfully.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Invalid admin details: Super Admins must have no zone, Zone Admins must have a valid zone, and phone/DOB must be valid.",
                -2: "That username or email is already registered.",
                -3: "Only Super Admins can create new admin accounts.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=admins", status_code=303)


@router.post("/admins/assign-zone")
def assign_admin_zone(
    request: Request,
    admin_id: int = Form(...),
    zone_id: int = Form(...),
    user: dict = Depends(require_role("Admin")),
):
    rc = call_proc("Assign_Admin_Zone", (admin_id, zone_id, user["user_id"]))
    if rc == 0:
        set_flash(request, f"Zone updated for Admin #{admin_id}.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Select a valid Zone Admin and an existing zone.",
                -3: "Only Super Admins can assign or change admin zones.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=admins", status_code=303)


# ---------------------------------------------------------------------------
# Change Password (4.3.h)
# ---------------------------------------------------------------------------

@router.post("/password")
def change_password(
    request: Request,
    old_password: str = Form(...),
    new_password: str = Form(...),
    new_password_repeat: str = Form(...),
    user: dict = Depends(require_role("Admin")),
):
    rc = _call_change_password(
        user["user_id"],
        old_password,
        new_password,
        new_password_repeat,
    )
    if rc == 0:
        set_flash(request, "Password updated successfully.", "success")
    else:
        msg = get_error_message(
            rc,
            {
                -1: "Could not update password: check that your current password is right, the new passwords match, and the new password differs from the old one.",
            },
        )
        set_flash(request, msg, "error")
    return RedirectResponse(url="/admin?tab=security", status_code=303)