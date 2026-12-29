import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import current_app

def send_reset_email(user, token, base_url):
    """
    Sends a password reset email to the user with a styled Reset Password button.
    If mail configurations are missing, it logs the reset link to the console as a developer fallback.
    """
    reset_url = f"{base_url.rstrip('/')}/reset-password/{token}"
    
    # Check mail configurations
    mail_server = current_app.config.get('MAIL_SERVER')
    mail_port = current_app.config.get('MAIL_PORT')
    mail_username = current_app.config.get('MAIL_USERNAME')
    mail_password = current_app.config.get('MAIL_PASSWORD')
    mail_sender = current_app.config.get('MAIL_DEFAULT_SENDER')
    
    # Check if SMTP configuration is fully set up
    is_smtp_configured = all([mail_server, mail_port, mail_username, mail_password])
    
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
    
    # Always print/log the reset link as a fallback/developer helper
    print("\n" + "="*80)
    print(f"PASSWORD RESET LINK FOR {user.email}:")
    print(reset_url)
    print("="*80 + "\n")
    
    if not is_smtp_configured:
        current_app.logger.warning("SMTP is not configured. Reset link printed to stdout above.")
        return True
        
    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = "Reset Your Password - Mr.Coach"
        msg['From'] = mail_sender
        msg['To'] = user.email
        
        part1 = MIMEText(text_content, 'plain')
        part2 = MIMEText(html_content, 'html')
        msg.attach(part1)
        msg.attach(part2)
        
        # Connect to SMTP server
        server = smtplib.SMTP(mail_server, mail_port)
        if current_app.config.get('MAIL_USE_TLS'):
            server.starttls()
        server.login(mail_username, mail_password)
        server.sendmail(mail_sender, [user.email], msg.as_string())
        server.quit()
        return True
    except Exception as e:
        current_app.logger.error(f"Failed to send reset password email: {str(e)}")
        print(f"SMTP Error: {str(e)}")
        return False


def is_smtp_configured():
    return all([
        current_app.config.get('MAIL_SERVER'),
        current_app.config.get('MAIL_PORT'),
        current_app.config.get('MAIL_USERNAME'),
        current_app.config.get('MAIL_PASSWORD'),
    ])


def send_verification_email(user, token, base_url):
    """
    Sends an email verification link. Returns (sent_via_smtp: bool, ok: bool).
    When SMTP is not configured, prints the link to stdout for developer testing
    and returns (False, True) so the UI can accurately report SMTP status.
    """
    verify_url = f"{base_url.rstrip('/')}/settings/verify-email/{token}"

    mail_server = current_app.config.get('MAIL_SERVER')
    mail_port = current_app.config.get('MAIL_PORT')
    mail_username = current_app.config.get('MAIL_USERNAME')
    mail_password = current_app.config.get('MAIL_PASSWORD')
    mail_sender = current_app.config.get('MAIL_DEFAULT_SENDER')

    print("\n" + "=" * 80)
    print(f"EMAIL VERIFICATION LINK FOR {user.email}:")
    print(verify_url)
    print("=" * 80 + "\n")

    if not is_smtp_configured():
        current_app.logger.warning("SMTP is not configured. Verification link printed to stdout.")
        return False, True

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

    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = "Verify Your Email - Mr.Coach"
        msg['From'] = mail_sender
        msg['To'] = user.email
        msg.attach(MIMEText(text_content, 'plain'))
        msg.attach(MIMEText(html_content, 'html'))

        server = smtplib.SMTP(mail_server, mail_port, timeout=15)
        if current_app.config.get('MAIL_USE_TLS'):
            server.starttls()
        server.login(mail_username, mail_password)
        server.sendmail(mail_sender, [user.email], msg.as_string())
        server.quit()
        return True, True
    except Exception as e:
        current_app.logger.error(f"Failed to send verification email: {str(e)}")
        return True, False
