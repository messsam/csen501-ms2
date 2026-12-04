"""
What the app shell (templates/base.html) shows around every signed-in page, and the photos of
businesses and products. main.py registers these functions as template globals, so every page
gets the same sidebar without each route having to pass the data.

- shell_context(user): the few facts the sidebar and the top bar show for each role: the
  customer's active address and cart, the partner's business status, the rider's availability
  and active deliveries, the number of businesses waiting for an admin. The queries follow
  AGENTS.md rule 2 (given helpers and views only). If the database can't be reached, the shell
  shows less instead of breaking the page.
- business_photo(...) and product_photo(...): the database stores no pictures, so a photo from
  static/img is chosen by the food category, cuisine or product category (see static/img/CREDITS.md).
  These only choose a picture to show; no business rule depends on them.
"""
import logging
import time

import pyodbc

from db import query_all, query_one, query_scalar

logger = logging.getLogger("team28")


# ---------------------------------------------------------------------------------------------
# Sidebar and top bar
# ---------------------------------------------------------------------------------------------

def _customer(customer_id: int) -> dict:
    profile = query_one("SELECT * FROM dbo.h_CustomerProfile(?)", (customer_id,)) or {}
    cart_id = query_scalar("SELECT dbo.h_MyActiveCart(?)", (customer_id,))
    units = 0
    if cart_id is not None:
        units = sum(row["quantity"] for row in query_all("SELECT quantity FROM dbo.h_CartItems(?)", (cart_id,)))
    return {
        "address": profile.get("active_address"),
        "zone": profile.get("active_zone"),
        "wallet": profile.get("wallet_balance"),
        "cart_units": units,
    }


def _partner(partner_id: int) -> dict:
    business = query_one("SELECT business_name, status FROM dbo.h_MyBusiness(?)", (partner_id,))
    return {"business": business}


def _rider(rider_id: int) -> dict:
    profile = query_one("SELECT is_available, zone_name FROM dbo.h_RiderProfile(?)", (rider_id,)) or {}
    active = query_all("SELECT status FROM dbo.My_Active_Deliveries(?)", (rider_id,))
    return {
        "available": bool(profile.get("is_available")),
        "zone": profile.get("zone_name"),
        "active_deliveries": len(active),
    }


def _admin() -> dict:
    # The whole platform's queue; a Zone Admin can act only on their zone's rows (Approve_Business decides).
    pending = query_all("SELECT business_id FROM dbo.PendingBusinessApprovals")
    return {"pending": len(pending)}


def shell_context(user: dict | None) -> dict:
    """The sidebar's facts for the signed-in user, or {} (signed out, or the database is down)."""
    if not user:
        return {}
    role, user_id = user.get("role"), user.get("user_id")
    try:
        if role == "Customer":
            return _customer(user_id)
        if role == "Partner":
            return _partner(user_id)
        if role == "Rider":
            return _rider(user_id)
        if role == "Admin":
            return _admin()
    except pyodbc.Error:
        logger.warning("The app shell couldn't read its data for %s %s", role, user_id, exc_info=True)
    return {}


# ---------------------------------------------------------------------------------------------
# Photos
# ---------------------------------------------------------------------------------------------

# Checked in order: the first keyword found in the hints picks the photo.
_FOOD_PHOTOS = (
    (("pepperoni",), "food/pizza-pepperoni.jpg"),
    (("pizza", "italian"), "food/pizza.jpg"),
    (("sushi", "japanese", "seafood", "salmon"), "food/sushi.jpg"),
    (("soup", "miso"), "food/soup.jpg"),
    (("grill", "kebab", "kofta", "meat", "bbq"), "food/grill.jpg"),
    (("sandwich", "burger", "fast food"), "food/burger.jpg"),
    (("cupcake", "ice cream", "pudding"), "food/cupcakes.jpg"),
    (("dessert", "sweet", "cake", "konafa", "basbousa", "tiramisu", "pastry"), "food/dessert.jpg"),
    (("koshary", "egyptian", "main dish", "hawawshi", "feteer", "oriental"), "food/egyptian.jpg"),
    (("vitamin", "supplement"), "pharmacy/vitamins.jpg"),
    (("painkiller", "panadol", "aspirin", "tablet", "medicine"), "pharmacy/pills.jpg"),
    (("hygiene", "sanitizer", "mask", "care", "beauty"), "pharmacy/care.jpg"),
    (("pharmacy", "retail", "drug"), "pharmacy/pharmacy.jpg"),
)
_DEFAULT_FOOD = "food/bowl.jpg"
_DEFAULT_PHARMACY = "pharmacy/pharmacy.jpg"

_kinds_cache: dict = {"at": 0.0, "rows": {}}


def _business_kinds() -> dict[int, dict]:
    """h28_BusinessKinds by business_id, read at most every 60 seconds (it rarely changes)."""
    now = time.monotonic()
    if now - _kinds_cache["at"] > 60:
        try:
            rows = query_all("SELECT * FROM dbo.h28_BusinessKinds")
            _kinds_cache.update(at=now, rows={row["business_id"]: row for row in rows})
        except pyodbc.Error:
            logger.warning("Couldn't read h28_BusinessKinds for the photos", exc_info=True)
    return _kinds_cache["rows"]


def _match(*hints) -> str | None:
    text = " ".join(str(hint) for hint in hints if hint).lower()
    for keywords, path in _FOOD_PHOTOS:
        if any(keyword in text for keyword in keywords):
            return path
    return None


def business_kind(business_id) -> dict:
    """The business's cuisine type and food category, or pharmacy type ({} when unknown)."""
    return _business_kinds().get(business_id, {})


def business_photo(business_id=None, name: str | None = None, business_type: str | None = None) -> str:
    """A photo for a business: from its name when that says what it serves (Pizza Roma, Koshary
    El Tahrir), else its food category, cuisine or pharmacy type, else its type."""
    kind = business_kind(business_id)
    path = (_match(name)
            or _match(kind.get("food_category"), kind.get("cuisine_type"), kind.get("pharmacy_type")))
    if path is None:
        path = _DEFAULT_PHARMACY if (business_type or "").lower() == "pharmacy" else _DEFAULT_FOOD
    return f"/static/img/{path}"


def product_photo(category: str | None = None, name: str | None = None) -> str:
    """A photo for a product: from its name first (Pepperoni Pizza), then its category."""
    return f"/static/img/{_match(name) or _match(category) or _DEFAULT_FOOD}"
