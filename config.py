import os
import secrets

class Config:
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    IS_PRODUCTION = os.environ.get('FLASK_ENV', '').lower() == 'production'
    SECRET_KEY = os.environ.get('SECRET_KEY') or (
        None if IS_PRODUCTION else secrets.token_urlsafe(32)
    )
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or (
        'sqlite:///' + os.path.join(BASE_DIR, 'interview_coach.db')
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_size': 2,
        'max_overflow': 1,
        'pool_recycle': 300,
    }

    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max upload size
    ALLOWED_EXTENSIONS = {'pdf', 'docx', 'txt'}

    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY') or None
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or SECRET_KEY
    GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID') or None
    GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET') or None

    RESEND_API_KEY = os.environ.get('RESEND_API_KEY') or None
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER') or None

    STORAGE_BACKEND = os.environ.get(
        'STORAGE_BACKEND', 'supabase' if IS_PRODUCTION else 'local'
    ).lower()
    SUPABASE_URL = os.environ.get('SUPABASE_URL', '').rstrip('/') or None
    SUPABASE_SERVICE_ROLE_KEY = os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or None
    SUPABASE_STORAGE_BUCKET = os.environ.get(
        'SUPABASE_STORAGE_BUCKET', 'private-uploads'
    )

    CODE_EXECUTION_ENABLED = os.environ.get(
        'CODE_EXECUTION_ENABLED', 'false'
    ).lower() == 'true'
    JUDGE0_API_URL = os.environ.get('JUDGE0_API_URL', '').rstrip('/') or None
    JUDGE0_API_KEY = os.environ.get('JUDGE0_API_KEY') or None

    DEBUG = not IS_PRODUCTION
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SECURE = IS_PRODUCTION
    REMEMBER_COOKIE_HTTPONLY = True
    PREFERRED_URL_SCHEME = 'https' if IS_PRODUCTION else 'http'
    WTF_CSRF_SSL_STRICT = IS_PRODUCTION

