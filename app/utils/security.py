import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import struct
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, session

from app.models import SecurityAuditLog, UserSession, UserSettings, db

# ==========================================================================
# IN-MEMORY SLIDING-WINDOW RATE LIMITER
# ==========================================================================
_rate_lock = threading.Lock()
_rate_buckets = defaultdict(deque)


def check_rate_limit(bucket_key, max_attempts=5, window_seconds=300):
    """
    Returns (allowed: bool, retry_after_seconds: int).
    """
    now = time.monotonic()
    with _rate_lock:
        dq = _rate_buckets[bucket_key]
        cutoff = now - window_seconds
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= max_attempts:
            retry_after = max(1, int(window_seconds - (now - dq[0])))
            return False, retry_after
        dq.append(now)
        return True, 0


def reset_rate_limit(bucket_key):
    with _rate_lock:
        _rate_buckets.pop(bucket_key, None)


# ==========================================================================
# PASSWORD STRENGTH VALIDATION
# ==========================================================================
def evaluate_password_strength(password):
    """
    Evaluates password strength.
    Returns (score 0..4, label: str, issues: list[str]).
    """
    pw = password or ""
    issues = []
    checks = 0

    if len(pw) >= 8:
        checks += 1
    else:
        issues.append("At least 8 characters")

    if re.search(r"[A-Z]", pw):
        checks += 1
    else:
        issues.append("One uppercase letter")

    if re.search(r"[a-z]", pw):
        checks += 1
    else:
        issues.append("One lowercase letter")

    if re.search(r"\d", pw):
        checks += 1
    else:
        issues.append("One number")

    if re.search(r"[^A-Za-z0-9]", pw):
        checks += 1
    else:
        issues.append("One special character")

    if checks <= 1:
        return 1, "Weak", issues
    if checks == 2:
        return 2, "Fair", issues
    if checks == 3:
        return 3, "Good", issues
    if checks == 4:
        return 3, "Strong", issues
    return 4, "Very Strong", issues


# ==========================================================================
# FERNET ENCRYPTION FOR TOTP SECRETS AT REST
# ==========================================================================
def _get_fernet():
    secret = (current_app.config.get("SECRET_KEY") or "dev-fallback-key").encode("utf-8")
    derived = hashlib.sha256(b"mrcoach-totp-key:" + secret).digest()
    key = base64.urlsafe_b64encode(derived)
    return Fernet(key)


def encrypt_secret(plaintext):
    if not plaintext:
        return None
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext):
    if not ciphertext:
        return None
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return None


# ==========================================================================
# RFC 6238 TOTP (6-DIGIT, 30s STEP, HMAC-SHA1)
# ==========================================================================
def generate_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_at(secret_b32, counter, digits=6):
    padded = secret_b32.upper() + "=" * ((8 - len(secret_b32) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code_int).zfill(digits)


def verify_totp_code(secret_b32, code, window=1, digits=6):
    if not secret_b32 or not code:
        return False
    cleaned = re.sub(r"\s+", "", str(code))
    if not re.fullmatch(r"\d{" + str(digits) + r"}", cleaned):
        return False
    now_counter = int(time.time()) // 30
    for delta in range(-window, window + 1):
        expected = _totp_at(secret_b32, now_counter + delta, digits=digits)
        if hmac.compare_digest(expected, cleaned):
            return True
    return False


def build_otpauth_uri(email, secret_b32, issuer="Mr.Coach"):
    label = quote(f"{issuer}:{email}", safe=":")
    return (
        f"otpauth://totp/{label}"
        f"?secret={secret_b32}"
        f"&issuer={quote(issuer, safe='')}"
        f"&algorithm=SHA1&digits=6&period=30"
    )


# ==========================================================================
# ONE-TIME RECOVERY CODES (HASHED AT REST)
# ==========================================================================
def _hash_recovery_code(code):
    normalized = re.sub(r"[^A-Za-z0-9]", "", (code or "").upper())
    salt = (current_app.config.get("SECRET_KEY") or "dev-fallback-key").encode("utf-8")
    return hmac.new(salt, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_recovery_codes(count=8):
    plain_codes = []
    hashed_codes = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()  # 8 hex chars -> XXXX-XXXX
        formatted = f"{raw[:4]}-{raw[4:]}"
        plain_codes.append(formatted)
        hashed_codes.append(_hash_recovery_code(formatted))
    return plain_codes, hashed_codes


def get_remaining_recovery_count(user):
    if not user.recovery_codes_json:
        return 0
    try:
        items = json.loads(user.recovery_codes_json)
        return len(items) if isinstance(items, list) else 0
    except Exception:
        return 0


def consume_recovery_code(user, candidate_code):
    if not user.recovery_codes_json or not candidate_code:
        return False
    try:
        stored = json.loads(user.recovery_codes_json)
        if not isinstance(stored, list):
            return False
    except Exception:
        return False

    cand_hash = _hash_recovery_code(candidate_code)
    matched_idx = None
    for idx, h in enumerate(stored):
        if hmac.compare_digest(str(h), cand_hash):
            matched_idx = idx
            break

    if matched_idx is None:
        return False

    stored.pop(matched_idx)
    user.recovery_codes_json = json.dumps(stored)
    db.session.commit()
    return True


# ==========================================================================
# CLIENT INFO PARSING (NO FAKE GEOLOCATION)
# ==========================================================================
def parse_client_info(req):
    ua = (req.headers.get("User-Agent") or "").strip()
    forwarded = (req.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    ip_addr = forwarded or req.remote_addr or "Unknown"

    # Device / OS detection
    ua_l = ua.lower()
    if "iphone" in ua_l:
        device = "iPhone (iOS)"
    elif "ipad" in ua_l:
        device = "iPad (iPadOS)"
    elif "android" in ua_l:
        device = "Android Device"
    elif "windows" in ua_l:
        device = "Windows PC"
    elif "mac os x" in ua_l or "macintosh" in ua_l:
        device = "Mac"
    elif "linux" in ua_l:
        device = "Linux PC"
    elif "cros" in ua_l:
        device = "Chromebook"
    else:
        device = "Unknown Device"

    # Browser detection
    if "edg/" in ua_l or "edge/" in ua_l:
        browser = "Microsoft Edge"
    elif "opr/" in ua_l or "opera" in ua_l:
        browser = "Opera"
    elif "chrome/" in ua_l and "chromium" not in ua_l:
        browser = "Google Chrome"
    elif "firefox/" in ua_l:
        browser = "Mozilla Firefox"
    elif "safari/" in ua_l and "chrome/" not in ua_l:
        browser = "Safari"
    elif "curl/" in ua_l:
        browser = "cURL Client"
    else:
        browser = "Browser / Client"

    # Honest approximate location hint without external network lookup
    location = "Unavailable"
    try:
        ip_obj = ipaddress.ip_address(ip_addr)
        if ip_obj.is_loopback:
            location = "Localhost (This Computer)"
        elif ip_obj.is_private:
            location = "Private Local Network"
        else:
            location = "Public IP (Geo lookup disabled)"
    except ValueError:
        location = "Unavailable"

    return {
        "ip_address": ip_addr[:64],
        "device_name": device[:120],
        "browser_name": browser[:120],
        "location_hint": location[:120],
        "user_agent": ua[:512],
    }


# ==========================================================================
# SETTINGS, SESSIONS & SECURITY AUDIT LOGGING
# ==========================================================================
def get_or_create_user_settings(user_id):
    settings = UserSettings.query.filter_by(user_id=user_id).first()
    if not settings:
        settings = UserSettings(user_id=user_id)
        db.session.add(settings)
        db.session.commit()
    return settings


def log_security_event(user_id, event_type, description, req=None, is_suspicious=False):
    info = parse_client_info(req) if req is not None else {
        "ip_address": "Unknown",
        "device_name": "System",
        "browser_name": "Server",
        "location_hint": "Unavailable",
    }
    entry = SecurityAuditLog(
        user_id=user_id,
        event_type=event_type[:64],
        description=description[:256],
        ip_address=info["ip_address"],
        device_name=info["device_name"],
        browser_name=info["browser_name"],
        location_hint=info["location_hint"],
        is_suspicious=bool(is_suspicious),
    )
    db.session.add(entry)
    db.session.commit()
    return entry


def detect_suspicious_login(user_id, req):
    """
    Returns (is_suspicious: bool, reason: str) if the current login comes from
    a device/browser/IP combination not seen in the user's prior successful logins.
    """
    prev_logins = (
        SecurityAuditLog.query
        .filter_by(user_id=user_id, event_type="login_success")
        .order_by(SecurityAuditLog.created_at.desc())
        .limit(10)
        .all()
    )
    if not prev_logins:
        return False, ""

    info = parse_client_info(req)
    seen_ips = {e.ip_address for e in prev_logins}
    seen_devices = {(e.device_name, e.browser_name) for e in prev_logins}

    reasons = []
    if info["ip_address"] not in seen_ips:
        reasons.append(f"new IP ({info['ip_address']})")
    if (info["device_name"], info["browser_name"]) not in seen_devices:
        reasons.append(f"new device/browser ({info['device_name']} / {info['browser_name']})")

    if reasons:
        return True, "Sign-in from " + " and ".join(reasons)
    return False, ""


def create_user_session(user, req, remember=False):
    settings = get_or_create_user_settings(user.id)
    timeout_mins = settings.auto_logout_minutes if settings.auto_logout_minutes in (15, 30, 60) else 30
    info = parse_client_info(req)
    token = secrets.token_urlsafe(32)
    now = datetime.utcnow()
    expires_at = now + timedelta(minutes=timeout_mins)

    sess_rec = UserSession(
        user_id=user.id,
        session_token=token,
        device_name=info["device_name"],
        browser_name=info["browser_name"],
        ip_address=info["ip_address"],
        location_hint=info["location_hint"],
        user_agent=info["user_agent"],
        created_at=now,
        last_active_at=now,
        expires_at=expires_at,
    )
    db.session.add(sess_rec)
    db.session.commit()
    session["sid"] = token
    session.permanent = bool(remember)
    return sess_rec


def revoke_current_session():
    sid = session.pop("sid", None)
    if sid:
        sess_rec = UserSession.query.filter_by(session_token=sid).first()
        if sess_rec and not sess_rec.is_revoked:
            sess_rec.is_revoked = True
            db.session.commit()


def revoke_other_sessions(user_id, keep_sid=None):
    q = UserSession.query.filter_by(user_id=user_id, is_revoked=False)
    if keep_sid:
        q = q.filter(UserSession.session_token != keep_sid)
    sessions = q.all()
    for s in sessions:
        s.is_revoked = True
    db.session.commit()
    return len(sessions)
