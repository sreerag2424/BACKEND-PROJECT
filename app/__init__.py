import os
from flask import Flask
from flask_login import LoginManager
from app.models import db, User

login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message_category = 'warning'

def create_app(config_class=None):
    app = Flask(__name__)
    # Load .env file manually if it exists
    env_path = os.path.join(app.root_path, '..', '.env')
    if os.path.exists(env_path):
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("'").strip('"'))

    if config_class is None:
        from config import Config
        app.config.from_object(Config)
    else:
        app.config.from_object(config_class)
        
    # Ensure upload folder exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    
    db.init_app(app)
    login_manager.init_app(app)
    
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))
        
    # Register Blueprints
    from app.views.auth import auth_bp
    from app.views.candidate import candidate_bp
    from app.views.admin import admin_bp
    from app.views.settings import settings_bp
    
    app.register_blueprint(auth_bp)
    app.register_blueprint(candidate_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(settings_bp)

    # Server-enforced session revocation & auto-logout expiration
    @app.before_request
    def enforce_session_security():
        from datetime import datetime, timedelta
        from flask import request, session, redirect, url_for, flash, jsonify
        from flask_login import current_user, logout_user
        from app.models import UserSession, UserSettings

        if request.endpoint == 'static' or not request.path or request.path.startswith('/static/'):
            return None
        if not current_user.is_authenticated:
            return None

        sid = session.get('sid')
        if not sid:
            return None

        user_sess = UserSession.query.filter_by(session_token=sid, user_id=current_user.id).first()
        now = datetime.utcnow()
        if not user_sess or user_sess.is_revoked or user_sess.expires_at < now:
            logout_user()
            session.pop('sid', None)
            if request.path.startswith('/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'error': 'Session expired or revoked. Please sign in again.'}), 401
            flash('Your session has expired or was revoked. Please sign in again.', 'warning')
            return redirect(url_for('auth.login'))

        if (now - user_sess.last_active_at).total_seconds() >= 60:
            settings = UserSettings.query.filter_by(user_id=current_user.id).first()
            timeout_mins = settings.auto_logout_minutes if settings and settings.auto_logout_minutes in (15, 30, 60) else 30
            user_sess.last_active_at = now
            user_sess.expires_at = now + timedelta(minutes=timeout_mins)
            db.session.commit()
        return None
    
    # Create DB tables
    with app.app_context():
        migrate_database(app)
        db.create_all()
        # Seed initial data
        from app.seed import seed_data
        seed_data()
        
    return app

def migrate_database(app):
    import sqlite3
    db_uri = app.config.get('SQLALCHEMY_DATABASE_URI', 'sqlite:///interview_coach.db')
    if db_uri.startswith('sqlite:///'):
        db_path = db_uri.replace('sqlite:///', '')
        if not os.path.isabs(db_path):
            db_path = os.path.join(app.root_path, '..', db_path)
        db_path = os.path.abspath(db_path)
        
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
            if cursor.fetchone():
                cursor.execute("PRAGMA table_info(users)")
                columns = [row[1] for row in cursor.fetchall()]
                
                new_columns = {
                    'first_name': 'VARCHAR(120)',
                    'last_name': 'VARCHAR(120)',
                    'country': 'VARCHAR(120)',
                    'state': 'VARCHAR(120)',
                    'city': 'VARCHAR(120)',
                    'address': 'TEXT',
                    'pincode': 'VARCHAR(32)',
                    'about': 'TEXT',
                    'university': 'VARCHAR(256)',
                    'semester': 'VARCHAR(32)',
                    'cgpa': 'VARCHAR(32)',
                    'leetcode': 'VARCHAR(256)',
                    'hackerrank': 'VARCHAR(256)',
                    'codechef': 'VARCHAR(256)',
                    'geeksforgeeks': 'VARCHAR(256)',
                    'twitter': 'VARCHAR(256)',
                    'website': 'VARCHAR(256)',
                    'preferred_role': 'VARCHAR(256)',
                    'preferred_location': 'VARCHAR(256)',
                    'expected_salary': 'VARCHAR(120)',
                    'work_preference': 'VARCHAR(120)',
                    'job_status': 'VARCHAR(120)',
                    'status': "VARCHAR(20) DEFAULT 'Active'",
                    'last_login': 'DATETIME',
                    'email_verified': 'BOOLEAN DEFAULT 0',
                    'email_verified_at': 'DATETIME',
                    'recovery_email': 'VARCHAR(120)',
                    'totp_enabled': 'BOOLEAN DEFAULT 0',
                    'totp_secret_enc': 'VARCHAR(512)',
                    'recovery_codes_json': 'TEXT',
                    'password_changed_at': 'DATETIME'
                }
                
                for col_name, col_type in new_columns.items():
                    if col_name not in columns:
                        cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
                        print(f"Migrated: Added column {col_name} to users table.")
                conn.commit()
            conn.close()
        except Exception as e:
            print(f"Migration error: {e}")

