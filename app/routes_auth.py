"""Login, two-factor authentication, password reset, the About page and the user's own profile."""
import io
import os
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from PIL import Image, ImageOps
from sqlalchemy import func
from sqlalchemy.orm import Session

import emailer
import i18n
import models
import photos  # noqa: F401  registers the HEIC opener for profile pictures
import security
import updates
from database import get_db
from web import APP_VERSION, CHANGELOG, THEMES, flash, get_user, load_user, render, t

router = APIRouter()


def _redirect(url: str):
    return RedirectResponse(url, status_code=303)


def desktop_start_login(db: Session) -> dict | None:
    """Desktop app only: user and start password, as long as that password was not changed.

    The desktop app is only reachable from the same computer, and nobody else knows the
    generated password, so the login page shows it instead of a separate window.
    """
    if os.environ.get("AVIATIONLOG_DESKTOP") != "1":
        return None
    username = os.environ.get("ADMIN_USERNAME", "admin")
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        return None
    user = db.query(models.User).filter(func.lower(models.User.username) == username.lower()).first()
    if user and security.verify_password(password, user.password_hash):
        return {"username": user.username, "password": password}
    return None


@router.get("/login")
def login_form(request: Request, db: Session = Depends(get_db)):
    if load_user(request, db):
        return _redirect("/")
    return render(request, "login.html", {"error": None, "smtp": emailer.is_configured(),
                                          "start_login": desktop_start_login(db)})


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...),
          db: Session = Depends(get_db)):
    load_user(request, db)
    user = db.query(models.User).filter(func.lower(models.User.username) == username.strip().lower()).first()
    if not user or not security.verify_password(password, user.password_hash):
        return render(request, "login.html", {"error": t(request, "login.failed"),
                                              "smtp": emailer.is_configured(),
                                              "start_login": desktop_start_login(db)}, status_code=401)
    lang = request.session.get("lang")
    request.session.clear()
    if lang:
        request.session["lang"] = lang
    if user.totp_enabled:
        request.session["pending_2fa_user_id"] = user.id
        return _redirect("/login/2fa")
    request.session["user_id"] = user.id
    return _redirect("/")


@router.get("/login/2fa")
def login_2fa_form(request: Request, db: Session = Depends(get_db)):
    load_user(request, db)
    if not request.session.get("pending_2fa_user_id"):
        return _redirect("/login")
    return render(request, "login_2fa.html", {"error": None})


@router.post("/login/2fa")
def login_2fa(request: Request, code: str = Form(...), db: Session = Depends(get_db)):
    load_user(request, db)
    user_id = request.session.get("pending_2fa_user_id")
    user = db.get(models.User, user_id) if user_id else None
    if not user:
        return _redirect("/login")
    ok = security.verify_totp(user.totp_secret, code)
    if not ok:
        remaining = security.use_recovery_code(user.recovery_codes, code)
        if remaining is not None:
            user.recovery_codes = remaining
            db.commit()
            ok = True
            flash(request, "recovery_code_used", count=len(remaining))
    if not ok:
        return render(request, "login_2fa.html", {"error": t(request, "login.code_invalid")}, status_code=401)
    request.session.pop("pending_2fa_user_id", None)
    request.session["user_id"] = user.id
    return _redirect("/")


@router.get("/logout")
def logout(request: Request):
    lang = request.session.get("lang")
    request.session.clear()
    if lang:
        request.session["lang"] = lang
    return _redirect("/login")


@router.get("/lang/{code}")
def set_language(code: str, request: Request, db: Session = Depends(get_db)):
    if code in i18n.languages():
        request.session["lang"] = code
        user = load_user(request, db)
        if user:
            user.language = code
            db.commit()
    return _redirect(request.headers.get("referer") or "/")


@router.get("/about")
def about(request: Request, db: Session = Depends(get_db)):
    user = load_user(request, db)
    st = updates.status(APP_VERSION)
    installed = updates.version_tuple(APP_VERSION)
    local = {e["version"]: e for e in CHANGELOG}
    versions = []
    if st["data"] and st["data"]["versions"]:
        for v in st["data"]["versions"]:
            v = dict(v)
            if v["version"] in local:
                # built-in changelog wins: same text, but with the issue links added later
                v["items"] = local[v["version"]]["items"]
            versions.append(v)
    known = {v["version"] for v in versions}
    versions += [{"version": e["version"], "date": e["date"], "items": e["items"], "commits": [], "pulls": [],
                  "url": None} for e in CHANGELOG if e["version"] not in known]
    versions.sort(key=lambda v: updates.version_tuple(v["version"]), reverse=True)
    for v in versions:
        vt = updates.version_tuple(v["version"])
        v["installed"] = vt == installed
        v["newer"] = vt > installed
    is_admin = bool(user and user.role == models.Role.admin)
    desktop = updates.is_desktop()
    inst = None
    if is_admin and not desktop:
        inst = updates.install_status()
        if inst["since"]:
            inst["since_text"] = datetime.fromtimestamp(inst["since"]).strftime("%Y-%m-%d %H:%M")
    return render(request, "about.html", {
        "versions": versions, "status": st, "inst": inst, "is_admin": is_admin, "desktop": desktop,
        "download": updates.desktop_download(st["data"]) if desktop and st["update_available"] else None,
    })


# ---- password reset --------------------------------------------------------------------

@router.get("/forgot")
def forgot_form(request: Request, db: Session = Depends(get_db)):
    load_user(request, db)
    return render(request, "forgot.html", {"sent": False, "smtp": emailer.is_configured()})


@router.post("/forgot")
def forgot(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    load_user(request, db)
    user = db.query(models.User).filter(func.lower(models.User.email) == email.strip().lower()).first()
    if user and emailer.is_configured():
        base = os.environ.get("BASE_URL") or str(request.base_url).rstrip("/")
        link = f"{base.rstrip('/')}/reset/{security.make_reset_token(user)}"
        lang = i18n.pick_language(user.language, None)
        emailer.send_mail(
            user.email,
            i18n.translate(lang, "reset.mail_subject"),
            i18n.translate(lang, "reset.mail_body", username=user.username, link=link),
        )
    # same answer whether the address exists or not
    return render(request, "forgot.html", {"sent": True, "smtp": emailer.is_configured()})


def _user_from_token(db, token: str):
    data = security.read_reset_token(token)
    if not data:
        return None
    user = db.get(models.User, data.get("u"))
    if not user or user.password_hash[-12:] != data.get("p"):
        return None
    return user


@router.get("/reset/{token}")
def reset_form(token: str, request: Request, db: Session = Depends(get_db)):
    load_user(request, db)
    user = _user_from_token(db, token)
    return render(request, "reset.html", {"valid": bool(user), "token": token, "error": None})


@router.post("/reset/{token}")
def reset(token: str, request: Request, password: str = Form(...), password_confirm: str = Form(...),
          db: Session = Depends(get_db)):
    load_user(request, db)
    user = _user_from_token(db, token)
    if not user:
        return render(request, "reset.html", {"valid": False, "token": token, "error": None})
    if password != password_confirm or len(password) < 8:
        return render(request, "reset.html", {"valid": True, "token": token,
                                              "error": t(request, "msg.password_invalid")})
    user.password_hash = security.hash_password(password)
    db.commit()
    flash(request, "password_updated")
    return _redirect("/login")


# ---- profile ----------------------------------------------------------------------------

@router.get("/profile")
def profile(request: Request, user: models.User = Depends(get_user)):
    codes = request.session.pop("new_recovery_codes", None)
    return render(request, "profile.html", {"recovery_codes": codes})


@router.post("/profile/settings")
def profile_settings(request: Request, language: str = Form(""), theme: str = Form("system"),
                     email: str = Form(""), user: models.User = Depends(get_user),
                     db: Session = Depends(get_db)):
    if language in i18n.languages():
        user.language = language
        request.session["lang"] = language
    if theme in THEMES:
        user.theme = theme
    user.email = email.strip() or None
    db.commit()
    flash(request, "saved")
    return _redirect("/profile")


@router.post("/profile/name")
def profile_name(request: Request, first_name: str = Form(""), last_name: str = Form(""),
                 user: models.User = Depends(get_user), db: Session = Depends(get_db)):
    user.first_name = first_name.strip()[:64] or None
    user.last_name = last_name.strip()[:64] or None
    db.commit()
    flash(request, "saved")
    return _redirect("/profile")


@router.post("/profile/username")
def profile_username(request: Request, username: str = Form(...), user: models.User = Depends(get_user),
                     db: Session = Depends(get_db)):
    username = username.strip()
    if not username or len(username) > 64 or any(c.isspace() for c in username):
        flash(request, "username_invalid")
    elif username == user.username:
        pass
    elif db.query(models.User).filter(func.lower(models.User.username) == username.lower(),
                                      models.User.id != user.id).first():
        flash(request, "user_exists")
    else:
        user.username = username
        db.commit()
        flash(request, "username_updated")
    return _redirect("/profile#username")


AVATAR_SIZE = 256
AVATAR_MAX_BYTES = 15 * 1024 * 1024


@router.post("/profile/avatar")
async def profile_avatar(request: Request, file: UploadFile = File(...), user: models.User = Depends(get_user),
                         db: Session = Depends(get_db)):
    data = await file.read(AVATAR_MAX_BYTES + 1)
    try:
        if not data or len(data) > AVATAR_MAX_BYTES:
            raise ValueError("size")
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img = ImageOps.fit(img, (AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85)
    except (OSError, ValueError, Image.DecompressionBombError):
        flash(request, "avatar_invalid")
        return _redirect("/profile#avatar")
    user.avatar = out.getvalue()
    user.avatar_version = abs(user.avatar_version or 0) + 1
    db.commit()
    flash(request, "avatar_saved")
    return _redirect("/profile#avatar")


@router.post("/profile/avatar/delete")
def profile_avatar_delete(request: Request, user: models.User = Depends(get_user), db: Session = Depends(get_db)):
    user.avatar = None
    user.avatar_version = -(abs(user.avatar_version or 0) + 1)
    db.commit()
    flash(request, "avatar_deleted")
    return _redirect("/profile#avatar")


@router.get("/avatar/{user_id}")
def avatar(user_id: int, user: models.User = Depends(get_user), db: Session = Depends(get_db)):
    data = db.query(models.User.avatar).filter(models.User.id == user_id).scalar()
    if not data:
        raise HTTPException(404)
    # the URL carries ?v=<avatar_version>, so a new picture gets a new URL
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000"})


@router.post("/profile/password")
def profile_password(request: Request, current_password: str = Form(...), new_password: str = Form(...),
                     new_password_confirm: str = Form(...), user: models.User = Depends(get_user),
                     db: Session = Depends(get_db)):
    if not security.verify_password(current_password, user.password_hash):
        flash(request, "password_wrong")
    elif new_password != new_password_confirm or len(new_password) < 8:
        flash(request, "password_invalid")
    else:
        user.password_hash = security.hash_password(new_password)
        db.commit()
        flash(request, "password_updated")
    return _redirect("/profile")


@router.get("/profile/2fa/setup")
def totp_setup_form(request: Request, user: models.User = Depends(get_user)):
    if user.totp_enabled:
        return _redirect("/profile")
    secret = request.session.get("pending_totp_secret") or security.new_totp_secret()
    request.session["pending_totp_secret"] = secret
    return render(request, "totp_setup.html", {
        "secret": secret,
        "qr_svg": security.totp_qr_svg(secret, user.username),
    })


@router.post("/profile/2fa/setup")
def totp_setup(request: Request, code: str = Form(...), user: models.User = Depends(get_user),
               db: Session = Depends(get_db)):
    secret = request.session.get("pending_totp_secret")
    if not secret or not security.verify_totp(secret, code):
        flash(request, "code_invalid")
        return _redirect("/profile/2fa/setup")
    codes, hashes = security.new_recovery_codes()
    user.totp_secret = secret
    user.totp_enabled = True
    user.recovery_codes = hashes
    db.commit()
    request.session.pop("pending_totp_secret", None)
    request.session["new_recovery_codes"] = codes
    flash(request, "totp_enabled")
    return _redirect("/profile#security")


@router.post("/profile/2fa/recovery")
def totp_recovery(request: Request, password: str = Form(...), user: models.User = Depends(get_user),
                  db: Session = Depends(get_db)):
    if not user.totp_enabled or not security.verify_password(password, user.password_hash):
        flash(request, "password_wrong")
        return _redirect("/profile#security")
    codes, hashes = security.new_recovery_codes()
    user.recovery_codes = hashes
    db.commit()
    request.session["new_recovery_codes"] = codes
    return _redirect("/profile#security")


@router.post("/profile/2fa/disable")
def totp_disable(request: Request, password: str = Form(...), user: models.User = Depends(get_user),
                 db: Session = Depends(get_db)):
    if not security.verify_password(password, user.password_hash):
        flash(request, "password_wrong")
        return _redirect("/profile#security")
    user.totp_enabled = False
    user.totp_secret = None
    user.recovery_codes = []
    db.commit()
    flash(request, "totp_disabled")
    return _redirect("/profile#security")
