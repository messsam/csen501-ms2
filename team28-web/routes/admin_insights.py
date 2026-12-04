"""
Spec 3.3: admin zones and platform insights, for any signed-in admin ("Zones & insights" in the menu).

  /admin/insights           3.3.b  every zone with its delivery fee; Super Admins create zones and change fees
  /admin/insights/compare   3.3.c  which zone is strongest and which needs help, for a date range
  /admin/insights/revenue   3.3.d  where one day's money came from and what the platform earned
  /admin/insights/riders    3.3.e  the best riders of a period, and who is falling behind
  /admin/insights/market    3.3.f  what sells most, and which businesses customers love or avoid

3.3.a, the platform dashboard, is on the admin home page: platform_health() reads its data, and
routes/admin_gov.py shows it with templates/admin_insights/_health.html. admin_gov.py also uses
refresh_admin_profile(), so the two admin modules import in one direction only.

Every number comes from the view or function the spec names under "Uses". This module only merges
rows by their IDs, adds rows up for totals and orders them for display; each page states the rule
behind its ranking.
"""
import re
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from auth_utils import pop_flash, require_role, require_super_admin, set_flash
from db import call_proc, query_all, query_one
from errors import get_error_message

router = APIRouter(prefix="/admin/insights", tags=["Admin Insights"])
require_admin = require_role("Admin")

ZONE_NAME_MAX = 50  # Zone.zone_name is VARCHAR(50): a longer name would be cut off silently
SUPER_ONLY = "Only a Super Admin can do this. Sign in with a Super Admin account."


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------

def _render(request: Request, page: str, user: dict, flash: dict | None = None, **context):
    """Render admin_insights/<page>. A failed form passes its error as `flash` and re-renders."""
    refresh_admin_profile(request, user)
    pending = pop_flash(request)
    context.update(request=request, user=user, flash=flash or pending,
                   is_super=user.get("admin_role") == "Super Admin")
    return request.app.state.templates.TemplateResponse(request, f"admin_insights/{page}", context)


def refresh_admin_profile(request: Request, user: dict) -> dict | None:
    """The admin's h_AdminProfile row (name, role, zone). The session copy is updated from it, because
    a Super Admin may have moved this Zone Admin to another zone since they signed in, and the menu
    shows the zone. routes/admin_gov.py uses this too."""
    profile = query_one("SELECT * FROM dbo.h_AdminProfile(?)", (user["user_id"],))
    if profile:
        user.update(name=profile["admin_name"], admin_role=profile["role"],
                    zone_id=profile["zone_id"], zone_name=profile["zone_name"])
        request.session["user"] = user
    return profile


def _error(message: str) -> dict:
    return {"message": message, "category": "error"}


def _redirect(request: Request, url: str, message: str):
    set_flash(request, message, "success")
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
    """An amount like 20, 22.5 or -3 (at most 2 decimals), or None when it isn't a number.
    A negative amount is passed on, so the procedure's own rule rejects it (code -1)."""
    text = (value or "").strip()
    if not re.fullmatch(r"-?[0-9]{1,8}(\.[0-9]{1,2})?", text):
        return None
    return Decimal(text)


def _egp(amount) -> str:
    return f"{amount or 0:,.2f} EGP"


def _count(n: int, word: str, plural: str | None = None) -> str:
    """'1 order', '3 orders'."""
    return f"{n} {word if n == 1 else plural or word + 's'}"


def _day(value: date) -> str:
    return value.strftime("%d %b %Y")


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


def _quick_ranges() -> list[dict]:
    """Shortcuts under a date range form."""
    today = date.today()
    return [
        {"label": "This year", "start": date(today.year, 1, 1), "end": today},
        {"label": "Last 90 days", "start": today - timedelta(days=89), "end": today},
        {"label": "Last 30 days", "start": today - timedelta(days=29), "end": today},
    ]


def _bars(rows: list[dict], value, text, label, sub=None, detail=None, highlight=()) -> list[dict]:
    """Rows of a bar chart in the given order. Each bar's length is its value as a fraction of the
    largest value; `value`, `text`, `label`, `sub` and `detail` read a row."""
    values = [value(row) for row in rows]
    top = max((v for v in values if v is not None), default=0)
    bars = []
    for row, v in zip(rows, values):
        fraction = float(v) / float(top) if v and top else 0.0
        bars.append({
            "label": label(row),
            "sub": sub(row) if sub else "",
            "text": text(row),
            "fraction": f"{fraction:.4f}",
            "detail": detail(row) if detail else "",
            "highlight": label(row) in highlight,
        })
    return bars


# ---------------------------------------------------------------------------------------------
# 3.3.a Platform dashboard (shown on the admin home page)
# ---------------------------------------------------------------------------------------------

def platform_health() -> dict:
    """Today's numbers (Platform_Health_Snapshot) and the orders whose totals don't add up
    (Reconcile_Order_Totals), for templates/admin_insights/_health.html."""
    snapshot = query_one("SELECT * FROM dbo.Platform_Health_Snapshot()") or {}
    mismatches = query_all("SELECT * FROM dbo.Reconcile_Order_Totals() ORDER BY order_id")
    for row in mismatches:
        row["problems"] = _mismatch_problems(row)
    return {"snapshot": snapshot, "mismatches": mismatches, "today": date.today()}


def _mismatch_problems(row: dict) -> list[str]:
    """Which of the function's comparisons failed for this order, in words."""
    problems = []
    if row["order_total"] != row["expected_total"]:
        problems.append("Its total isn't its parts plus delivery fees minus the discount.")
    if row["payment_amount"] is None:
        problems.append("It has no payment.")
    elif row["payment_amount"] != row["order_total"]:
        problems.append("Its payment isn't equal to its total.")
    return problems


# ---------------------------------------------------------------------------------------------
# 3.3.b Zones
# ---------------------------------------------------------------------------------------------

def _zone_rows() -> list[dict]:
    """h_ZoneList with each zone's Active businesses (BusinessesPerZone) and its Zone Admins."""
    zones = query_all("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList ORDER BY zone_name")
    businesses = {row["zone_id"]: row["business_count"]
                  for row in query_all("SELECT zone_id, business_count FROM dbo.BusinessesPerZone")}
    zone_admins = query_all("SELECT admin_name, zone_name FROM dbo.h_AdminList "
                            "WHERE role = 'Zone Admin' ORDER BY admin_name")
    for zone in zones:
        zone["business_count"] = businesses.get(zone["zone_id"], 0)
        zone["admins"] = [a["admin_name"] for a in zone_admins if a["zone_name"] == zone["zone_name"]]
    return zones


def _zones_page(request: Request, user: dict, flash: dict | None = None,
                form: dict | None = None, fee_form: dict | None = None):
    return _render(request, "zones.html", user, flash, zones=_zone_rows(),
                   form=form or {}, fee_form=fee_form or {})


@router.get("")
def zones_page(request: Request, user: dict = Depends(require_admin)):
    return _zones_page(request, user)


@router.post("/zones/create")
def create_zone(
    request: Request,
    zone_name: str = Form(""),
    delivery_fee: str = Form(""),
    user: dict = Depends(require_super_admin),
):
    form = {"zone_name": zone_name, "delivery_fee": delivery_fee}
    name = _text(zone_name)
    fee = _amount(delivery_fee)
    if not name:
        return _zones_page(request, user, _error("Enter the new zone's name."), form)
    if len(name) > ZONE_NAME_MAX:
        return _zones_page(request, user, _error(
            f"A zone name can have at most {ZONE_NAME_MAX} characters, and this one has {len(name)}. "
            "Shorten it."), form)
    if fee is None:
        return _zones_page(request, user, _error(
            "Enter the delivery fee in EGP as a number, like 20 or 22.50 (0 for free delivery)."), form)

    rc = call_proc("Create_Zone", (name, fee, user["user_id"]))
    if rc == 0:
        return _redirect(request, "/admin/insights",
                         f"The zone {name} was created with a delivery fee of {_egp(fee)}. It now appears "
                         "in every zone list, so customers, businesses and riders can choose it.")
    message = get_error_message(rc, {
        -1: ("A delivery fee can't be negative. Enter 0 for free delivery or a positive amount."
             if fee < 0 else "Enter the zone's name and a delivery fee of 0 EGP or more."),
        -2: f"A zone named {name} already exists. Choose a different name.",
        -3: SUPER_ONLY,
    })
    return _zones_page(request, user, _error(message), form)


@router.post("/zones/fee")
def update_zone_fee(
    request: Request,
    zone_id: str = Form(""),
    new_fee: str = Form(""),
    user: dict = Depends(require_super_admin),
):
    zid = _to_int(zone_id)
    zone = query_one("SELECT zone_id, zone_name, delivery_fee FROM dbo.h_ZoneList WHERE zone_id = ?",
                     (zid,)) if zid is not None else None
    if zone is None:
        return _zones_page(request, user, _error(
            "That zone isn't in the list anymore. Reload the page and choose the zone again."))
    fee_form = {"zone_id": zid, "new_fee": new_fee}
    fee = _amount(new_fee)
    if fee is None:
        return _zones_page(request, user, _error(
            f"Enter the new fee of {zone['zone_name']} in EGP as a number, like 20 or 22.50 "
            "(0 for free delivery)."), fee_form=fee_form)

    rc = call_proc("Update_Zone_Fee", (zid, fee, user["user_id"]))
    if rc == 0:
        if fee == zone["delivery_fee"]:
            message = f"The delivery fee of {zone['zone_name']} stays {_egp(fee)}: that was already its fee."
        else:
            message = (f"The delivery fee of {zone['zone_name']} is now {_egp(fee)} (it was "
                       f"{_egp(zone['delivery_fee'])}). It applies to checkouts from now on; orders "
                       "already placed keep the fee they were charged.")
        return _redirect(request, "/admin/insights", message)
    message = get_error_message(rc, {
        -1: ("A delivery fee can't be negative. Enter 0 for free delivery or a positive amount."
             if fee < 0 else f"{zone['zone_name']} doesn't exist anymore. Reload the page."),
        -3: SUPER_ONLY,
    })
    return _zones_page(request, user, _error(message), fee_form=fee_form)


# ---------------------------------------------------------------------------------------------
# 3.3.c Zone comparison
# ---------------------------------------------------------------------------------------------

@router.get("/compare")
def compare_zones(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    user: dict = Depends(require_admin),
):
    start, end, problem = _date_range(from_date, to_date)
    zones = query_all("SELECT zone_id, zone_name FROM dbo.h_ZoneList ORDER BY zone_name")
    businesses = {row["zone_id"]: row["business_count"]
                  for row in query_all("SELECT zone_id, business_count FROM dbo.BusinessesPerZone")}
    deliveries = {row["zone_id"]: row for row in query_all(
        "SELECT zone_id, delivery_count, avg_tracking_time FROM dbo.ZoneDeliveryPerformance")}

    rows = []
    for zone in zones:
        report = query_one(
            "SELECT number_of_orders, avg_order_total, platform_commission FROM dbo.ZoneOrderReport(?, ?, ?)",
            (zone["zone_id"], start, end)) or {}
        performance = deliveries.get(zone["zone_id"], {})
        rows.append({
            "zone_name": zone["zone_name"],
            "orders": report.get("number_of_orders") or 0,
            "avg_order": report.get("avg_order_total"),
            "commission": report.get("platform_commission") or Decimal("0"),
            "businesses": businesses.get(zone["zone_id"], 0),
            "deliveries": performance.get("delivery_count") or 0,
            "avg_time": performance.get("avg_tracking_time"),
        })

    # Strongest first: the most platform commission in the period, then the most orders, then the
    # most Active businesses. Equal zones stay in name order (the sort is stable).
    rows.sort(key=lambda r: (r["commission"], r["orders"], r["businesses"]), reverse=True)
    any_orders = any(r["orders"] for r in rows)
    strongest = rows[0] if rows and any_orders else None
    needs_help = rows[-1] if len(rows) > 1 and any_orders else None

    def detail(r):
        avg = f", average order {_egp(r['avg_order'])}" if r["avg_order"] is not None else ""
        speed = (f"{_count(r['deliveries'], 'delivery', 'deliveries')} averaging {r['avg_time']:.1f} min"
                 if r["avg_time"] is not None else "no deliveries yet")
        return (f"{r['zone_name']}: {_count(r['orders'], 'order')}{avg}, {_egp(r['commission'])} commission; "
                f"{_count(r['businesses'], 'Active business', 'Active businesses')}; {speed} (all time)")

    def zone_label(r):
        return r["zone_name"]

    marked = {r["zone_name"] for r in (strongest, needs_help) if r}
    panels = [
        {"caption": "Orders", "note": "in this period",
         "bars": _bars(rows, lambda r: r["orders"], lambda r: str(r["orders"]), zone_label,
                       detail=detail, highlight=marked)},
        {"caption": "Platform commission", "note": "in this period",
         "bars": _bars(rows, lambda r: r["commission"], lambda r: _egp(r["commission"]), zone_label,
                       detail=detail, highlight=marked)},
        {"caption": "Active businesses", "note": "now",
         "bars": _bars(rows, lambda r: r["businesses"], lambda r: str(r["businesses"]), zone_label,
                       detail=detail, highlight=marked)},
        {"caption": "Average delivery time", "note": "all time · shorter is better",
         "bars": _bars(rows, lambda r: r["avg_time"],
                       lambda r: f"{r['avg_time']:.1f} min" if r["avg_time"] is not None else "No deliveries",
                       zone_label, detail=detail, highlight=marked)},
    ]
    return _render(request, "compare.html", user, _error(problem) if problem else None,
                   rows=rows, panels=panels, strongest=strongest, needs_help=needs_help,
                   start=start, end=end, quick_ranges=_quick_ranges())


# ---------------------------------------------------------------------------------------------
# 3.3.d Revenue of a day
# ---------------------------------------------------------------------------------------------

@router.get("/revenue")
def revenue_of_a_day(request: Request, report_date: str = "", user: dict = Depends(require_admin)):
    # Days with orders (our helper h28_OrderDays): the page opens on the latest one.
    days = query_all("SELECT order_day, number_of_orders FROM dbo.h28_OrderDays ORDER BY order_day DESC")
    chosen, problem = None, None
    if report_date.strip():
        try:
            chosen = date.fromisoformat(report_date.strip())
        except ValueError:
            problem = "Choose a valid date. Showing the latest day with orders instead."
    if chosen is None:
        chosen = days[0]["order_day"] if days else date.today()

    rows = query_all("SELECT * FROM dbo.Daily_Revenue_Report(?) "
                     "ORDER BY gross_sales DESC, zone_name, business_type", (chosen,))
    totals = {key: sum((row[key] for row in rows), Decimal("0"))
              for key in ("gross_sales", "delivery_fees", "platform_commission")}
    totals["number_of_suborders"] = sum(row["number_of_suborders"] for row in rows)
    bars = _bars(
        rows,
        value=lambda r: r["gross_sales"],
        text=lambda r: _egp(r["gross_sales"]),
        label=lambda r: f"{r['zone_name']} · {r['business_type']}",
        detail=lambda r: (f"{r['zone_name']}, {r['business_type']}: "
                          f"{_count(r['number_of_suborders'], 'order part')}, {_egp(r['gross_sales'])} in sales, "
                          f"{_egp(r['delivery_fees'])} in delivery fees, "
                          f"{_egp(r['platform_commission'])} commission"),
    )
    return _render(request, "revenue.html", user, _error(problem) if problem else None,
                   day=chosen, rows=rows, totals=totals, bars=bars, days=days[:14],
                   previous_day=chosen - timedelta(days=1), next_day=chosen + timedelta(days=1))


# ---------------------------------------------------------------------------------------------
# 3.3.e Riders
# ---------------------------------------------------------------------------------------------

@router.get("/riders")
def riders(request: Request, from_date: str = "", to_date: str = "", user: dict = Depends(require_admin)):
    start, end, problem = _date_range(from_date, to_date)
    top = query_all("SELECT rider_rank, rider_id, rider_name, completed_delivery_count "
                    "FROM dbo.TopRiders(?, ?) ORDER BY rider_rank", (start, end))
    everyone = query_all("SELECT rider_id, rider_name, zone_name, completed_deliveries, avg_rating "
                         "FROM dbo.RiderPerformanceSummary")
    # Weakest first: riders nobody has rated yet, then the lowest average rating, then the fewest
    # completed deliveries.
    everyone.sort(key=lambda r: (r["avg_rating"] is not None, r["avg_rating"] or 0,
                                 r["completed_deliveries"], r["rider_name"]))
    by_id = {r["rider_id"]: r for r in everyone}

    def detail(r):
        info = by_id.get(r["rider_id"], {})
        rating = (f"rated {info['avg_rating']:.2f} out of 5" if info.get("avg_rating") is not None
                  else "not rated yet")
        done = _count(r["completed_delivery_count"], "delivery", "deliveries")
        return (f"{r['rider_name']} ({info.get('zone_name', 'no zone')}): {done} completed between "
                f"{_day(start)} and {_day(end)}; {rating}")

    bars = _bars(
        top,
        value=lambda r: r["completed_delivery_count"],
        text=lambda r: _count(r["completed_delivery_count"], "delivery", "deliveries"),
        label=lambda r: f"{r['rider_rank']}. {r['rider_name']}",
        sub=lambda r: by_id.get(r["rider_id"], {}).get("zone_name", ""),
        detail=detail,
    )
    return _render(request, "riders.html", user, _error(problem) if problem else None,
                   top=top, bars=bars, everyone=everyone, weakest=everyone[0] if everyone else None,
                   start=start, end=end, quick_ranges=_quick_ranges())


# ---------------------------------------------------------------------------------------------
# 3.3.f Market
# ---------------------------------------------------------------------------------------------

@router.get("/market")
def market(request: Request, user: dict = Depends(require_admin)):
    # The view picks its top 10 by units sold, then product ID: list them in that order.
    products = query_all("SELECT product_id, product_name, business_name, business_type, units_sold, "
                         "total_revenue FROM dbo.TopSellingProducts ORDER BY units_sold DESC, product_id")
    ratings = query_all("SELECT business_id, business_name, avg_rating, ratings_count "
                        "FROM dbo.BusinessRatingsSummary")
    # BusinessRatingsSummary includes Pending, Suspended and Rejected businesses: show each one's status.
    profiles = {row["business_id"]: row for row in query_all(
        "SELECT business_id, business_type, zone_name, status FROM dbo.allBusinessProfiles")}
    for row in ratings:
        profile = profiles.get(row["business_id"], {})
        row.update(business_type=profile.get("business_type"), zone_name=profile.get("zone_name"),
                   status=profile.get("status"))
    # Best to worst: the highest average rating, then the most ratings.
    rated = sorted((r for r in ratings if r["avg_rating"] is not None),
                   key=lambda r: (-r["avg_rating"], -r["ratings_count"], r["business_name"]))
    unrated = sorted((r for r in ratings if r["avg_rating"] is None), key=lambda r: r["business_name"])

    bars = _bars(
        products,
        value=lambda r: r["units_sold"],
        text=lambda r: _count(r["units_sold"], "unit"),
        label=lambda r: r["product_name"],
        sub=lambda r: r["business_name"],
        detail=lambda r: (f"{r['product_name']} from {r['business_name']} ({r['business_type']}): "
                          f"{r['units_sold']} sold for {_egp(r['total_revenue'])}"),
    )
    return _render(request, "market.html", user, products=products, bars=bars, rated=rated,
                   unrated=unrated, loved=rated[0] if rated else None,
                   avoided=rated[-1] if len(rated) > 1 else None)
