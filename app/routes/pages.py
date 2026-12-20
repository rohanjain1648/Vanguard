from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth.session import current_role, login_role
from app.config import settings

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    role = current_role(request)
    if role is None:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "index.html", {
        "role": role, "reasoner_model": settings.reasoner_model or "(model not set)",
        "missing": settings.missing(), "fake": settings.fake_services})


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None, "judge_enabled": bool(settings.judge_password)})


@router.post("/login")
def login(request: Request, password: str = Form("")):
    role = login_role(password)
    if role is None:
        return templates.TemplateResponse(request, "login.html", {"error": "Wrong password.",
                                                                  "judge_enabled": bool(settings.judge_password)},
                                          status_code=401)
    request.session["role"] = role
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
