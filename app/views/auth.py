import secrets
from datetime import datetime
from urllib.parse import quote
import requests
from flask import Blueprint, render_template, redirect, url_for, flash, request, session, current_app, make_response
from flask_login import login_user, logout_user, login_required, current_user
from app.models import db, User
from app.utils.jwt_auth import generate_token, decode_token
from app.utils.mail import send_reset_email
from app.utils.security import (
    check_rate_limit,
    consume_recovery_code,
    create_user_session,
    decrypt_secret,
    detect_suspicious_login,
    log_security_event,
    revoke_current_session,
    verify_totp_code,
)

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('candidate.dashboard'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if not username or not email or not password:
            flash('All fields are required.', 'danger')
            return redirect(url_for('auth.register'))
            
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('auth.register'))
            
        existing_username = User.query.filter_by(username=username).first()
        if existing_username:
            flash('Username already exists.', 'danger')
            return redirect(url_for('auth.register'))
            
        existing_email = User.query.filter_by(email=email).first()
        if existing_email:
            flash('Email already registered.', 'danger')
            return redirect(url_for('auth.register'))
            
        new_user = User(username=username, email=email)
        new_user.set_password(password)
        
        new_user.role = 'candidate'
            
        db.session.add(new_user)
        db.session.commit()
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('register.html')

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('candidate.dashboard'))
        
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        remember = True if request.form.get('remember') else False

        allowed, retry = check_rate_limit(f"login:{request.remote_addr}:{email.lower()}", max_attempts=10, window_seconds=300)
        if not allowed:
            flash(f'Too many login attempts. Please wait {retry} seconds and try again.', 'danger')
            return redirect(url_for('auth.login'))
        
        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            if user:
                log_security_event(user.id, 'login_failed', 'Failed password sign-in attempt.', request, is_suspicious=True)
            flash('Invalid email or password.', 'danger')
            return redirect(url_for('auth.login'))

        if user.status == 'Suspended':
            flash('Your account has been suspended. Please contact an administrator.', 'danger')
            return redirect(url_for('auth.login'))

        if user.totp_enabled:
            session['pending_2fa_user_id'] = user.id
            session['pending_2fa_remember'] = remember
            return redirect(url_for('auth.verify_2fa'))

        return _finalize_login(user, remember=remember, method='password')
        
    return render_template('login.html')

def _finalize_login(user, remember=False, method='password'):
    is_susp, susp_reason = detect_suspicious_login(user.id, request)
    user.last_login = datetime.utcnow()
    db.session.commit()

    login_user(user, remember=remember)
    create_user_session(user, request, remember=remember)
    log_security_event(
        user.id,
        'login_success',
        f'Signed in via {method}.' + (f' ({susp_reason})' if is_susp else ''),
        request,
        is_suspicious=is_susp,
    )
    if is_susp:
        flash(f'Security Notice: {susp_reason}. If this was not you, change your password in Settings.', 'warning')
    else:
        flash('Successfully logged in!' if method == 'password' else f'Successfully logged in with Google as {user.username}!', 'success')

    jwt_token = generate_token(user.id)
    next_url = url_for('admin.admin_dashboard') if user.role == 'admin' else url_for('candidate.dashboard')
    response = make_response(redirect(next_url))
    response.set_cookie(
        'jwt_token',
        jwt_token,
        httponly=True,
        secure=current_app.config['SESSION_COOKIE_SECURE'],
        samesite='Lax',
        max_age=3600 * 24 * 7 if remember else 3600,
    )
    return response

@auth_bp.route('/auth/2fa', methods=['GET', 'POST'])
def verify_2fa():
    pending_id = session.get('pending_2fa_user_id')
    if not pending_id:
        return redirect(url_for('auth.login'))

    user = db.session.get(User, pending_id)
    if not user or not user.totp_enabled:
        session.pop('pending_2fa_user_id', None)
        session.pop('pending_2fa_remember', None)
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        allowed, retry = check_rate_limit(f"2fa_login:{user.id}", max_attempts=6, window_seconds=300)
        if not allowed:
            flash(f'Too many 2FA attempts. Please wait {retry} seconds.', 'danger')
            return render_template('verify_2fa.html')

        code = (request.form.get('code') or '').strip()
        secret = decrypt_secret(user.totp_secret_enc)
        valid_totp = bool(secret and verify_totp_code(secret, code))
        valid_recovery = False if valid_totp else consume_recovery_code(user, code)

        if not valid_totp and not valid_recovery:
            log_security_event(user.id, 'login_failed', 'Failed 2FA verification attempt.', request, is_suspicious=True)
            flash('Invalid verification or recovery code. Please try again.', 'danger')
            return render_template('verify_2fa.html')

        remember = bool(session.pop('pending_2fa_remember', False))
        session.pop('pending_2fa_user_id', None)
        if valid_recovery:
            log_security_event(user.id, 'recovery_code_used', 'Signed in using a one-time recovery code.', request, is_suspicious=True)
        return _finalize_login(user, remember=remember, method='password+2FA' if valid_totp else 'recovery_code')

    return render_template('verify_2fa.html')

@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    log_security_event(current_user.id, 'logout', 'Signed out of session.', request)
    revoke_current_session()
    logout_user()
    response = make_response(redirect(url_for('auth.login')))
    response.delete_cookie(
        'jwt_token',
        secure=current_app.config['SESSION_COOKIE_SECURE'],
        httponly=True,
        samesite='Lax',
    )
    flash('You have been logged out.', 'info')
    return response

# ==========================================
# GOOGLE OAUTH 2.0 ROUTES
# ==========================================

@auth_bp.route('/auth/google')
def google_login():
    client_id = current_app.config.get('GOOGLE_CLIENT_ID')
    if not client_id:
        flash('Google Client ID is not configured. Please add GOOGLE_CLIENT_ID environment variable.', 'danger')
        return redirect(url_for('auth.login'))
        
    redirect_uri = url_for('auth.google_callback', _external=True)
    state = secrets.token_hex(16)
    session['oauth_state'] = state
    
    google_auth_url = (
        "https://accounts.google.com/o/oauth2/v2/auth"
        f"?response_type=code"
        f"&client_id={quote(client_id, safe='')}"
        f"&redirect_uri={quote(redirect_uri, safe='')}"
        f"&scope=openid%20email%20profile"
        f"&state={quote(state, safe='')}"
    )
    return redirect(google_auth_url)

@auth_bp.route('/auth/google/callback')
def google_callback():
    state = request.args.get('state')
    if not state or state != session.pop('oauth_state', None):
        flash('Authentication failed: CSRF state verification failed.', 'danger')
        return redirect(url_for('auth.login'))
        
    code = request.args.get('code')
    if not code:
        flash('Authentication failed: Missing authorization code.', 'danger')
        return redirect(url_for('auth.login'))
        
    client_id = current_app.config.get('GOOGLE_CLIENT_ID')
    client_secret = current_app.config.get('GOOGLE_CLIENT_SECRET')
    redirect_uri = url_for('auth.google_callback', _external=True)
    
    token_url = "https://oauth2.googleapis.com/token"
    data = {
        'code': code,
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': redirect_uri,
        'grant_type': 'authorization_code'
    }
    
    try:
        token_resp = requests.post(token_url, data=data, timeout=15)
        token_data = token_resp.json()
        access_token = token_data.get('access_token')
        
        if not access_token:
            flash('Failed to retrieve access token from Google.', 'danger')
            return redirect(url_for('auth.login'))
            
        userinfo_url = "https://www.googleapis.com/oauth2/v3/userinfo"
        userinfo_resp = requests.get(userinfo_url, headers={'Authorization': f'Bearer {access_token}'}, timeout=15)
        user_info = userinfo_resp.json()
        
        email = user_info.get('email')
        google_id = user_info.get('sub')
        name = user_info.get('name') or email.split('@')[0]
        profile_pic = user_info.get('picture')
        
        if not email:
            flash('Failed to get email from Google account.', 'danger')
            return redirect(url_for('auth.login'))
            
        # Find or create user
        user = User.query.filter((User.google_id == google_id) | (User.email == email)).first()
        
        if not user:
            username = name.replace(' ', '_').lower()
            existing_user = User.query.filter_by(username=username).first()
            if existing_user:
                username = f"{username}_{secrets.token_hex(3)}"
                
            user = User(
                username=username,
                email=email,
                google_id=google_id,
                profile_pic=profile_pic,
                role='admin' if User.query.count() == 0 else 'candidate'
            )
            db.session.add(user)
            db.session.commit()
        else:
            updated = False
            if not user.google_id:
                user.google_id = google_id
                updated = True
            if not user.profile_pic:
                user.profile_pic = profile_pic
                updated = True
            if user.status == 'Suspended':
                flash('Your account has been suspended. Please contact an administrator.', 'danger')
                return redirect(url_for('auth.login'))
            user.last_login = datetime.utcnow()
            db.session.commit()
                
        if user.totp_enabled:
            session['pending_2fa_user_id'] = user.id
            session['pending_2fa_remember'] = True
            return redirect(url_for('auth.verify_2fa'))

        return _finalize_login(user, remember=True, method='Google OAuth')
        
    except Exception as e:
        flash(f'An error occurred during Google authentication: {str(e)}', 'danger')
        return redirect(url_for('auth.login'))

# ==========================================
# FORGOT & RESET PASSWORD ROUTES
# ==========================================

@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('candidate.dashboard'))
        
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        if not email:
            flash('Email is required.', 'danger')
            return redirect(url_for('auth.forgot_password'))
            
        user = User.query.filter_by(email=email).first()
        # To prevent user enumeration attacks, we show the same message regardless of whether the email exists.
        # But we only send the email if the user exists.
        if user:
            # Generate reset token with 15 mins expiry (900 seconds)
            token = generate_token(user.id, expires_in=900)
            base_url = request.url_root
            send_reset_email(user, token, base_url)
            
        flash('If that email is registered and email delivery is configured, a password reset link has been sent.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('forgot_password.html')

@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('candidate.dashboard'))
        
    payload = decode_token(token)
    if not payload or 'sub' not in payload:
        flash('The password reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.forgot_password'))
        
    try:
        user_id = int(payload['sub'])
    except (TypeError, ValueError):
        flash('The password reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    user = db.session.get(User, user_id)
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('auth.forgot_password'))
        
    if request.method == 'POST':
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if not password or not confirm_password:
            flash('Password fields are required.', 'danger')
            return render_template('reset_password.html', token=token)

        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'danger')
            return render_template('reset_password.html', token=token)
            
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('reset_password.html', token=token)
            
        user.set_password(password)
        db.session.commit()
        
        flash('Your password has been reset successfully! Please sign in with your new password.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('reset_password.html', token=token)

