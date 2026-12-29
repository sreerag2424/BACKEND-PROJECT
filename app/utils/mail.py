import requests
from flask import current_app


RESEND_ENDPOINT = 'https://api.resend.com/emails'


def _send_email(to_address, subject, html_content, text_content):
    api_key = current_app.config.get('RESEND_API_KEY')
    sender = current_app.config.get('MAIL_DEFAULT_SENDER')
    if not api_key or not sender:
        current_app.logger.error('Email delivery is unavailable: Resend is not configured.')
        return False

    try:
        response = requests.post(
            RESEND_ENDPOINT,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            json={
                'from': sender,
                'to': [to_address],
                'subject': subject,
                'html': html_content,
                'text': text_content,
            },
            timeout=15,
        )
        response.raise_for_status()
        return True
    except requests.RequestException as error:
        status = getattr(getattr(error, 'response', None), 'status_code', None)
        current_app.logger.error(
            'Email API request failed%s.',
            f' with HTTP {status}' if status else f' ({type(error).__name__})',
        )
        return False

def send_reset_email(user, token, base_url):
    """
    Sends a password reset email through the configured HTTPS email API.
    """
    reset_url = f"{base_url.rstrip('/')}/reset-password/{token}"

    # HTML Content with a styled button
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{
                font-family: 'Inter', sans-serif;
                background-color: #f3f4f6;
                margin: 0;
                padding: 40px 20px;
                color: #1f2937;
            }}
            .card {{
                max-width: 500px;
                margin: 0 auto;
                background-color: #ffffff;
                border-radius: 16px;
                padding: 40px;
                box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
                border: 1px solid #e5e7eb;
            }}
            .header {{
                text-align: center;
                margin-bottom: 30px;
            }}
            .logo {{
                font-size: 24px;
                font-weight: 800;
                color: #2563eb;
                background: linear-gradient(135deg, #3b82f6 0%, #8b5cf6 100%);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
            }}
            .title {{
                font-size: 20px;
                font-weight: 700;
                margin-top: 10px;
                color: #111827;
            }}
            .btn-container {{
                text-align: center;
                margin: 35px 0;
            }}
            .btn {{
                background: linear-gradient(135deg, #3b82f6 0%, #8b5cf6 100%);
                color: #ffffff !important;
                text-decoration: none;
                padding: 14px 30px;
                border-radius: 9999px;
                font-weight: 600;
                display: inline-block;
                box-shadow: 0 4px 14px 0 rgba(59, 130, 246, 0.3);
                transition: transform 0.2s ease;
            }}
            .link-alt {{
                font-size: 12px;
                color: #6b7280;
                word-break: break-all;
                margin-top: 25px;
            }}
            .footer {{
                font-size: 12px;
                color: #9ca3af;
                text-align: center;
                margin-top: 30px;
                border-top: 1px solid #f3f4f6;
                padding-top: 20px;
            }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="header">
                <div class="logo">Mr.Coach</div>
                <div class="title">Reset Your Password</div>
            </div>
            <p>Hello <strong>{user.username}</strong>,</p>
            <p>We received a request to reset the password for your account. Click the button below to set a new password. This link is only valid for 15 minutes.</p>
            <div class="btn-container">
                <a href="{reset_url}" class="btn" target="_blank">Reset Password</a>
            </div>
            <p>If you did not request a password reset, please ignore this email.</p>
            <div class="link-alt">
                If the button doesn't work, copy and paste this URL into your browser:<br>
                <a href="{reset_url}" target="_blank">{reset_url}</a>
            </div>
            <div class="footer">
                &copy; 2026 Mr.Coach. All rights reserved.
            </div>
        </div>
    </body>
    </html>
    """
    
    text_content = f"""
    Hello {user.username},
    
    We received a request to reset the password for your account. Click the link below to set a new password.
    
    Reset Link: {reset_url}
    
    If you did not request a password reset, please ignore this email.
    """
    
    return _send_email(
        user.email,
        'Reset Your Password - Mr.Coach',
        html_content,
        text_content,
    )


def is_email_configured():
    return all([
        current_app.config.get('RESEND_API_KEY'),
        current_app.config.get('MAIL_DEFAULT_SENDER'),
    ])


def send_verification_email(user, token, base_url):
    """
    Sends an email verification link. Returns (configured: bool, ok: bool).
    """
    verify_url = f"{base_url.rstrip('/')}/settings/verify-email/{token}"

    if not is_email_configured():
        return False, False

    html_content = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:520px;margin:0 auto;padding:24px;border:1px solid #e5e7eb;border-radius:16px;">
        <h2 style="color:#2563eb;margin-top:0;">Verify your email address</h2>
        <p>Hello <strong>{user.username}</strong>,</p>
        <p>Confirm your email address for your Mr.Coach account by clicking the button below. This link expires in 24 hours.</p>
        <p style="margin:24px 0;">
            <a href="{verify_url}" style="background:#2563eb;color:#fff;padding:12px 24px;border-radius:999px;text-decoration:none;font-weight:600;">Verify Email</a>
        </p>
        <p style="font-size:12px;color:#6b7280;word-break:break-all;">Or open: {verify_url}</p>
    </div>
    """
    text_content = f"Hello {user.username},\n\nVerify your Mr.Coach email by opening:\n{verify_url}\n\nThis link expires in 24 hours.\n"

    return True, _send_email(
        user.email,
        'Verify Your Email - Mr.Coach',
        html_content,
        text_content,
    )
