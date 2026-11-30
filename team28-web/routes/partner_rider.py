from fastapi import APIRouter, Depends, Request
from auth_utils import pop_flash, require_role

router = APIRouter(tags=["Partner & Rider"])


@router.get("/partner")
def partner_home(request: Request, user: dict = Depends(require_role("Partner"))):
    return request.app.state.templates.TemplateResponse(
    request,
    "placeholder_home.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "title": "Partner Portal",
            "section_hint": "Section 3.4 (Business registration, Products, Sales & Feedback) goes here.",
        },
    )


@router.get("/rider")
def rider_home(request: Request, user: dict = Depends(require_role("Rider"))):
    return request.app.state.templates.TemplateResponse(
    request,
    "placeholder_home.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "title": "Rider Portal",
            "section_hint": "Section 3.4 (Availability, Active Deliveries, Earnings & History) goes here.",
        },
    )