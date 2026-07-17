import secrets
import requests
from flask import Blueprint, render_template, redirect, url_for, flash, request, session, current_app, make_response
from flask_login import login_user, logout_user, login_required, current_user
from app.models import db, User
from app.utils.jwt_auth import generate_token, decode_token
from app.utils.mail import send_reset_email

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
        
        # First user registered gets admin role as a convenience, others get candidate
        if User.query.count() == 0:
            new_user.role = 'admin'
        else:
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
        email = request.form.get('email')
        password = request.form.get('password')
        remember = True if request.form.get('remember') else False
        
        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash('Invalid email or password.', 'danger')
            return redirect(url_for('auth.login'))
            
        login_user(user, remember=remember)
        
        # Generate JWT token
        jwt_token = generate_token(user.id)
        
        next_url = url_for('admin.admin_dashboard') if user.role == 'admin' else url_for('candidate.dashboard')
        response = make_response(redirect(next_url))
        response.set_cookie('jwt_token', jwt_token, httponly=True, max_age=3600*24*7 if remember else 3600)
        
        flash('Successfully logged in!', 'success')
        return response
        
    return render_template('login.html')

@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    response = make_response(redirect(url_for('auth.login')))
    response.delete_cookie('jwt_token')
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
        f"&client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&scope=openid%20email%20profile"
        f"&state={state}"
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
        token_resp = requests.post(token_url, data=data)
        token_data = token_resp.json()
        access_token = token_data.get('access_token')
        
        if not access_token:
            flash('Failed to retrieve access token from Google.', 'danger')
            return redirect(url_for('auth.login'))
            
        userinfo_url = "https://www.googleapis.com/oauth2/v3/userinfo"
        userinfo_resp = requests.get(userinfo_url, headers={'Authorization': f'Bearer {access_token}'})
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
            if updated:
                db.session.commit()
                
        # Log user in using Flask-Login session
        login_user(user)
        
        # Generate JWT token
        jwt_token = generate_token(user.id)
        
        next_url = url_for('admin.admin_dashboard') if user.role == 'admin' else url_for('candidate.dashboard')
        response = make_response(redirect(next_url))
        response.set_cookie('jwt_token', jwt_token, httponly=True, max_age=3600*24*7)
        
        flash(f'Successfully logged in with Google as {user.username}!', 'success')
        return response
        
    except Exception as e:
        flash(f'An error occurred during Google authentication: {str(e)}', 'danger')
        return redirect(url_for('auth.login'))

# ==========================================
# FORGOT & RESET PASSWORD ROUTES
# ==========================================

@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for('candidate.dashboard'))
        
    if request.method == 'POST':
        email = request.form.get('email')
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
            
        flash('If that email is registered, we have sent a password reset link to it. Please check your inbox (or console if SMTP is not set up).', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('forgot_password.html')

@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for('candidate.dashboard'))
        
    payload = decode_token(token)
    if not payload or 'sub' not in payload:
        flash('The password reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.forgot_password'))
        
    user = User.query.get(payload['sub'])
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('auth.forgot_password'))
        
    if request.method == 'POST':
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if not password or not confirm_password:
            flash('Password fields are required.', 'danger')
            return render_template('reset_password.html', token=token)
            
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('reset_password.html', token=token)
            
        user.set_password(password)
        db.session.commit()
        
        flash('Your password has been reset successfully! Please sign in with your new password.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('reset_password.html', token=token)

