from datetime import datetime, timedelta

from flask_jwt_extended import decode_token

from app import db
from app.models import AccountRestriction, Admin, CustomerSession, User


ACTIVE_SESSION_WINDOW = timedelta(minutes=15)
SESSION_TOUCH_INTERVAL = timedelta(minutes=1)


def register_customer_session(access_token, user_id):
    claims = decode_token(access_token)
    now = datetime.utcnow()
    db.session.add(CustomerSession(
        token_jti=claims['jti'],
        user_id=user_id,
        created_at=now,
        last_seen_at=now,
        expires_at=datetime.utcfromtimestamp(claims['exp']),
    ))


def revoke_customer_session(token_jti):
    session = CustomerSession.query.filter_by(token_jti=token_jti).first()
    if session and session.revoked_at is None:
        session.revoked_at = datetime.utcnow()
        db.session.commit()


def revoke_customer_sessions(user_id):
    now = datetime.utcnow()
    CustomerSession.query.filter_by(user_id=user_id, revoked_at=None).update(
        {'revoked_at': now},
        synchronize_session=False,
    )


def active_customer_user_ids(now=None):
    now = now or datetime.utcnow()
    cutoff = now - ACTIVE_SESSION_WINDOW
    rows = db.session.query(CustomerSession.user_id).filter(
        CustomerSession.revoked_at.is_(None),
        CustomerSession.expires_at > now,
        CustomerSession.last_seen_at >= cutoff,
    ).distinct().all()
    return {row[0] for row in rows}


def token_is_revoked(payload):
    identity = payload.get('sub')
    if payload.get('role') == 'admin' or payload.get('is_admin'):
        try:
            admin = Admin.query.get(int(identity))
        except (TypeError, ValueError):
            return True
        return admin is None or not admin.is_active

    try:
        user_id = int(identity)
    except (TypeError, ValueError):
        return True

    user = User.query.get(user_id)
    if user is None or not user.is_active:
        return True

    token_jti = payload.get('jti')
    if not token_jti:
        return True

    now = datetime.utcnow()
    session = CustomerSession.query.filter_by(token_jti=token_jti).first()
    restriction = AccountRestriction.query.filter_by(user_id=user.id).first()
    if restriction and restriction.updated_at:
        issued_at = (
            session.created_at if session
            else datetime.utcfromtimestamp(payload.get('iat', 0))
        )
        if issued_at <= restriction.updated_at:
            return True

    if session:
        if session.user_id != user.id or session.revoked_at is not None:
            return True
        if session.expires_at <= now:
            return True
        if now - session.last_seen_at >= SESSION_TOUCH_INTERVAL:
            session.last_seen_at = now
            db.session.commit()
        return False

    expires_at = payload.get('exp')
    if expires_at is None:
        return True

    db.session.add(CustomerSession(
        token_jti=token_jti,
        user_id=user.id,
        created_at=datetime.utcfromtimestamp(payload.get('iat', expires_at)),
        last_seen_at=now,
        expires_at=datetime.utcfromtimestamp(expires_at),
    ))
    db.session.commit()
    return False
