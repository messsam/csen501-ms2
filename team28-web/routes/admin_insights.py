from fastapi import APIRouter, Depends, Request
from auth_utils import pop_flash, require_role

router = APIRouter(prefix="/admin/insights", tags=["Admin Insights"])


@router.get("")
def insights_home(request: Request, user: dict = Depends(require_role("Admin"))):
   return request.app.state.templates.TemplateResponse(
    request,
    "placeholder_home.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "title": "Platform Insights & Zones",
            "section_hint": "Section 3.3 routes (Zones, Comparison, Revenue, Riders, Market) go here.",
        },
    )