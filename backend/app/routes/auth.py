from flask import Blueprint, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import create_access_token, jwt_required, get_jwt, get_jwt_identity
from app import db
from app.models import User
from app.services.customer_sessions import register_customer_session, revoke_customer_session
import re

bp = Blueprint('auth', __name__, url_prefix='/api/auth')


def validate_email(email):
    """Validate email format"""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None


def validate_password(password):
    """Validate password strength"""
    if len(password) < 6:
        return False, "Password must be at least 6 characters long"
    if not re.search(r'[A-Z]', password):
        return False, "Password must contain at least one uppercase letter"
    if not re.search(r'[a-z]', password):
        return False, "Password must contain at least one lowercase letter"
    if not re.search(r'[0-9]', password):
        return False, "Password must contain at least one number"
    return True, "Password is valid"


from datetime import datetime

@bp.route('/register', methods=['POST'])
def register():
    """User registration with validation"""
    data = request.get_json(silent=True)

    # Validate input
    if not isinstance(data, dict) or not data.get('email') or not data.get('password') or not data.get('name'):
        return jsonify({'error': 'Missing required fields'}), 400

    name = str(data['name']).strip()
    email = str(data['email']).strip().lower()
    password = str(data['password'])

    if not name:
        return jsonify({'error': 'Name cannot be empty'}), 400

    # Validate email format
    if not validate_email(email):
        return jsonify({'error': 'Invalid email format'}), 400

    # Validate password strength
    is_valid, message = validate_password(password)
    if not is_valid:
        return jsonify({'error': message}), 400

    # Check if user exists (case-insensitive)
    if User.query.filter(db.func.lower(User.email) == email).first():
        return jsonify({'error': 'Email already registered'}), 400

    try:
        # Create new user
        user = User(
            name=name,
            email=email,
            password_hash=generate_password_hash(password),
            last_login=datetime.utcnow()
        )

        db.session.add(user)
        db.session.flush()

        # Generate token
        access_token = create_access_token(identity=user.id)
        register_customer_session(access_token, user.id)
        db.session.commit()

        return jsonify({
            'message': 'User registered successfully',
            'user': user.to_dict(),
            'access_token': access_token
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/login', methods=['POST'])
def login():
    """User login"""
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data.get('email') or not data.get('password'):
        return jsonify({'error': 'Missing email or password'}), 400

    email = str(data['email']).strip().lower()
    user = User.query.filter(db.func.lower(User.email) == email).first()

    if not user or not check_password_hash(user.password_hash, str(data['password'])):
        return jsonify({'error': 'Invalid credentials'}), 401

    if not user.is_active:
        return jsonify({'error': 'Account is inactive'}), 403

    try:
        user.last_login = datetime.utcnow()
        access_token = create_access_token(identity=user.id)
        register_customer_session(access_token, user.id)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

    return jsonify({
        'message': 'Login successful',
        'user': user.to_dict(),
        'access_token': access_token
    }), 200


@bp.route('/admin/login', methods=['POST'])
def admin_login():
    """Admin login"""
    from app.models import Admin

    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data.get('email') or not data.get('password'):
        return jsonify({'error': 'Missing email or password'}), 400

    email = str(data['email']).strip().lower()
    admin = Admin.query.filter(db.func.lower(Admin.email) == email).first()

    if not admin or not check_password_hash(admin.password_hash, str(data['password'])):
        return jsonify({'error': 'Invalid admin credentials'}), 401

    if not admin.is_active:
        return jsonify({'error': 'Admin account is inactive'}), 403

    access_token = create_access_token(identity=admin.id, additional_claims={"role": "admin", "is_admin": True})

    return jsonify({
        'message': 'Admin login successful',
        'admin': admin.to_dict(),
        'access_token': access_token
    }), 200


@bp.route('/profile', methods=['GET'])
@jwt_required()
def get_profile():
    """Get user profile"""
    user_id = get_jwt_identity()
    claims = get_jwt()
    if claims.get('role') == 'admin' or claims.get('is_admin'):
        from app.models import Admin
        user = Admin.query.get(user_id)
        if not user or not user.is_active:
            return jsonify({'error': 'Admin not found or inactive'}), 404
    else:
        user = User.query.get(user_id)
        if not user or not user.is_active:
            return jsonify({'error': 'User not found or inactive'}), 404

    return jsonify({'user': user.to_dict()}), 200


@bp.route('/profile', methods=['PUT'])
@jwt_required()
def update_profile():
    """Update authenticated user profile (role-isolated)."""
    user_id = get_jwt_identity()
    claims = get_jwt()
    is_admin = bool(claims.get('role') == 'admin' or claims.get('is_admin'))
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({'error': 'Request body must be a non-empty JSON object'}), 400

    if is_admin:
        from app.models import Admin
        account = Admin.query.get(user_id)
    else:
        account = User.query.get(user_id)

    if not account or not account.is_active:
        return jsonify({'error': 'Account not found or inactive'}), 404

    try:
        if 'name' in data:
            name = str(data['name']).strip()
            if not name:
                return jsonify({'error': 'Name cannot be empty'}), 400
            account.name = name
        if 'email' in data:
            email = str(data['email']).strip().lower()
            if not validate_email(email):
                return jsonify({'error': 'Invalid email format'}), 400
            model_cls = type(account)
            existing = model_cls.query.filter(db.func.lower(model_cls.email) == email).first()
            if existing and existing.id != account.id:
                return jsonify({'error': 'Email already in use'}), 400
            account.email = email

        db.session.commit()

        return jsonify({
            'message': 'Profile updated successfully',
            'user': account.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/change-password', methods=['POST'])
@jwt_required()
def change_password():
    """Change authenticated customer or admin password (role-isolated)."""
    user_id = get_jwt_identity()
    claims = get_jwt()
    is_admin = bool(claims.get('role') == 'admin' or claims.get('is_admin'))
    if is_admin:
        from app.models import Admin
        account = Admin.query.get(user_id)
    else:
        account = User.query.get(user_id)

    if not account or not account.is_active:
        return jsonify({'error': 'Account not found or inactive'}), 404

    data = request.get_json(silent=True) or {}

    if not data.get('current_password') or not data.get('new_password'):
        return jsonify({'error': 'Missing required fields'}), 400

    if not check_password_hash(account.password_hash, str(data['current_password'])):
        return jsonify({'error': 'Current password is incorrect'}), 401

    is_valid, message = validate_password(str(data['new_password']))
    if not is_valid:
        return jsonify({'error': message}), 400

    try:
        account.password_hash = generate_password_hash(str(data['new_password']))
        db.session.commit()

        return jsonify({'message': 'Password changed successfully'}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/logout', methods=['POST'])
@jwt_required()
def logout():
    """Revoke the current customer access-token session."""
    claims = get_jwt()
    if not claims.get('is_admin') and claims.get('role') != 'admin':
        revoke_customer_session(claims.get('jti'))
    return jsonify({'message': 'Logout successful'}), 200

