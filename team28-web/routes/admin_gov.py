from fastapi import APIRouter, Depends, Request
from auth_utils import pop_flash, require_role

router = APIRouter(prefix="/admin", tags=["Admin Governance"])


@router.get("")
def admin_home(request: Request, user: dict = Depends(require_role("Admin"))):
    return request.app.state.templates.TemplateResponse(
    request,
    "placeholder_home.html",
        {
            "request": request,
            "user": user,
            "flash": pop_flash(request),
            "title": "Admin Home",
            "section_hint": "Section 3.2 (Governance) & Section 3.3 (Platform Dashboard) plug in here.",
        },
    )