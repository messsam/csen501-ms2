"""
Spec 3.6: customer browsing, orders and feedback.

Routes:
    3.6.a  GET  /customer/browse                                             search & browse by category
           GET  /customer/browse/suggest?q=...                               suggestions while typing (JSON)
           GET  /customer/browse/business/{business_id}                      business details & products
    3.6.b  GET  /customer/browse/favorites                                   favorites & recommendations
           POST /customer/browse/favorites/toggle                            toggle favorite business/product
    3.6.c  GET  /customer/browse/orders                                      order history & ETA summary
           GET  /customer/browse/orders/{order_id}                           order tracking & part ETAs
    3.6.d  POST /customer/browse/orders/{order_id}/cancel                    cancel order (with refund)
           POST /customer/browse/orders/{order_id}/reorder                   reorder to an address
    3.6.e  POST /customer/browse/orders/{order_id}/suborders/{sub_id}/feedback    submit business feedback
           POST /customer/browse/orders/{order_id}/suborders/{sub_id}/rate-rider  rate rider

Every action calls the Milestone 2 procedure/function/view under "Uses" or our read-only
Team_28.sql helpers. The customer's own ID comes from the session, and ownership is verified
before calling procedures that don't check it themselves.
"""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
import pyodbc

from auth_utils import get_current_user, pop_flash, require_role, set_flash
from db import call_proc, query_all, query_one, query_scalar
from errors import get_error_message

router = APIRouter(prefix="/customer/browse", tags=["Customer Browsing & Orders"])
require_customer = require_role("Customer")

KEYWORD_MAX = 100        # Search_Platform @keyword is VARCHAR(100)
HEADLINE_MAX = 100       # Feedback.headline is VARCHAR(100)
FEEDBACK_DESC_MAX = 500  # Feedback.description is VARCHAR(500)
MATCH_LABELS = {1: "Exact name", 2: "Name starts with it", 3: "Name contains it"}
ACCOUNT_MISSING = "We couldn't find your customer account. Log out, sign in again and retry."
FAVORITES_URL = "/customer/browse/favorites"
ORDERS_URL = "/customer/browse/orders"


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------

def _cart_units(customer_id: int) -> int:
    cart_id = query_scalar("SELECT dbo.h_MyActiveCart(?)", (customer_id,))
    if cart_id is None:
        return 0
    return sum(row["quantity"] for row in query_all("SELECT quantity FROM dbo.h_CartItems(?)", (cart_id,)))


def _render(request: Request, page: str, user: dict, flash: dict | None = None,
            include_cart: bool = True, **context):
    """Render customer_orders/<page>. A failed form passes its error as `flash` and re-renders."""
    pending = pop_flash(request)
    context.update(
        request=request,
        user=user,
        flash=flash or pending,
        cart_units=_cart_units(user["user_id"]) if include_cart else 0,
    )
    return request.app.state.templates.TemplateResponse(request, f"customer_orders/{page}", context)


def _error(message: str) -> dict:
    return {"message": message, "category": "error"}


def _redirect(request: Request, url: str, message: str, category: str = "success"):
    set_flash(request, message, category)
    return RedirectResponse(url=url, status_code=303)


def _unavailable(request: Request, user: dict, tab: str = "browse"):
    """Shown when the database can't be reached: friendly message, never a raw SQL error."""
    here = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return _render(request, "unavailable.html", user, include_cart=False, tab=tab, retry_url=here)


def _safe_next(url: str | None, default: str) -> str:
    """Only send the user back to one of our customer pages, never to another site."""
    url = (url or "").strip()
    if url.startswith("/customer") and "//" not in url and "\\" not in url:
        return url
    return default


def _text(value: str | None) -> str | None:
    stripped = (value or "").strip()
    return stripped or None


def _to_int(value: str | None) -> int | None:
    try:
        n = int((value or "").strip())
    except ValueError:
        return None
    return n if -2_147_483_648 <= n <= 2_147_483_647 else None


def _egp(amount) -> str:
    return f"{amount or 0:,.2f} EGP"


def _profile(customer_id: int) -> dict | None:
    return query_one("SELECT * FROM dbo.h_CustomerProfile(?)", (customer_id,))


def _build_cards(rows: list[dict], active_by_id: dict[int, dict], ratings_by_id: dict[int, dict],
                 from_search: bool) -> list[dict]:
    """Merge Search_Platform / Nearby_Businesses_By_Category rows with h28_ActiveBusinessCards
    and BusinessRatingsSummary.
    """
    cards = []
    for row in rows:
        bid = row["business_id"]
        info = active_by_id.get(bid)
        if info is None:
            continue
        rating = ratings_by_id.get(bid, {})
        cards.append({
            "business_id": bid,
            "name": info["business_name"],
            "business_type": info["business_type"],
            "zone_name": info["zone_name"],
            "delivers_here": True if from_search else bool(row["same_zone"]),
            "avg_rating": rating.get("avg_rating"),
            "ratings_count": rating.get("ratings_count", 0),
            "is_open_now": bool(info["is_open_now"]),
            "expected_delivery_time": info["expected_delivery_time"],
            "zone_avg_delivery_time": row.get("zone_avg_delivery_time"),
            "match_label": MATCH_LABELS.get(row.get("priority")) if from_search else None,
        })
    return cards


def _summarize_order_eta(parts: list[dict], order_status: str) -> dict:
    """Whole-order ETA: latest estimate among parts that aren't cancelled."""
    active_parts = [p for p in parts if p["status"] != "Cancelled"]
    if order_status == "Cancelled" or (parts and not active_parts):
        return {"state": "cancelled", "eta": None, "is_late": False, "any_minute": False}
    if not parts:
        return {"state": "active", "eta": None, "is_late": False, "any_minute": False}

    if all(p["status"] == "Delivered" for p in active_parts):
        delivered_times = [p["delivered_at"] for p in active_parts if p["delivered_at"] is not None]
        return {
            "state": "delivered",
            "eta": max(delivered_times) if delivered_times else None,
            "is_late": False,
            "any_minute": False,
        }

    in_flight = [p for p in active_parts if p["status"] != "Delivered"]
    is_late = any(p["is_running_late"] for p in in_flight)
    concrete_etas = [p["estimated_arrival"] for p in in_flight if p["estimated_arrival"] is not None]
    any_minute = any(p["status"] == "Picked Up" and p["estimated_arrival"] is None for p in in_flight)

    if concrete_etas:
        return {"state": "active", "eta": max(concrete_etas), "is_late": is_late, "any_minute": False}
    return {"state": "active", "eta": None, "is_late": is_late, "any_minute": any_minute}


def _load_order_detail(customer_id: int, order_id: int) -> dict | None:
    """Load an order owned by `customer_id`, its part tracking rows, cancel preview and addresses."""
    order = query_one("SELECT * FROM dbo.My_Order_History(?) WHERE order_id = ?", (customer_id, order_id))
    if order is None:
        return None
    parts = query_all("SELECT * FROM dbo.h28_OrderTracking(?) ORDER BY suborder_id", (order_id,))
    cancel_preview = query_one("SELECT * FROM dbo.h28_CancelPreview(?)", (order_id,))
    addresses = query_all(
        "SELECT * FROM dbo.h_MyAddresses(?) ORDER BY is_active DESC, address_id",
        (customer_id,),
    )
    return {
        "order": order,
        "parts": parts,
        "eta_summary": _summarize_order_eta(parts, order["status"]),
        "cancel_preview": cancel_preview,
        "addresses": addresses,
    }


# ---------------------------------------------------------------------------------------------
# 3.6.a Search and browse
# Uses: Search_Platform (4.8.a), Nearby_Businesses_By_Category (4.8.c), BusinessRatingsSummary (4.2.c)
# ---------------------------------------------------------------------------------------------

@router.get("")
def browse_home(request: Request, q: str | None = None, category: str | None = None,
                user: dict = Depends(require_customer)):
    """Search by name (?q=pizza), browse one category (?category=Pizza), or list active zone."""
    customer_id = user["user_id"]
    try:
        profile = _profile(customer_id)
        has_address = bool(profile and profile["active_address_id"])
        categories = query_all("SELECT * FROM dbo.h28_ProductCategories ORDER BY category")
        fav_biz_ids = {
            r["business_id"]
            for r in query_all("SELECT business_id FROM dbo.h28_MyFavoriteBusinesses(?)", (customer_id,))
        }

        page = {
            "tab": "browse",
            "profile": profile,
            "has_address": has_address,
            "categories": categories,
            "fav_biz_ids": fav_biz_ids,
            "keyword": (q or "").strip(),
            "selected_category": None,
            "mode": None,
            "results": [],
        }
        flash = None

        if has_address:
            active_by_id = {
                r["business_id"]: r
                for r in query_all("SELECT * FROM dbo.h28_ActiveBusinessCards ORDER BY business_name")
            }
            ratings_by_id = {
                r["business_id"]: r
                for r in query_all("SELECT * FROM dbo.BusinessRatingsSummary")
            }

            if q is not None:
                keyword = q.strip()
                if not keyword:
                    flash = _error("Type part of a business name to search.")
                elif len(keyword) > KEYWORD_MAX:
                    flash = _error(f"Keep the search to {KEYWORD_MAX} characters or fewer.")
                else:
                    rows = query_all(
                        "SELECT * FROM dbo.Search_Platform(?, ?) ORDER BY priority, business_id",
                        (customer_id, keyword),
                    )
                    page.update(
                        mode="search",
                        results=_build_cards(rows, active_by_id, ratings_by_id, from_search=True),
                    )
            elif category is not None:
                chosen = next((c["category"] for c in categories if c["category"] == category.strip()), None)
                if chosen is None:
                    flash = _error("Pick a category from the list below.")
                else:
                    rows = query_all(
                        "SELECT * FROM dbo.Nearby_Businesses_By_Category(?, ?) "
                        "ORDER BY same_zone DESC, zone_avg_delivery_time ASC, business_id ASC",
                        (profile["active_address_id"], chosen),
                    )
                    page.update(
                        mode="category",
                        selected_category=chosen,
                        results=_build_cards(rows, active_by_id, ratings_by_id, from_search=False),
                    )
            else:
                zone_rows = [
                    {"business_id": r["business_id"], "same_zone": 1}
                    for r in active_by_id.values()
                    if r["zone_name"] == profile["active_zone"]
                ]
                page.update(
                    mode="zone",
                    results=_build_cards(zone_rows, active_by_id, ratings_by_id, from_search=False),
                )

        return _render(request, "browse.html", user, flash, **page)
    except pyodbc.Error:
        return _unavailable(request, user, tab="browse")


SUGGEST_BUSINESSES = 6   # suggestions shown under the search bar
SUGGEST_CATEGORIES = 3


def _like_escape(text: str) -> str:
    """Make %, _ and [ match themselves in a SQL Server LIKE pattern."""
    return text.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")


@router.get("/suggest")
def search_suggestions(request: Request, q: str = ""):
    """Suggestions under the search bars while the customer types (templates/customer_orders/_suggest.html).

    Businesses come from Search_Platform itself, best match first (exact, starts with, contains),
    so every suggestion is a business that pressing Search would find. Categories that contain
    the text come from h28_ProductCategories, for the category browse.

    It only reads, and it never fails loudly: anything unexpected gives empty lists, and the
    search bar still works without suggestions. It checks the role itself instead of using
    require_customer, because that dependency remembers a signed-out GET as the page to open
    after signing in, and a customer whose session expired would then land on this JSON.
    """
    empty = {"zone": None, "businesses": [], "categories": [], "needs_address": False}
    user = get_current_user(request)
    keyword = q.strip()
    if not user or user.get("role") != "Customer" or not keyword or len(keyword) > KEYWORD_MAX:
        return JSONResponse(empty)
    try:
        profile = _profile(user["user_id"])
        if not (profile and profile["active_address_id"]):
            return JSONResponse({**empty, "needs_address": True})

        rows = query_all(
            "SELECT * FROM dbo.Search_Platform(?, ?) ORDER BY priority, business_id",
            (user["user_id"], keyword),
        )[:SUGGEST_BUSINESSES]
        cards = {
            r["business_id"]: r
            for r in query_all("SELECT business_id, business_type, is_open_now FROM dbo.h28_ActiveBusinessCards")
        }
        categories = query_all(
            "SELECT category, business_count FROM dbo.h28_ProductCategories "
            "WHERE category LIKE ? ORDER BY category",
            (f"%{_like_escape(keyword)}%",),
        )
        # Categories that start with the text first, like the business order.
        categories.sort(key=lambda c: not c["category"].lower().startswith(keyword.lower()))
    except pyodbc.Error:
        return JSONResponse(empty)

    return JSONResponse({
        **empty,
        "zone": profile["active_zone"],
        "businesses": [
            {
                "business_id": r["business_id"],
                "name": r["business_name"],
                "type": cards.get(r["business_id"], {}).get("business_type"),
                "is_open_now": bool(cards.get(r["business_id"], {}).get("is_open_now")),
            }
            for r in rows
        ],
        "categories": [
            {"name": c["category"], "business_count": c["business_count"]}
            for c in categories[:SUGGEST_CATEGORIES]
        ],
    })


@router.get("/business/{business_id}")
def business_page(request: Request, business_id: str, user: dict = Depends(require_customer)):
    """A business with its details, whether it is open now, its rating and its available products."""
    customer_id = user["user_id"]
    bid = _to_int(business_id)
    try:
        details = (
            query_one("SELECT * FROM dbo.h_BusinessDetails(?)", (bid,))
            if bid is not None else None
        )
        # Customers only see Active businesses (BR-5), even when navigating directly by ID.
        if details is None or details["status"] != "Active":
            return _redirect(
                request,
                "/customer/browse",
                "That business isn't available right now. Search or browse to find another one.",
                "error",
            )

        profile = _profile(customer_id)
        card_meta = query_one("SELECT business_type FROM dbo.h28_ActiveBusinessCards WHERE business_id = ?", (bid,))
        products = query_all("SELECT * FROM dbo.h_BusinessProducts(?) ORDER BY category, product_name", (bid,))
        groups: dict[str, list[dict]] = {}
        for product in products:
            groups.setdefault(product["category"], []).append(product)

        has_address = bool(profile and profile["active_address_id"])
        favorite_products = {
            row["product_id"]
            for row in query_all("SELECT * FROM dbo.My_Favorites(?)", (customer_id,))
        }
        is_favorite = query_one(
            "SELECT * FROM dbo.h28_MyFavoriteBusinesses(?) WHERE business_id = ?",
            (customer_id, bid),
        ) is not None

        return _render(
            request,
            "business.html",
            user,
            tab="browse",
            profile=profile,
            has_address=has_address,
            details=details,
            business_type=card_meta["business_type"] if card_meta else None,
            is_favorite=is_favorite,
            favorite_products=favorite_products,
            delivers_here=has_address and profile["active_zone"] == details["zone_name"],
            # Not `groups`: base.html sets its own `groups` (the sidebar menu), which would win.
            product_groups=list(groups.items()),
            product_count=len(products),
        )
    except pyodbc.Error:
        return _unavailable(request, user, tab="browse")


# ---------------------------------------------------------------------------------------------
# 3.6.b Favorites and recommendations
# Uses: Toggle_Favorite (4.6.o), My_Favorites (4.6.p), Recommended_Products (4.6.q)
# ---------------------------------------------------------------------------------------------

@router.get("/favorites")
def favorites_page(request: Request, user: dict = Depends(require_customer)):
    """My favorite products and businesses, and up to ten products recommended for me."""
    customer_id = user["user_id"]
    try:
        profile = _profile(customer_id)
        has_address = bool(profile and profile["active_address_id"])

        products = query_all("SELECT * FROM dbo.h28_MyFavoriteProducts(?) ORDER BY product_name", (customer_id,))
        business_rows = query_all(
            "SELECT * FROM dbo.h28_MyFavoriteBusinesses(?) ORDER BY business_name",
            (customer_id,),
        )
        ratings_by_id = {
            r["business_id"]: r
            for r in query_all("SELECT * FROM dbo.BusinessRatingsSummary")
        }

        active_businesses = []
        inactive_businesses = []
        for row in business_rows:
            if row["is_active"]:
                rating = ratings_by_id.get(row["business_id"], {})
                active_businesses.append({
                    "business_id": row["business_id"],
                    "name": row["business_name"],
                    "business_type": row["business_type"],
                    "zone_name": row["zone_name"],
                    "delivers_here": has_address and row["zone_name"] == profile["active_zone"],
                    "avg_rating": rating.get("avg_rating"),
                    "ratings_count": rating.get("ratings_count", 0),
                    "is_open_now": bool(row["is_open_now"]),
                    "expected_delivery_time": row["expected_delivery_time"],
                    "zone_avg_delivery_time": None,
                    "match_label": None,
                })
            else:
                inactive_businesses.append(row)

        # Recommended_Products already returns the best ten first; preserve its order.
        recommended = query_all("SELECT * FROM dbo.Recommended_Products(?)", (customer_id,))
        for row in recommended:
            info = query_one("SELECT * FROM dbo.h28_ProductInfo(?)", (row["product_id"],))
            row["business_id"] = info["business_id"] if info else None

        return _render(
            request,
            "favorites.html",
            user,
            tab="favorites",
            profile=profile,
            has_address=has_address,
            favorite_products=products,
            favorite_product_ids={row["product_id"] for row in products},
            favorite_businesses=active_businesses,
            inactive_businesses=inactive_businesses,
            recommended=recommended,
        )
    except pyodbc.Error:
        return _unavailable(request, user, tab="favorites")


@router.post("/favorites/toggle")
def toggle_favorite(request: Request, item_type: str = Form(""), item_id: str = Form(""),
                    next_url: str = Form(""), user: dict = Depends(require_customer)):
    """The heart button: add the business or product to my favorites, or remove it."""
    customer_id = user["user_id"]
    back = _safe_next(next_url, FAVORITES_URL)
    iid = _to_int(item_id)
    if item_type not in ("Business", "Product") or iid is None:
        return _redirect(
            request, back,
            "We couldn't tell what to add to your favorites. Reload the page and try again.",
            "error",
        )

    try:
        if item_type == "Business":
            details = query_one("SELECT * FROM dbo.h_BusinessDetails(?)", (iid,))
            if details is None:
                return _redirect(request, back, "That business doesn't exist anymore.", "error")
            name = details["business_name"]
            was_favorite = query_one(
                "SELECT * FROM dbo.h28_MyFavoriteBusinesses(?) WHERE business_id = ?",
                (customer_id, iid),
            ) is not None
            if not was_favorite and details["status"] != "Active":
                return _redirect(
                    request, back,
                    f"{name} isn't taking orders right now, so it can't be added to your favorites.",
                    "error",
                )
            subject = name
        else:
            info = query_one("SELECT * FROM dbo.h28_ProductInfo(?)", (iid,))
            if info is None:
                return _redirect(request, back, "That product doesn't exist anymore.", "error")
            was_favorite = query_one(
                "SELECT * FROM dbo.My_Favorites(?) WHERE product_id = ?",
                (customer_id, iid),
            ) is not None
            if not was_favorite and query_one(
                "SELECT product_id FROM dbo.h_BusinessProducts(?) WHERE product_id = ?",
                (info["business_id"], iid),
            ) is None:
                return _redirect(
                    request, back,
                    f"{info['product_name']} isn't available right now, so it can't be added to your favorites.",
                    "error",
                )
            subject = f"{info['product_name']} from {info['business_name']}"

        rc = call_proc("Toggle_Favorite", (customer_id, iid, item_type))
    except pyodbc.Error:
        return _redirect(
            request, back,
            "We couldn't update your favorites right now. Try again in a moment.",
            "error",
        )

    if rc == 0:
        return _redirect(
            request, back,
            f"Removed {subject} from your favorites." if was_favorite
            else f"Added {subject} to your favorites.",
        )
    return _redirect(
        request, back,
        get_error_message(rc, {
            -1: f"That {item_type.lower()} doesn't exist anymore. Reload the page and try again.",
            -3: ACCOUNT_MISSING,
        }),
        "error",
    )


# ---------------------------------------------------------------------------------------------
# 3.6.c My orders and estimated arrival
# Uses: My_Order_History (4.6.n), ZoneDeliveryPerformance (4.2.h), h_OrderSubOrders
# ---------------------------------------------------------------------------------------------

@router.get("/orders")
def orders_list(request: Request, user: dict = Depends(require_customer)):
    """My order history with live ETA summary, cancel preview, and reorder selector."""
    customer_id = user["user_id"]
    try:
        orders = query_all(
            "SELECT * FROM dbo.My_Order_History(?) ORDER BY order_date DESC, order_id DESC",
            (customer_id,),
        )
        addresses = query_all(
            "SELECT * FROM dbo.h_MyAddresses(?) ORDER BY is_active DESC, address_id",
            (customer_id,),
        )
        for o in orders:
            oid = o["order_id"]
            parts = query_all("SELECT * FROM dbo.h28_OrderTracking(?) ORDER BY suborder_id", (oid,))
            o["eta_summary"] = _summarize_order_eta(parts, o["status"])
            o["cancel_preview"] = query_one("SELECT * FROM dbo.h28_CancelPreview(?)", (oid,))

        return _render(
            request,
            "orders.html",
            user,
            tab="orders",
            orders=orders,
            addresses=addresses,
        )
    except pyodbc.Error:
        return _unavailable(request, user, tab="orders")


@router.get("/orders/{order_id}")
def order_detail(request: Request, order_id: str, user: dict = Depends(require_customer)):
    """Order tracking page: part-by-part progress, ETA explanation, cancel, reorder, feedback."""
    customer_id = user["user_id"]
    oid = _to_int(order_id)
    if oid is None:
        return _redirect(request, ORDERS_URL, "We couldn't find that order.", "error")

    try:
        ctx = _load_order_detail(customer_id, oid)
        if ctx is None:
            return _redirect(request, ORDERS_URL, "We couldn't find that order in your history.", "error")
        return _render(request, "order_detail.html", user, tab="orders", feedback_form={}, **ctx)
    except pyodbc.Error:
        return _unavailable(request, user, tab="orders")


# ---------------------------------------------------------------------------------------------
# 3.6.d Cancel order and reorder
# Uses: Cancel_Order (4.6.j), Reorder (4.6.k)
# ---------------------------------------------------------------------------------------------

@router.post("/orders/{order_id}/cancel")
def cancel_order(request: Request, order_id: str, next_url: str = Form(""),
                 user: dict = Depends(require_customer)):
    """Cancel an order when no part has been picked up or delivered yet."""
    customer_id = user["user_id"]
    oid = _to_int(order_id)
    back = _safe_next(next_url, f"{ORDERS_URL}/{oid}" if oid else ORDERS_URL)
    if oid is None:
        return _redirect(request, ORDERS_URL, "We couldn't find that order.", "error")

    try:
        order = query_one("SELECT * FROM dbo.My_Order_History(?) WHERE order_id = ?", (customer_id, oid))
        if order is None:
            return _redirect(request, ORDERS_URL, "We couldn't find that order in your history.", "error")

        preview = query_one("SELECT * FROM dbo.h28_CancelPreview(?)", (oid,))
        rc = call_proc("Cancel_Order", (oid,))
    except pyodbc.Error:
        return _redirect(request, back, "We couldn't cancel that order right now. Try again in a moment.", "error")

    if rc == 0:
        if preview and preview["goes_to_wallet"]:
            msg = f"Order #{oid} was cancelled. {_egp(preview['refund_amount'])} was refunded to your wallet."
        else:
            msg = f"Order #{oid} was cancelled. Because it was a Cash order, no wallet refund applies."
        if preview and preview["restores_voucher"]:
            msg += " Your voucher was restored and can be used again."
        return _redirect(request, back, msg)

    msg = get_error_message(rc, {
        -1: "We couldn't find that order.",
        -4: f"Order #{oid} cannot be cancelled because it is already cancelled or a part of it was already picked up.",
    })
    return _redirect(request, back, msg, "error")


@router.post("/orders/{order_id}/reorder")
def reorder(request: Request, order_id: str, address_id: str = Form(""),
            next_url: str = Form(""), user: dict = Depends(require_customer)):
    """Copy available items from a past order into a new cart for one of my addresses."""
    customer_id = user["user_id"]
    oid = _to_int(order_id)
    aid = _to_int(address_id)
    back = _safe_next(next_url, f"{ORDERS_URL}/{oid}" if oid else ORDERS_URL)
    if oid is None:
        return _redirect(request, ORDERS_URL, "We couldn't find that order.", "error")

    try:
        order = query_one("SELECT * FROM dbo.My_Order_History(?) WHERE order_id = ?", (customer_id, oid))
        if order is None:
            return _redirect(request, ORDERS_URL, "We couldn't find that order in your history.", "error")
        if aid is None:
            return _redirect(request, back, "Choose one of your saved addresses to reorder to.", "error")

        address = query_one("SELECT * FROM dbo.h_MyAddresses(?) WHERE address_id = ?", (customer_id, aid))
        if address is None:
            return _redirect(request, back, "That address isn't in your address book. Reload and try again.", "error")

        rc = call_proc("Reorder", (oid, aid))
    except pyodbc.Error:
        return _redirect(request, back, "We couldn't reorder right now. Try again in a moment.", "error")

    if rc == 0:
        return _redirect(
            request,
            "/customer/cart",
            f'Items from Order #{oid} were added to a new cart for "{address["description"]}" '
            f"({address['zone_name']}), which is now your active address.",
        )

    msg = get_error_message(rc, {
        -1: "We couldn't find that order.",
        -2: f'"{address["description"]}" already has an active cart. Open your cart to use or check out that cart first.',
        -3: "Your account is blacklisted or that address does not belong to you. Contact support.",
        -5: f'Order #{oid} was in {order["zone_name"]}, so it cannot be reordered to '
            f'"{address["description"]}" ({address["zone_name"]}). Pick an address in {order["zone_name"]}.',
        -9: f"None of the products from Order #{oid} are available right now.",
    })
    return _redirect(request, back, msg, "error")


# ---------------------------------------------------------------------------------------------
# 3.6.e Submit feedback and rate rider
# Uses: Submit_Feedback (4.6.l), Rate_Rider (4.6.m)
# ---------------------------------------------------------------------------------------------

@router.post("/orders/{order_id}/suborders/{suborder_id}/feedback")
def submit_feedback(
    request: Request,
    order_id: str,
    suborder_id: str,
    headline: str = Form(""),
    description: str = Form(""),
    rating: str = Form(""),
    user: dict = Depends(require_customer),
):
    """Leave feedback for a delivered part of an order."""
    customer_id = user["user_id"]
    oid = _to_int(order_id)
    sid = _to_int(suborder_id)
    if oid is None or sid is None:
        return _redirect(request, ORDERS_URL, "We couldn't find that order part.", "error")

    try:
        ctx = _load_order_detail(customer_id, oid)
    except pyodbc.Error:
        return _unavailable(request, user, tab="orders")

    if ctx is None:
        return _redirect(request, ORDERS_URL, "We couldn't find that order in your history.", "error")

    sub = next((p for p in ctx["parts"] if p["suborder_id"] == sid), None)
    if sub is None:
        return _redirect(request, f"{ORDERS_URL}/{oid}", "That order part does not belong to this order.", "error")

    form_data = {"suborder_id": sid, "headline": headline, "description": description, "rating": rating}
    clean_headline = _text(headline)
    clean_desc = _text(description)
    parsed_rating = _to_int(rating)

    def retry(message: str):
        return _render(
            request, "order_detail.html", user,
            flash=_error(message), tab="orders", feedback_form=form_data, **ctx,
        )

    if clean_headline is None:
        return retry("Enter a short headline for your feedback.")
    if len(clean_headline) > HEADLINE_MAX:
        return retry(f"Keep the feedback headline to {HEADLINE_MAX} characters or fewer.")
    if clean_desc is not None and len(clean_desc) > FEEDBACK_DESC_MAX:
        return retry(f"Keep the feedback description to {FEEDBACK_DESC_MAX} characters or fewer.")
    if parsed_rating is None or not (1 <= parsed_rating <= 5):
        return retry("Choose a star rating between 1 and 5.")

    try:
        rc = call_proc("Submit_Feedback", (sid, clean_headline, clean_desc, parsed_rating))
    except pyodbc.Error:
        return _redirect(
            request,
            f"{ORDERS_URL}/{oid}",
            "We couldn't save your feedback right now. Try again in a moment.",
            "error",
        )

    if rc == 0:
        return _redirect(
            request,
            f"{ORDERS_URL}/{oid}",
            f"Thank you! Your {parsed_rating}-star review for {sub['business_name']} was submitted.",
        )

    msg = get_error_message(rc, {
        -1: "Enter a headline and choose a rating between 1 and 5 stars.",
        -2: f"You already submitted feedback for {sub['business_name']} on this order.",
        -4: f"You can only review {sub['business_name']} after this part of the order is delivered.",
    })
    return retry(msg)


@router.post("/orders/{order_id}/suborders/{suborder_id}/rate-rider")
def rate_rider(
    request: Request,
    order_id: str,
    suborder_id: str,
    rider_rating: str = Form(""),
    user: dict = Depends(require_customer),
):
    """Rate the rider of a delivered part of an order."""
    customer_id = user["user_id"]
    oid = _to_int(order_id)
    sid = _to_int(suborder_id)
    if oid is None or sid is None:
        return _redirect(request, ORDERS_URL, "We couldn't find that delivery.", "error")

    back = f"{ORDERS_URL}/{oid}"
    try:
        order = query_one("SELECT * FROM dbo.My_Order_History(?) WHERE order_id = ?", (customer_id, oid))
        if order is None:
            return _redirect(request, ORDERS_URL, "We couldn't find that order in your history.", "error")

        sub = query_one("SELECT * FROM dbo.h_OrderSubOrders(?) WHERE suborder_id = ?", (oid, sid))
        if sub is None:
            return _redirect(request, back, "That delivery part does not belong to this order.", "error")

        parsed_rating = _to_int(rider_rating)
        if parsed_rating is None or not (1 <= parsed_rating <= 5):
            return _redirect(request, back, "Choose a rider rating between 1 and 5 stars.", "error")

        rc = call_proc("Rate_Rider", (sid, parsed_rating))
    except pyodbc.Error:
        return _redirect(request, back, "We couldn't save your rider rating right now. Try again in a moment.", "error")

    if rc == 0:
        rider_label = sub["rider_name"] or "your rider"
        return _redirect(
            request,
            back,
            f"Thank you! You rated {rider_label} {parsed_rating} out of 5 stars.",
        )

    msg = get_error_message(rc, {
        -1: "Choose a rider rating between 1 and 5 stars.",
        -2: "You have already rated the rider for this delivery.",
        -4: "You can only rate the rider after this part of the order is delivered.",
    })
    return _redirect(request, back, msg, "error")
