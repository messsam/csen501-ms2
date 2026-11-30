from fastapi import APIRouter, Depends, Request
from auth_utils import pop_flash, require_role

router = APIRouter(prefix="/customer", tags=["Customer Account & Cart"])


@router.get("")
def customer_home(request: Request, user: dict = Depends(require_role("Customer"))):
   return request.app.state.templates.TemplateResponse(
    request,
    "placeholder_home.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "title": "Customer Home",
            "section_hint": "Section 3.5 (Profile header, Addresses, Cards, Cart, Checkout) goes here.",
        },
    )