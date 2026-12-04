from fastapi import Request


class AuthRedirectException(Exception):
    def __init__(self, redirect_url: str, message: str):
        self.redirect_url = redirect_url
        self.message = message


def set_flash(request: Request, message: str, category: str = "success"):
    """Store a one-time alert message (category: 'success' or 'error')."""
    request.session["flash"] = {"message": message, "category": category}


def pop_flash(request: Request) -> dict | None:
    """Read and clear the current flash message."""
    return request.session.pop("flash", None)


def get_current_user(request: Request) -> dict | None:
    return request.session.get("user")


def home_url_for(role: str) -> str:
    return {
        "Admin": "/admin",
        "Partner": "/partner",
        "Rider": "/rider",
        "Customer": "/customer",
    }.get(role, "/")


def require_role(required_role: str):
    """FastAPI dependency that restricts a route to a signed-in user of one role."""
    def dependency(request: Request) -> dict:
        user = get_current_user(request)
        if not user:
            # Remember the page, so signing in opens it (routes/auth.py, only for the right role).
            if request.method == "GET":
                query = f"?{request.url.query}" if request.url.query else ""
                request.session["after_login"] = request.url.path + query
            raise AuthRedirectException("/login", "Please sign in first to view that page.")
        if user.get("role") != required_role:
            raise AuthRedirectException(
                home_url_for(user.get("role", "")),
                f"Access denied. That page is only available to {required_role} accounts.",
            )
        return user
    return dependency


def require_super_admin(request: Request) -> dict:
    """FastAPI dependency for Super Admin-only pages and actions."""
    user = require_role("Admin")(request)
    if user.get("admin_role") != "Super Admin":
        raise AuthRedirectException(
            "/admin",
            "Only Super Admins can access that feature.",
        )
    return user