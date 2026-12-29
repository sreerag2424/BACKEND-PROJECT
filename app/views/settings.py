import json
import re
from datetime import datetime, timedelta
from io import BytesIO

from flask import (
    Blueprint,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import current_user, login_required, logout_user

from app.models import (
    InterviewSession,
    Resume,
    SecurityAuditLog,
    UserSession,
    UserSkill,
    db,
)
from app.utils.jwt_auth import decode_token, generate_token
from app.utils.mail import is_email_configured, send_verification_email
from app.utils.storage import delete_object
from app.utils.security import (
    build_otpauth_uri,
    check_rate_limit,
    consume_recovery_code,
    decrypt_secret,
    encrypt_secret,
    evaluate_password_strength,
    generate_recovery_codes,
    generate_totp_secret,
    get_or_create_user_settings,
    get_remaining_recovery_count,
    log_security_event,
    revoke_current_session,
    revoke_other_sessions,
    verify_totp_code,
)

settings_bp = Blueprint("settings", __name__)


def _verify_reauth(password_input):
    """
    Requires current password verification for password-based accounts.
    Google-only accounts (no local password_hash) are exempted from password check
    and rely on their active authenticated session + explicit confirmation phrase.
    """
    if current_user.password_hash:
        if not password_input:
            return False, "Please enter your current password to confirm this action."
        if not current_user.check_password(password_input):
            return False, "Current password is incorrect."
    return True, None


def _delete_stored_file(path):
    delete_object(path)


@settings_bp.route("/settings")
@login_required
def settings_page():
    user_settings = get_or_create_user_settings(current_user.id)
    now = datetime.utcnow()
    current_sid = session.get("sid")

    active_sessions = (
        UserSession.query
        .filter_by(user_id=current_user.id, is_revoked=False)
        .filter(UserSession.expires_at >= now)
        .order_by(UserSession.last_active_at.desc())
        .all()
    )

    recent_logs = (
        SecurityAuditLog.query
        .filter_by(user_id=current_user.id)
        .order_by(SecurityAuditLog.created_at.desc())
        .limit(20)
        .all()
    )

    suspicious_count = (
        SecurityAuditLog.query
        .filter_by(user_id=current_user.id, is_suspicious=True)
        .count()
    )

    resumes = (
        Resume.query
        .filter_by(user_id=current_user.id)
        .order_by(Resume.uploaded_at.desc())
        .all()
    )
    interview_count = InterviewSession.query.filter_by(user_id=current_user.id).count()
    skills_count = UserSkill.query.filter_by(user_id=current_user.id).count()

    return render_template(
        "settings.html",
        settings=user_settings,
        active_sessions=active_sessions,
        current_sid=current_sid,
        recent_logs=recent_logs,
        suspicious_count=suspicious_count,
        resumes=resumes,
        interview_count=interview_count,
        skills_count=skills_count,
        email_configured=is_email_configured(),
        recovery_codes_left=get_remaining_recovery_count(current_user),
        has_password=bool(current_user.password_hash),
    )


# ==========================================================================
# GENERAL PREFERENCES
# ==========================================================================
@settings_bp.route("/api/settings/general", methods=["POST"])
@login_required
def update_general_settings():
    data = request.get_json(silent=True) or {}
    user_settings = get_or_create_user_settings(current_user.id)

    theme = (data.get("theme") or user_settings.theme).strip().lower()
    if theme not in ("light", "dark", "system"):
        return jsonify({"success": False, "error": "Invalid theme selection."}), 400

    language = (data.get("language") or user_settings.language).strip().lower()
    if language not in ("en", "hi", "ml", "es", "fr"):
        return jsonify({"success": False, "error": "Invalid language selection."}), 400

    user_settings.theme = theme
    user_settings.language = language
    user_settings.auto_save_drafts = bool(data.get("auto_save_drafts", user_settings.auto_save_drafts))
    user_settings.compact_layout = bool(data.get("compact_layout", user_settings.compact_layout))
    db.session.commit()

    log_security_event(current_user.id, "settings_updated", "Updated general preferences.", request)
    return jsonify({
        "success": True,
        "message": "General preferences saved.",
        "theme": user_settings.theme,
        "language": user_settings.language,
        "auto_save_drafts": user_settings.auto_save_drafts,
        "compact_layout": user_settings.compact_layout,
    })


# ==========================================================================
# NOTIFICATION PREFERENCES
# ==========================================================================
@settings_bp.route("/api/settings/notifications", methods=["POST"])
@login_required
def update_notification_settings():
    data = request.get_json(silent=True) or {}
    user_settings = get_or_create_user_settings(current_user.id)

    for field in (
        "notify_email",
        "notify_interview_reminders",
        "notify_career_recs",
        "notify_resume_tips",
        "notify_security_alerts",
        "notify_in_app",
    ):
        if field in data:
            setattr(user_settings, field, bool(data[field]))

    db.session.commit()
    return jsonify({
        "success": True,
        "message": "Notification preferences saved.",
        "email_configured": is_email_configured(),
    })


# ==========================================================================
# PRIVACY & DATA PREFERENCES
# ==========================================================================
@settings_bp.route("/api/settings/privacy", methods=["POST"])
@login_required
def update_privacy_settings():
    data = request.get_json(silent=True) or {}
    user_settings = get_or_create_user_settings(current_user.id)

    privacy = (data.get("resume_privacy") or user_settings.resume_privacy).strip().lower()
    if privacy not in ("private", "recruiters", "public"):
        return jsonify({"success": False, "error": "Invalid privacy level."}), 400

    user_settings.resume_privacy = privacy
    if "allow_ai_processing" in data:
        user_settings.allow_ai_processing = bool(data["allow_ai_processing"])
    if "allow_resume_analytics" in data:
        user_settings.allow_resume_analytics = bool(data["allow_resume_analytics"])

    # Keep User.is_public synchronized with privacy setting
    current_user.is_public = (privacy == "public")
    db.session.commit()

    log_security_event(current_user.id, "settings_updated", f"Updated privacy settings ({privacy}).", request)
    return jsonify({
        "success": True,
        "message": "Privacy preferences saved.",
        "resume_privacy": user_settings.resume_privacy,
        "is_public": current_user.is_public,
    })


# ==========================================================================
# SECURITY: PASSWORD CHANGE & STRENGTH
# ==========================================================================
@settings_bp.route("/api/settings/security/password", methods=["POST"])
@login_required
def update_password():
    allowed, retry = check_rate_limit(f"pw_change:{current_user.id}", max_attempts=6, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    current_pwd = data.get("current_password") or ""
    new_pwd = data.get("new_password") or ""
    confirm_pwd = data.get("confirm_password") or ""
    revoke_others = bool(data.get("revoke_others", True))

    if current_user.password_hash:
        if not current_pwd:
            return jsonify({"success": False, "error": "Current password is required."}), 400
        if not current_user.check_password(current_pwd):
            log_security_event(current_user.id, "password_change_failed", "Incorrect current password during change.", request, is_suspicious=True)
            return jsonify({"success": False, "error": "Current password is incorrect."}), 400

    if not new_pwd or not confirm_pwd:
        return jsonify({"success": False, "error": "Please fill in the new and confirmation password fields."}), 400
    if new_pwd != confirm_pwd:
        return jsonify({"success": False, "error": "New passwords do not match."}), 400

    score, label, issues = evaluate_password_strength(new_pwd)
    if len(new_pwd) < 8 or score < 3:
        msg = "Password is too weak. Missing: " + ", ".join(issues) if issues else "Choose a stronger password."
        return jsonify({"success": False, "error": msg, "strength_score": score, "strength_label": label}), 400

    if current_user.password_hash and current_user.check_password(new_pwd):
        return jsonify({"success": False, "error": "New password must be different from your current password."}), 400

    current_user.set_password(new_pwd)
    current_user.password_changed_at = datetime.utcnow()
    db.session.commit()

    revoked_count = 0
    if revoke_others:
        revoked_count = revoke_other_sessions(current_user.id, keep_sid=session.get("sid"))

    log_security_event(current_user.id, "password_changed", "Account password was updated.", request)
    msg = "Password updated successfully!"
    if revoked_count:
        msg += f" Signed out {revoked_count} other active session(s)."
    return jsonify({
        "success": True,
        "message": msg,
        "changed_at": current_user.password_changed_at.strftime("%Y-%m-%d %H:%M UTC"),
        "revoked_count": revoked_count,
    })


# ==========================================================================
# SECURITY: AUTO-LOGOUT & RECOVERY EMAIL
# ==========================================================================
@settings_bp.route("/api/settings/security/auto-logout", methods=["POST"])
@login_required
def update_auto_logout():
    data = request.get_json(silent=True) or {}
    try:
        minutes = int(data.get("auto_logout_minutes", 30))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Invalid timeout value."}), 400

    if minutes not in (15, 30, 60):
        return jsonify({"success": False, "error": "Timeout must be 15, 30, or 60 minutes."}), 400

    user_settings = get_or_create_user_settings(current_user.id)
    user_settings.auto_logout_minutes = minutes
    if "login_alerts" in data:
        user_settings.login_alerts = bool(data["login_alerts"])

    # Immediately enforce new expiration on current session
    sid = session.get("sid")
    if sid:
        sess_rec = UserSession.query.filter_by(session_token=sid, user_id=current_user.id).first()
        if sess_rec:
            sess_rec.expires_at = datetime.utcnow() + timedelta(minutes=minutes)

    db.session.commit()
    log_security_event(current_user.id, "settings_updated", f"Auto-logout set to {minutes} minutes.", request)
    return jsonify({"success": True, "message": f"Automatic logout set to {minutes} minutes.", "auto_logout_minutes": minutes})


@settings_bp.route("/api/settings/security/recovery-email", methods=["POST"])
@login_required
def update_recovery_email():
    allowed, retry = check_rate_limit(f"recovery_email:{current_user.id}", max_attempts=6, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    ok, err = _verify_reauth(data.get("current_password") or "")
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    rec_email = (data.get("recovery_email") or "").strip()
    if rec_email:
        if not re.match(r"^[\w\.-]+@[\w\.-]+\.\w+$", rec_email):
            return jsonify({"success": False, "error": "Please enter a valid recovery email address."}), 400
        if rec_email.lower() == current_user.email.lower():
            return jsonify({"success": False, "error": "Recovery email should be different from your primary email."}), 400

    current_user.recovery_email = rec_email or None
    db.session.commit()
    log_security_event(current_user.id, "settings_updated", "Updated account recovery email.", request)
    return jsonify({"success": True, "message": "Recovery email saved.", "recovery_email": current_user.recovery_email or ""})


# ==========================================================================
# SECURITY: EMAIL VERIFICATION (REAL TOKEN FLOW)
# ==========================================================================
@settings_bp.route("/api/settings/security/verify-email/send", methods=["POST"])
@login_required
def send_email_verification():
    if current_user.email_verified:
        return jsonify({"success": True, "message": "Your email is already verified.", "email_verified": True})

    allowed, retry = check_rate_limit(f"verify_email:{current_user.id}", max_attempts=3, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Please wait {retry} seconds before requesting another verification link."}), 429

    token = generate_token(f"verify:{current_user.id}", expires_in=86400)
    email_configured, ok = send_verification_email(current_user, token, request.url_root)
    if not ok:
        return jsonify({"success": False, "error": "Email delivery failed. Check the Resend API configuration."}), 500

    log_security_event(current_user.id, "email_verification_sent", "Requested email verification link.", request)
    return jsonify({
        "success": True,
        "email_configured": email_configured,
        "message": f"Verification link sent to {current_user.email}.",
    })


@settings_bp.route("/settings/verify-email/<token>")
def verify_email_token(token):
    payload = decode_token(token)
    sub = str((payload or {}).get("sub") or "")
    if not sub.startswith("verify:"):
        flash("The verification link is invalid or has expired.", "danger")
        return redirect(url_for("settings.settings_page" if current_user.is_authenticated else "auth.login"))

    try:
        user_id = int(sub.split(":", 1)[1])
    except (TypeError, ValueError):
        flash("Invalid verification token.", "danger")
        return redirect(url_for("auth.login"))

    from app.models import User
    user = db.session.get(User, user_id)
    if not user:
        flash("Account not found.", "danger")
        return redirect(url_for("auth.login"))

    user.email_verified = True
    user.email_verified_at = datetime.utcnow()
    db.session.commit()
    log_security_event(user.id, "email_verified", "Primary email address verified.", request)
    flash("Your email address has been verified!", "success")
    return redirect(url_for("settings.settings_page" if current_user.is_authenticated else "auth.login") + "#security")


# ==========================================================================
# SECURITY: TWO-FACTOR AUTHENTICATION (RFC 6238 TOTP + RECOVERY CODES)
# ==========================================================================
@settings_bp.route("/api/settings/security/2fa/setup", methods=["POST"])
@login_required
def setup_2fa():
    allowed, retry = check_rate_limit(f"2fa_setup:{current_user.id}", max_attempts=6, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    ok, err = _verify_reauth(data.get("current_password") or "")
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    secret = generate_totp_secret()
    session["pending_totp_secret_enc"] = encrypt_secret(secret)
    uri = build_otpauth_uri(current_user.email, secret, issuer="Mr.Coach")
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))

    return jsonify({
        "success": True,
        "manual_key": grouped,
        "secret": secret,
        "otpauth_uri": uri,
        "message": "Add this key to your authenticator app (Google Authenticator, Authy, 1Password), then enter the 6-digit code to enable 2FA.",
    })


@settings_bp.route("/api/settings/security/2fa/confirm", methods=["POST"])
@login_required
def confirm_2fa():
    allowed, retry = check_rate_limit(f"2fa_confirm:{current_user.id}", max_attempts=8, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip()
    pending_enc = session.get("pending_totp_secret_enc")
    secret = decrypt_secret(pending_enc)
    if not secret:
        return jsonify({"success": False, "error": "2FA setup session expired. Please start setup again."}), 400

    if not verify_totp_code(secret, code):
        return jsonify({"success": False, "error": "Invalid 6-digit code. Check your authenticator app time and try again."}), 400

    plain_codes, hashed_codes = generate_recovery_codes(8)
    current_user.totp_secret_enc = pending_enc
    current_user.totp_enabled = True
    current_user.recovery_codes_json = json.dumps(hashed_codes)
    db.session.commit()
    session.pop("pending_totp_secret_enc", None)

    log_security_event(current_user.id, "2fa_enabled", "Two-factor authentication (TOTP) enabled.", request)
    return jsonify({
        "success": True,
        "message": "Two-factor authentication enabled! Save these recovery codes in a safe place.",
        "recovery_codes": plain_codes,
        "recovery_codes_left": len(plain_codes),
    })


@settings_bp.route("/api/settings/security/2fa/disable", methods=["POST"])
@login_required
def disable_2fa():
    allowed, retry = check_rate_limit(f"2fa_disable:{current_user.id}", max_attempts=6, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    ok, err = _verify_reauth(data.get("current_password") or "")
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    code = (data.get("code") or "").strip()
    secret = decrypt_secret(current_user.totp_secret_enc)
    valid = (secret and verify_totp_code(secret, code)) or consume_recovery_code(current_user, code)
    if not valid:
        return jsonify({"success": False, "error": "Invalid authenticator or recovery code."}), 400

    current_user.totp_enabled = False
    current_user.totp_secret_enc = None
    current_user.recovery_codes_json = None
    db.session.commit()

    log_security_event(current_user.id, "2fa_disabled", "Two-factor authentication disabled.", request, is_suspicious=True)
    return jsonify({"success": True, "message": "Two-factor authentication has been disabled."})


@settings_bp.route("/api/settings/security/2fa/recovery-codes", methods=["POST"])
@login_required
def regenerate_recovery_codes():
    if not current_user.totp_enabled:
        return jsonify({"success": False, "error": "Enable 2FA first to generate recovery codes."}), 400

    data = request.get_json(silent=True) or {}
    ok, err = _verify_reauth(data.get("current_password") or "")
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    plain_codes, hashed_codes = generate_recovery_codes(8)
    current_user.recovery_codes_json = json.dumps(hashed_codes)
    db.session.commit()

    log_security_event(current_user.id, "recovery_codes_regenerated", "Regenerated 2FA recovery codes.", request)
    return jsonify({
        "success": True,
        "message": "New recovery codes generated. Previous codes are now invalid.",
        "recovery_codes": plain_codes,
        "recovery_codes_left": len(plain_codes),
    })


# ==========================================================================
# SECURITY: ACTIVE SESSIONS & LOGOUT ALL DEVICES
# ==========================================================================
@settings_bp.route("/api/settings/security/sessions/<int:session_id>/revoke", methods=["POST"])
@login_required
def revoke_session(session_id):
    sess_rec = db.session.get(UserSession, session_id)
    if not sess_rec or sess_rec.user_id != current_user.id:
        return jsonify({"success": False, "error": "Session not found."}), 404

    sess_rec.is_revoked = True
    db.session.commit()
    is_current = (sess_rec.session_token == session.get("sid"))
    log_security_event(
        current_user.id,
        "session_revoked",
        f"Revoked session on {sess_rec.device_name} / {sess_rec.browser_name}.",
        request,
    )
    if is_current:
        logout_user()
        session.pop("sid", None)
        return jsonify({"success": True, "logged_out": True, "message": "Current session revoked. Redirecting to login..."})
    return jsonify({"success": True, "logged_out": False, "message": "Session revoked successfully."})


@settings_bp.route("/api/settings/security/sessions/revoke-all", methods=["POST"])
@login_required
def revoke_all_sessions():
    data = request.get_json(silent=True) or {}
    include_current = bool(data.get("include_current", False))
    keep_sid = None if include_current else session.get("sid")
    revoked_count = revoke_other_sessions(current_user.id, keep_sid=keep_sid)

    log_security_event(
        current_user.id,
        "logout_all",
        f"Signed out {revoked_count} active session(s).",
        request,
    )
    if include_current:
        logout_user()
        session.pop("sid", None)
        resp = make_response(jsonify({"success": True, "logged_out": True, "message": "Signed out from all devices."}))
        resp.delete_cookie("jwt_token")
        return resp
    return jsonify({
        "success": True,
        "logged_out": False,
        "revoked_count": revoked_count,
        "message": f"Signed out {revoked_count} other active device session(s)." if revoked_count else "No other active sessions found.",
    })


# ==========================================================================
# PRIVACY & DATA: EXPORT, CLEAR INTERVIEWS, CLEAR PERSONAL DATA
# ==========================================================================
@settings_bp.route("/api/settings/data/export", methods=["GET"])
@login_required
def export_personal_data():
    user_settings = get_or_create_user_settings(current_user.id)
    resumes = Resume.query.filter_by(user_id=current_user.id).all()
    sessions_list = InterviewSession.query.filter_by(user_id=current_user.id).all()
    logs = (
        SecurityAuditLog.query
        .filter_by(user_id=current_user.id)
        .order_by(SecurityAuditLog.created_at.desc())
        .limit(100)
        .all()
    )

    # Strictly exclude secrets: password_hash, totp_secret_enc, recovery_codes_json, google_id
    payload = {
        "exported_at": datetime.utcnow().isoformat() + "Z",
        "account": {
            "username": current_user.username,
            "email": current_user.email,
            "email_verified": bool(current_user.email_verified),
            "recovery_email": current_user.recovery_email,
            "role": current_user.role,
            "status": current_user.status,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
            "last_login": current_user.last_login.isoformat() if current_user.last_login else None,
            "totp_enabled": bool(current_user.totp_enabled),
        },
        "profile": {
            "first_name": current_user.first_name,
            "last_name": current_user.last_name,
            "phone": current_user.phone,
            "city": current_user.city,
            "state": current_user.state,
            "country": current_user.country,
            "college": current_user.college,
            "university": current_user.university,
            "degree": current_user.degree,
            "branch": current_user.branch,
            "graduation_year": current_user.graduation_year,
            "about": current_user.about,
            "linkedin": current_user.linkedin,
            "github": current_user.github,
            "portfolio": current_user.portfolio,
            "preferred_role": current_user.preferred_role,
            "skills": [us.skill.name for us in current_user.skills if us.skill],
        },
        "settings": {
            "theme": user_settings.theme,
            "language": user_settings.language,
            "auto_save_drafts": user_settings.auto_save_drafts,
            "compact_layout": user_settings.compact_layout,
            "auto_logout_minutes": user_settings.auto_logout_minutes,
            "login_alerts": user_settings.login_alerts,
            "resume_privacy": user_settings.resume_privacy,
            "allow_ai_processing": user_settings.allow_ai_processing,
            "allow_resume_analytics": user_settings.allow_resume_analytics,
        },
        "resumes": [
            {
                "id": r.id,
                "label": r.label,
                "filename": r.filename,
                "degree": r.degree,
                "specialization": r.specialization,
                "predicted_job_role": r.predicted_job_role,
                "resume_score": r.resume_score,
                "uploaded_at": r.uploaded_at.isoformat() if r.uploaded_at else None,
            }
            for r in resumes
        ],
        "interview_sessions": [
            {
                "id": s.id,
                "title": s.title,
                "category": s.category,
                "difficulty": s.difficulty,
                "status": s.status,
                "score": s.score,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in sessions_list
        ],
        "security_audit_logs": [
            {
                "event_type": log.event_type,
                "description": log.description,
                "device": log.device_name,
                "browser": log.browser_name,
                "ip_address": log.ip_address,
                "location_hint": log.location_hint,
                "is_suspicious": log.is_suspicious,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ],
    }

    log_security_event(current_user.id, "data_exported", "Downloaded personal data JSON archive.", request)
    buffer = BytesIO(json.dumps(payload, indent=2).encode("utf-8"))
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", current_user.username or "user").strip("_") or "user"
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"mrcoach_data_{safe_name}.json",
        mimetype="application/json",
    )


@settings_bp.route("/api/settings/data/clear-interviews", methods=["POST"])
@login_required
def clear_interview_history():
    sessions_list = InterviewSession.query.filter_by(user_id=current_user.id).all()
    count = len(sessions_list)
    for s in sessions_list:
        db.session.delete(s)
    db.session.commit()

    log_security_event(current_user.id, "history_cleared", f"Cleared {count} mock interview session(s).", request)
    return jsonify({"success": True, "deleted_count": count, "message": f"Cleared {count} interview session(s)."})


@settings_bp.route("/api/settings/data/clear-all", methods=["POST"])
@login_required
def clear_all_personal_data():
    allowed, retry = check_rate_limit(f"clear_data:{current_user.id}", max_attempts=5, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    if (data.get("confirm_phrase") or "").strip().upper() != "CLEAR MY DATA":
        return jsonify({"success": False, "error": 'Please type "CLEAR MY DATA" to confirm.'}), 400

    ok, err = _verify_reauth(data.get("current_password") or "")
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    # Delete resumes + local files
    resumes = Resume.query.filter_by(user_id=current_user.id).all()
    for r in resumes:
        _delete_stored_file(r.file_path)
        db.session.delete(r)
    if current_user.profile_pic and current_user.profile_pic.startswith('profiles/'):
        _delete_stored_file(current_user.profile_pic)
    current_user.profile_pic = None

    # Delete interview history & skills
    for s in InterviewSession.query.filter_by(user_id=current_user.id).all():
        db.session.delete(s)
    UserSkill.query.filter_by(user_id=current_user.id).delete()

    # Clear optional personal profile fields while preserving login credentials
    for field in (
        "phone", "dob", "gender", "location", "bio", "college", "degree", "branch",
        "graduation_year", "experience", "current_role", "company", "languages",
        "linkedin", "github", "portfolio", "resume_url", "resume_filename",
        "first_name", "last_name", "country", "state", "city", "address", "pincode",
        "about", "university", "semester", "cgpa", "leetcode", "hackerrank",
        "codechef", "geeksforgeeks", "twitter", "website", "preferred_role",
        "preferred_location", "expected_salary", "work_preference", "job_status",
    ):
        setattr(current_user, field, None)
    current_user.profile_completion = 0
    current_user.is_public = False
    db.session.commit()

    log_security_event(current_user.id, "data_cleared", "Cleared all personal data (kept login account).", request, is_suspicious=True)
    return jsonify({"success": True, "message": "All personal profile data, resumes, skills, and interview history have been cleared."})


@settings_bp.route("/api/settings/account/delete", methods=["POST"])
@login_required
def delete_account_verified():
    allowed, retry = check_rate_limit(f"delete_acct:{current_user.id}", max_attempts=5, window_seconds=300)
    if not allowed:
        return jsonify({"success": False, "error": f"Too many attempts. Please wait {retry} seconds."}), 429

    data = request.get_json(silent=True) or {}
    if (data.get("confirm_phrase") or "").strip().upper() != "DELETE":
        return jsonify({"success": False, "error": 'Please type "DELETE" to permanently delete your account.'}), 400

    ok, err = _verify_reauth(data.get("current_password") or "")
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    # Clean up local uploaded resumes
    for r in Resume.query.filter_by(user_id=current_user.id).all():
        _delete_stored_file(r.file_path)
    if current_user.profile_pic and current_user.profile_pic.startswith('profiles/'):
        _delete_stored_file(current_user.profile_pic)

    username = current_user.username
    revoke_current_session()
    db.session.delete(current_user)
    db.session.commit()
    logout_user()

    flash(f"Account '{username}' has been permanently deleted.", "info")
    resp = make_response(jsonify({"success": True, "redirect": url_for("auth.login")}))
    resp.delete_cookie("jwt_token")
    return resp
