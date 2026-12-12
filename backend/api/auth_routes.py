"""Password reset and change, and authenticator-app (TOTP) multi-factor sign-in.

Every change to a password or MFA setting sends the person a security notice.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import MFARecoveryCode, User, UserMFA
from backend.schemas import Token
from backend.services import audit, auth_security, sessions
from backend.utils.security import (
    decode_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Reached before a full sign-in, so the app-wide guard lets them through and
# each one checks its own token (see access.PUBLIC_EXACT).
PUBLIC_PATHS = {
    "/auth/password-reset/request",
    "/auth/password-reset/confirm",
    "/auth/mfa/verify",
    "/auth/mfa/setup",
    "/auth/mfa/enable",
}

RESET_SENT = ("If that email has an account, a reset link is on its way. "
              f"It works once and expires in {settings.reset_token_minutes} minutes.")
CODE_WRONG = "That code is not right. Please try again."


def _password_rules(password: str, user: User) -> None:
    problems = auth_security.password_problems(password, user.email, user.name)
    if problems:
        raise HTTPException(422, problems[0])


def _signed_in(request: Request, db: Session) -> User:
    found = sessions.resolve(db, sessions.bearer(request))
    if not found:
        raise HTTPException(401, "Please sign in again — your session has ended.")
    request.state.session_id = found[1]["sid"]
    return found[0]


def _from_step_token(db: Session, token: str | None, purpose: str) -> User | None:
    claims = decode_token(token, purpose=purpose) if token else None
    return db.get(User, int(claims["sub"])) if claims and "sub" in claims else None


# ---------------------------------------------------------------- password reset
class ResetRequest(BaseModel):
    email: EmailStr


class ResetConfirm(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(max_length=256)


@router.post("/password-reset/request")
def request_reset(payload: ResetRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower()
    keys = [(f"reset:{email}", 5), (f"reset-ip:{auth_security.client_ip(request)}", 20)]
    if auth_security.locked_minutes(db, keys):
        raise HTTPException(429, "Too many reset requests. Please try again later.")
    auth_security.record_failure(db, keys)  # counts requests, not just failures
    user = db.query(User).filter(User.email == email).first()
    reply = {"ok": True, "message": RESET_SENT}
    if user:
        token = auth_security.issue_reset_token(db, user.id)
        # No email service is connected yet. Locally the link is returned so the
        # flow can be tested; in production it is never returned or logged.
        if settings.is_development:
            reply["dev_token"] = token
    return reply


@router.post("/password-reset/confirm")
def confirm_reset(payload: ResetConfirm, db: Session = Depends(get_db)):
    user_id = auth_security.use_reset_token(db, payload.token)
    user = db.get(User, user_id) if user_id else None
    if not user:
        db.rollback()
        raise HTTPException(400, "This reset link is not valid or has expired. Please ask for a new one.")
    problems = auth_security.password_problems(payload.new_password, user.email, user.name)
    if problems:
        db.rollback()  # the link stays usable so the person can try another password
        raise HTTPException(422, problems[0])
    user.hashed_password = hash_password(payload.new_password)
    auth_security.clear_failures(db, [(f"acct:{user.email}", 0)])
    sessions.revoke_all(db, user.id, "password-reset")  # anyone holding an old session is out
    auth_security.security_notice(db, user.id, "Your password was reset")
    audit.record(db, "password.reset", actor_id=user.id)
    db.commit()
    return {"ok": True, "message": "Your password has been changed. Please sign in."}


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@router.post("/password/change")
def change_password(payload: PasswordChange, request: Request, db: Session = Depends(get_db)):
    user = _signed_in(request, db)
    if not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(403, "Your current password is not right.")
    _password_rules(payload.new_password, user)
    user.hashed_password = hash_password(payload.new_password)
    others = sessions.revoke_all(db, user.id, "password-change", keep=request.state.session_id)
    auth_security.security_notice(db, user.id, "Your password was changed")
    audit.record(db, "password.changed", actor_id=user.id)
    db.commit()
    return {"ok": True, "signed_out_devices": others}


# ---------------------------------------------------------------- multi-factor
class MFAVerify(BaseModel):
    mfa_token: str = Field(max_length=2000)
    code: str | None = Field(default=None, max_length=12)
    recovery_code: str | None = Field(default=None, max_length=20)


@router.post("/mfa/verify", response_model=Token)
def verify_mfa(payload: MFAVerify, request: Request, response: Response, db: Session = Depends(get_db)):
    user = _from_step_token(db, payload.mfa_token, "mfa")
    if not user:
        raise HTTPException(401, "This sign-in step has expired. Please sign in again.")
    keys = auth_security.throttle_keys(user.email, auth_security.client_ip(request))
    minutes = auth_security.locked_minutes(db, keys)
    if minutes:
        raise HTTPException(429, f"Too many wrong tries. For your safety, sign-in is paused for {minutes} min.")
    mfa = db.get(UserMFA, user.id)
    ok = False
    if mfa and mfa.enabled:
        if payload.code:
            ok = auth_security.verify_totp(mfa, payload.code)
        elif payload.recovery_code:
            ok = auth_security.use_recovery_code(db, user.id, payload.recovery_code)
            if ok:
                auth_security.security_notice(db, user.id, "A recovery code was used to sign in")
    if not ok:
        db.rollback()
        audit.record(db, "mfa.failure", actor_id=user.id, outcome="denied")
        auth_security.record_failure(db, keys)
        raise HTTPException(401, CODE_WRONG)
    audit.record(db, "signin.success", actor_id=user.id, detail="mfa")
    auth_security.clear_failures(db, keys)
    return sessions.start(db, user, request, response)


class MFASetup(BaseModel):
    mfa_token: str | None = Field(default=None, max_length=2000)


def _setup_user(request: Request, db: Session, mfa_token: str | None) -> tuple[User, bool]:
    """Signed-in people, or people whose role needs MFA and who just gave their password."""
    via_step = _from_step_token(db, mfa_token, "mfa-setup")
    if via_step:
        return via_step, True
    return _signed_in(request, db), False


@router.post("/mfa/setup")
def start_mfa(payload: MFASetup, request: Request, db: Session = Depends(get_db)):
    user, _ = _setup_user(request, db, payload.mfa_token)
    mfa = db.get(UserMFA, user.id)
    if mfa and mfa.enabled:
        raise HTTPException(409, "Your authenticator app is already set up.")
    # Repeat calls (double clicks, React re-runs) get the same pending key, so the
    # key on screen always matches the one stored. It changes only once confirmed.
    if mfa:
        secret = mfa.secret
    else:
        secret = auth_security.new_totp_secret()
        db.add(UserMFA(user_id=user.id, secret=secret, enabled=False))
        try:
            db.commit()
        except IntegrityError:  # two first requests at once: use the stored one
            db.rollback()
            secret = db.get(UserMFA, user.id).secret
    return {"secret": secret, "otpauth_uri": auth_security.otpauth_uri(secret, user.email)}


class MFAEnable(BaseModel):
    code: str = Field(max_length=12)
    mfa_token: str | None = Field(default=None, max_length=2000)


@router.post("/mfa/enable")
def enable_mfa(payload: MFAEnable, request: Request, response: Response, db: Session = Depends(get_db)):
    user, via_step = _setup_user(request, db, payload.mfa_token)
    mfa = db.get(UserMFA, user.id)
    if not mfa or mfa.enabled:
        raise HTTPException(409, "Start the set-up again.")
    if not auth_security.verify_totp(mfa, payload.code):
        db.rollback()
        raise HTTPException(400, CODE_WRONG)
    mfa.enabled, mfa.enabled_at = True, datetime.utcnow()
    codes = auth_security.new_recovery_codes(db, user.id)
    auth_security.security_notice(db, user.id, "Two-step sign-in was turned on")
    audit.record(db, "mfa.enabled", actor_id=user.id)
    db.commit()
    reply = {"enabled": True, "recovery_codes": codes}
    if via_step:
        reply["session"] = sessions.start(db, user, request, response).model_dump(mode="json")
    return reply


class MFADisable(BaseModel):
    password: str = Field(max_length=256)
    code: str = Field(max_length=12)


@router.post("/mfa/disable")
def disable_mfa(payload: MFADisable, request: Request, db: Session = Depends(get_db)):
    user = _signed_in(request, db)
    if auth_security.mfa_required_for(user.role.value):
        raise HTTPException(403, "Two-step sign-in is required for your role.")
    mfa = db.get(UserMFA, user.id)
    if not mfa or not mfa.enabled:
        raise HTTPException(409, "Two-step sign-in is not on.")
    if not verify_password(payload.password, user.hashed_password) or not auth_security.verify_totp(mfa, payload.code):
        db.rollback()
        raise HTTPException(403, "Password or code is not right.")
    db.query(MFARecoveryCode).filter(MFARecoveryCode.user_id == user.id).delete()
    db.delete(mfa)
    auth_security.security_notice(db, user.id, "Two-step sign-in was turned off")
    audit.record(db, "mfa.disabled", actor_id=user.id)
    db.commit()
    return {"enabled": False}


@router.get("/mfa/status")
def mfa_status(request: Request, db: Session = Depends(get_db)):
    user = _signed_in(request, db)
    mfa = db.get(UserMFA, user.id)
    left = db.query(MFARecoveryCode).filter(MFARecoveryCode.user_id == user.id,
                                            MFARecoveryCode.used_at.is_(None)).count()
    return {"enabled": bool(mfa and mfa.enabled), "required": auth_security.mfa_required_for(user.role.value),
            "recovery_codes_left": left}


class MFACode(BaseModel):
    code: str = Field(max_length=12)


@router.post("/mfa/recovery-codes")
def new_codes(payload: MFACode, request: Request, db: Session = Depends(get_db)):
    user = _signed_in(request, db)
    mfa = db.get(UserMFA, user.id)
    if not mfa or not mfa.enabled or not auth_security.verify_totp(mfa, payload.code):
        db.rollback()
        raise HTTPException(403, CODE_WRONG)
    codes = auth_security.new_recovery_codes(db, user.id)
    auth_security.security_notice(db, user.id, "New recovery codes were made (old ones no longer work)")
    audit.record(db, "mfa.recovery_codes", actor_id=user.id)
    db.commit()
    return {"recovery_codes": codes}


# ---------------------------------------------------------------- sessions
@router.post("/refresh", response_model=Token)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """New access token from the HttpOnly refresh cookie (which rotates)."""
    sessions.check_csrf(request)
    return sessions.refresh(db, request.cookies.get(sessions.REFRESH_COOKIE), response)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Signs this device out: the session is revoked, so its tokens stop working."""
    sessions.check_csrf(request)
    sid = (request.cookies.get(sessions.REFRESH_COOKIE) or "").partition(".")[0]
    found = sessions.resolve(db, sessions.bearer(request))
    for s in {sid, found[1]["sid"] if found else ""} - {""}:
        sessions.revoke(db, s, "logout")
    db.commit()
    sessions.clear_cookie(response)
    return {"ok": True}


@router.post("/logout-all")
def logout_all(request: Request, response: Response, db: Session = Depends(get_db)):
    user = _signed_in(request, db)
    count = sessions.revoke_all(db, user.id, "logout-all")
    auth_security.security_notice(db, user.id, "You signed out on all devices")
    db.commit()
    sessions.clear_cookie(response)
    return {"ok": True, "signed_out_devices": count}


@router.get("/sessions")
def my_sessions(request: Request, db: Session = Depends(get_db)):
    user = _signed_in(request, db)
    return sessions.list_for(db, user.id, request.state.session_id)


# ---------------------------------------------------------------- item 22
class DeleteAccount(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    confirm: str = Field(max_length=20)


@router.get("/my-data")
def my_data(request: Request, db: Session = Depends(get_db)):
    """Download everything Sanadi stores about you, as JSON."""
    from fastapi.responses import JSONResponse

    from backend.services import account_service

    me = _signed_in(request, db)
    data = account_service.export_data(db, me)
    audit.record(db, "data.export", actor_id=me.id, subject_id=me.id)
    db.commit()
    return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="sanadi-my-data.json"'})


@router.post("/delete-account")
def delete_account(payload: DeleteAccount, request: Request, response: Response, db: Session = Depends(get_db)):
    """Delete your account and all your data. Needs your password and the word DELETE."""
    from backend.services import account_service

    me = _signed_in(request, db)
    if payload.confirm.strip().upper() != "DELETE":
        raise HTTPException(400, 'Type DELETE to confirm.')
    if not verify_password(payload.password, me.hashed_password):
        raise HTTPException(403, "That password is not right.")
    uid, role = me.id, me.role.value
    try:
        result = account_service.delete_account(db, me)
        audit.record(db, "account.deleted", actor_id=uid, subject_id=uid, detail=f"role={role}")
        db.commit()
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    sessions.clear_cookie(response)
    return result
