import os
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from auth_utils import AuthRedirectException, set_flash
from routes import (
    auth,
    admin_gov,
    admin_insights,
    partner_rider,
    customer_cart,
    customer_orders,
)

load_dotenv()

app = FastAPI(title="Local Delivery Marketplace — Team 28")

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "team28-dev-secret-change-me"),
)

templates = Jinja2Templates(directory="templates")
app.state.templates = templates


@app.exception_handler(AuthRedirectException)
async def auth_redirect_handler(request: Request, exc: AuthRedirectException):
    set_flash(request, exc.message, "error")
    return RedirectResponse(url=exc.redirect_url, status_code=303)


app.include_router(auth.router)
app.include_router(admin_gov.router)
app.include_router(admin_insights.router)
app.include_router(partner_rider.router)
app.include_router(customer_cart.router)
app.include_router(customer_orders.router)