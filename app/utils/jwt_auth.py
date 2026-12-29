from functools import wraps
from flask import request, jsonify, g, current_app
from app.models import db, User
import jwt
from datetime import datetime, timedelta

def generate_token(user_id, expires_in=3600):
    """
    Generate a JWT token for a given user ID with an expiration time.
    """
    payload = {
        'exp': datetime.utcnow() + timedelta(seconds=expires_in),
        'iat': datetime.utcnow(),
        'sub': str(user_id)  # standard 'sub' claim for user ID
    }
    return jwt.encode(payload, current_app.config['JWT_SECRET_KEY'], algorithm='HS256')

def decode_token(token):
    """
    Decode and validate a JWT token. Returns the payload dict if valid, or None.
    """
    try:
        payload = jwt.decode(token, current_app.config['JWT_SECRET_KEY'], algorithms=['HS256'])
        return payload
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None

def jwt_required(f):
    """
    Decorator to protect API routes with JWT authentication.
    Checks Authorization header (Bearer <token>) and jwt_token cookie.
    Sets g.current_user to the authenticated user.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        
        # Check Authorization header
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header.split(' ')[1]
            
        # Check cookie as a fallback
        if not token:
            token = request.cookies.get('jwt_token')
            
        if not token:
            return jsonify({'message': 'Authorization token is missing!'}), 401
            
        payload = decode_token(token)
        if not payload or 'sub' not in payload:
            return jsonify({'message': 'Token is invalid or has expired!'}), 401
            
        try:
            user_id = int(payload['sub'])
        except (TypeError, ValueError):
            return jsonify({'message': 'Token is invalid!'}), 401
        user = db.session.get(User, user_id)
        if not user:
            return jsonify({'message': 'User not found!'}), 401
            
        g.current_user = user
        return f(*args, **kwargs)
    return decorated
