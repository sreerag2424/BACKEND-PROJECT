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
                    os.environ[k.strip()] = v.strip().strip("'").strip('"')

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
        return User.query.get(int(user_id))
        
    # Register Blueprints
    from app.views.auth import auth_bp
    from app.views.candidate import candidate_bp
    from app.views.admin import admin_bp
    
    app.register_blueprint(auth_bp)
    app.register_blueprint(candidate_bp)
    app.register_blueprint(admin_bp)
    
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
                    'last_login': 'DATETIME'
                }
                
                for col_name, col_type in new_columns.items():
                    if col_name not in columns:
                        cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
                        print(f"Migrated: Added column {col_name} to users table.")
                conn.commit()
            conn.close()
        except Exception as e:
            print(f"Migration error: {e}")

