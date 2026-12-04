"""
The FastAPI app: the session cookie, the page routers, static files and the error pages.

Every page lives in routes/<section>.py. This file wires them together and makes sure no raw
error reaches the browser (spec 3.1.a): a database error, an unexpected exception, a missing
page or a form value in the wrong format each end in a page or a message that says what
happened and what to do next. The details go to the server console for the developers.
"""
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit

import pyodbc
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

import shell
from auth_utils import AuthRedirectException, get_current_user, home_url_for, pop_flash, set_flash
from routes import (
    auth,
    admin_gov,
    admin_insights,
    partner_rider,
    customer_cart,
    customer_orders,
)

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger("team28")

# No /docs or /openapi.json: the website is the only interface.
app = FastAPI(title="Local Delivery Marketplace — Team 28", docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "team28-dev-secret-change-me"),
)

# Absolute paths, so the app also starts when uvicorn is run from another folder.
templates = Jinja2Templates(directory=BASE_DIR / "templates")
# The app shell (sidebar, top bar) and the photos, available in every template (see shell.py).
templates.env.globals.update(
    shell_context=shell.shell_context,
    business_photo=shell.business_photo,
    business_kind=shell.business_kind,
    product_photo=shell.product_photo,
    home_url_for=home_url_for,
)
app.state.templates = templates
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


# ---------------------------------------------------------------------------------------------
# Error pages (3.1.a: never a raw SQL error, a traceback or a JSON error body)
# ---------------------------------------------------------------------------------------------

def _error_page(request: Request, status_code: int, title: str, message: str, read_flash: bool = True):
    """The site's layout with a short explanation and a way back to the user's home page."""
    try:
        user = get_current_user(request)
        flash = pop_flash(request) if read_flash else None
    except AssertionError:  # the session isn't available outside its middleware
        user, flash = None, None
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "request": request,
            "user": user,
            "flash": flash,
            "title": title,
            "message": message,
            "home_url": home_url_for(user["role"]) if user else "/",
        },
        status_code=status_code,
    )


def _same_site_referer(request: Request) -> str | None:
    """The page the browser came from, if it is one of ours (path and query only)."""
    referer = request.headers.get("referer")
    if not referer:
        return None
    parts = urlsplit(referer)
    if parts.netloc and parts.netloc != request.url.netloc:
        return None
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


@app.exception_handler(AuthRedirectException)
async def auth_redirect_handler(request: Request, exc: AuthRedirectException):
    set_flash(request, exc.message, "error")
    return RedirectResponse(url=exc.redirect_url, status_code=303)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return _error_page(request, 404, "We couldn't find that page",
                           "The address may be mistyped, or the page has moved. "
                           "Use the menu to get where you need to go.")
    if exc.status_code == 405:
        return _error_page(request, 405, "That page opens through its button",
                           "This address only works from its form or button. "
                           "Go back and use the button on the page.")
    return _error_page(request, exc.status_code, "That request couldn't be completed",
                       "Go back and try again.")


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """A form or a link sent a value in the wrong format (FastAPI would answer with JSON)."""
    logger.warning("Rejected %s %s: %s", request.method, request.url.path, exc.errors())
    back = _same_site_referer(request)
    if request.method == "POST" and back:
        set_flash(request, "Some of the information you sent is missing or in the wrong format. "
                           "Check the form and try again.", "error")
        return RedirectResponse(url=back, status_code=303)
    return _error_page(request, 400, "That link isn't valid",
                       "Part of the address isn't in the expected format. "
                       "Use the menu to open the page again.")


@app.exception_handler(pyodbc.Error)
async def database_error_handler(request: Request, exc: pyodbc.Error):
    logger.error("Database error on %s %s", request.method, request.url.path, exc_info=exc)
    return _error_page(request, 503, "The database couldn't complete that",
                       "We couldn't reach the database, or it couldn't finish this request. "
                       "Wait a moment and try again. If you were saving something, check whether "
                       "it was saved before you repeat it.")


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    # Starlette logs the traceback itself after this page is sent.
    return _error_page(request, 500, "Something went wrong on our side",
                       "This page couldn't be shown because of an unexpected problem. "
                       "Go back and try again.", read_flash=False)


app.include_router(auth.router)
app.include_router(admin_gov.router)
app.include_router(admin_insights.router)
app.include_router(partner_rider.router)
app.include_router(customer_cart.router)
app.include_router(customer_orders.router)
