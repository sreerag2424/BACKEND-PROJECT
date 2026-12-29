from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=True)
    role = db.Column(db.String(20), default='candidate', nullable=False)  # 'candidate' or 'admin'
    google_id = db.Column(db.String(120), unique=True, nullable=True)
    profile_pic = db.Column(db.String(256), nullable=True)
    
    # Extended Profile Management Fields
    phone = db.Column(db.String(32), nullable=True)
    dob = db.Column(db.String(32), nullable=True)
    gender = db.Column(db.String(32), nullable=True)
    location = db.Column(db.String(256), nullable=True)
    bio = db.Column(db.Text, nullable=True)
    college = db.Column(db.String(256), nullable=True)
    degree = db.Column(db.String(100), nullable=True)
    branch = db.Column(db.String(100), nullable=True)
    graduation_year = db.Column(db.Integer, nullable=True)
    experience = db.Column(db.String(256), nullable=True)
    current_role = db.Column(db.String(120), nullable=True)
    company = db.Column(db.String(256), nullable=True)
    languages = db.Column(db.Text, nullable=True)
    linkedin = db.Column(db.String(256), nullable=True)
    github = db.Column(db.String(256), nullable=True)
    portfolio = db.Column(db.String(256), nullable=True)
    resume_url = db.Column(db.String(512), nullable=True)
    resume_filename = db.Column(db.String(256), nullable=True)
    profile_completion = db.Column(db.Integer, default=0)
    is_public = db.Column(db.Boolean, default=False)
    
    # Redesign New Fields
    first_name = db.Column(db.String(120), nullable=True)
    last_name = db.Column(db.String(120), nullable=True)
    country = db.Column(db.String(120), nullable=True)
    state = db.Column(db.String(120), nullable=True)
    city = db.Column(db.String(120), nullable=True)
    address = db.Column(db.Text, nullable=True)
    pincode = db.Column(db.String(32), nullable=True)
    about = db.Column(db.Text, nullable=True)
    university = db.Column(db.String(256), nullable=True)
    semester = db.Column(db.String(32), nullable=True)
    cgpa = db.Column(db.String(32), nullable=True)
    leetcode = db.Column(db.String(256), nullable=True)
    hackerrank = db.Column(db.String(256), nullable=True)
    codechef = db.Column(db.String(256), nullable=True)
    geeksforgeeks = db.Column(db.String(256), nullable=True)
    twitter = db.Column(db.String(256), nullable=True)
    website = db.Column(db.String(256), nullable=True)
    preferred_role = db.Column(db.String(256), nullable=True)
    preferred_location = db.Column(db.String(256), nullable=True)
    expected_salary = db.Column(db.String(120), nullable=True)
    work_preference = db.Column(db.String(120), nullable=True)
    job_status = db.Column(db.String(120), nullable=True)
    
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='Active', nullable=False)  # 'Active', 'Pending', 'Suspended'
    last_login = db.Column(db.DateTime, nullable=True)

    # Security & Verification Fields
    email_verified = db.Column(db.Boolean, default=False, nullable=False)
    email_verified_at = db.Column(db.DateTime, nullable=True)
    recovery_email = db.Column(db.String(120), nullable=True)
    totp_enabled = db.Column(db.Boolean, default=False, nullable=False)
    totp_secret_enc = db.Column(db.String(512), nullable=True)
    recovery_codes_json = db.Column(db.Text, nullable=True)
    password_changed_at = db.Column(db.DateTime, nullable=True)
    
    # Relationships
    resumes = db.relationship('Resume', backref='user', lazy=True, cascade="all, delete-orphan")
    skills = db.relationship('UserSkill', backref='user', lazy=True, cascade="all, delete-orphan")
    interview_sessions = db.relationship('InterviewSession', backref='user', lazy=True, cascade="all, delete-orphan")
    admin_logs = db.relationship('AdminLog', backref='admin', lazy=True, foreign_keys='AdminLog.admin_id')
    settings = db.relationship('UserSettings', backref='user', uselist=False, cascade="all, delete-orphan")
    active_sessions = db.relationship('UserSession', backref='user', lazy=True, cascade="all, delete-orphan")
    security_logs = db.relationship('SecurityAuditLog', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        if not self.password_hash or not password:
            return False
        return check_password_hash(self.password_hash, password)

class Resume(db.Model):
    __tablename__ = 'resumes'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    filename = db.Column(db.String(256), nullable=False)
    file_path = db.Column(db.String(512), nullable=False)
    parsed_text = db.Column(db.Text, nullable=True)
    
    # Degree Configuration Fields
    degree = db.Column(db.String(100), nullable=True)
    specialization = db.Column(db.String(100), nullable=True)
    projects = db.Column(db.Text, nullable=True)
    certifications = db.Column(db.Text, nullable=True)
    experience_years = db.Column(db.Float, default=0.0)
    predicted_job_role = db.Column(db.String(120), nullable=True)
    resume_score = db.Column(db.Integer, default=0)
    missing_skills = db.Column(db.Text, nullable=True)
    course_recommendations = db.Column(db.Text, nullable=True)
    
    # Added for complete AI Resume Analyzer Specification
    label = db.Column(db.String(120), default='Primary Resume')
    analysis_json = db.Column(db.Text, nullable=True)
    target_jd = db.Column(db.Text, nullable=True)
    jd_match_json = db.Column(db.Text, nullable=True)
    
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)


class Skill(db.Model):
    __tablename__ = 'skills'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False, index=True)
    category = db.Column(db.String(64), nullable=False)  # 'Language', 'Framework', 'Database', 'Soft Skill', etc.

class UserSkill(db.Model):
    __tablename__ = 'user_skills'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey('skills.id', ondelete='CASCADE'), nullable=False)
    proficiency = db.Column(db.String(32), default='Intermediate')  # 'Beginner', 'Intermediate', 'Expert'
    source = db.Column(db.String(32), default='parsed')  # 'parsed' or 'manual'
    
    # Relationship to Skill model to easily load skill name/category
    skill = db.relationship('Skill', backref=db.backref('user_links', cascade="all, delete-orphan"))

class InterviewQuestion(db.Model):
    __tablename__ = 'interview_questions'
    
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(64), nullable=False, index=True)  # 'Python', 'Web Dev', 'Behavioral', etc.
    difficulty = db.Column(db.String(20), default='Medium', nullable=False)  # 'Easy', 'Medium', 'Hard'
    model_answer = db.Column(db.Text, nullable=False)
    keywords = db.Column(db.String(256), nullable=True)  # Comma-separated key terms to look for
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class InterviewSession(db.Model):
    __tablename__ = 'interview_sessions'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    title = db.Column(db.String(128), nullable=False)  # e.g., "Python Developer Mock Interview"
    category = db.Column(db.String(64), nullable=False)
    difficulty = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), default='ongoing')  # 'ongoing' or 'completed'
    score = db.Column(db.Float, nullable=True)  # Average score (0-100)
    feedback = db.Column(db.Text, nullable=True)  # General session feedback
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    answers = db.relationship('InterviewAnswer', backref='session', lazy=True, cascade="all, delete-orphan")

class InterviewAnswer(db.Model):
    __tablename__ = 'interview_answers'
    
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('interview_sessions.id', ondelete='CASCADE'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('interview_questions.id', ondelete='CASCADE'), nullable=False)
    candidate_answer = db.Column(db.Text, nullable=False)
    similarity_score = db.Column(db.Float, nullable=False)  # Score (0-100)
    feedback = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    question = db.relationship('InterviewQuestion')

class AdminLog(db.Model):
    __tablename__ = 'admin_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action = db.Column(db.String(256), nullable=False)  # e.g. "Added Question #12", "Deleted User #2"
    target_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationship to target user
    target_user = db.relationship('User', foreign_keys=[target_user_id])


class UserSettings(db.Model):
    __tablename__ = 'user_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)

    # General preferences
    theme = db.Column(db.String(20), default='dark', nullable=False)  # 'light', 'dark', 'system'
    language = db.Column(db.String(20), default='en', nullable=False)
    auto_save_drafts = db.Column(db.Boolean, default=True, nullable=False)
    compact_layout = db.Column(db.Boolean, default=False, nullable=False)

    # Security preferences
    auto_logout_minutes = db.Column(db.Integer, default=30, nullable=False)  # 15, 30, or 60
    login_alerts = db.Column(db.Boolean, default=True, nullable=False)

    # Notification preferences
    notify_email = db.Column(db.Boolean, default=True, nullable=False)
    notify_interview_reminders = db.Column(db.Boolean, default=True, nullable=False)
    notify_career_recs = db.Column(db.Boolean, default=True, nullable=False)
    notify_resume_tips = db.Column(db.Boolean, default=True, nullable=False)
    notify_security_alerts = db.Column(db.Boolean, default=True, nullable=False)
    notify_in_app = db.Column(db.Boolean, default=True, nullable=False)

    # Privacy & Data preferences
    resume_privacy = db.Column(db.String(20), default='private', nullable=False)  # 'private', 'recruiters', 'public'
    allow_ai_processing = db.Column(db.Boolean, default=True, nullable=False)
    allow_resume_analytics = db.Column(db.Boolean, default=True, nullable=False)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class UserSession(db.Model):
    __tablename__ = 'user_sessions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    session_token = db.Column(db.String(128), unique=True, nullable=False, index=True)
    device_name = db.Column(db.String(120), default='Unknown Device', nullable=False)
    browser_name = db.Column(db.String(120), default='Unknown Browser', nullable=False)
    ip_address = db.Column(db.String(64), default='Unknown', nullable=False)
    location_hint = db.Column(db.String(120), default='Unavailable', nullable=False)
    user_agent = db.Column(db.String(512), nullable=True)
    is_revoked = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_active_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


class SecurityAuditLog(db.Model):
    __tablename__ = 'security_audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    event_type = db.Column(db.String(64), nullable=False, index=True)
    description = db.Column(db.String(256), nullable=False)
    ip_address = db.Column(db.String(64), default='Unknown', nullable=False)
    device_name = db.Column(db.String(120), default='Unknown Device', nullable=False)
    browser_name = db.Column(db.String(120), default='Unknown Browser', nullable=False)
    location_hint = db.Column(db.String(120), default='Unavailable', nullable=False)
    is_suspicious = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
