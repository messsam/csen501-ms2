from fastapi import APIRouter, Depends, Request
from auth_utils import pop_flash, require_role

router = APIRouter(prefix="/customer/browse", tags=["Customer Browsing & Orders"])


@router.get("")
def browse_home(request: Request, user: dict = Depends(require_role("Customer"))):
   return request.app.state.templates.TemplateResponse(
    request,
    "placeholder_home.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "title": "Browse & Orders",
            "section_hint": "Section 3.6 (Search, Categories, Favorites, Orders/ETA, Feedback) goes here.",
        },
    )