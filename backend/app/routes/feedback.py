"""
Feedback system endpoints for collecting and managing user feedback.
"""
from flask import Blueprint, request, jsonify
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from sqlalchemy import func

from app import db
from app.models import ChatSession, Feedback
from app.routes.admin_routes import admin_required

bp = Blueprint('feedback', __name__, url_prefix='/api/feedback')

ALLOWED_FEEDBACK_TYPES = {
    'general', 'wrong_navigation', 'missing_store', 'incorrect_response',
    'bug', 'suggestion', 'chat_session', 'offer_issue', 'other',
}


def _optional_customer_id():
    verify_jwt_in_request(optional=True)
    claims = get_jwt()
    if claims and not claims.get('is_admin') and claims.get('role') != 'admin':
        try:
            return int(get_jwt_identity())
        except (TypeError, ValueError):
            return None
    return None


@bp.route('/', methods=['POST'])
def submit_feedback():
    """Submit user feedback aligned with the Feedback model schema."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data:
        return jsonify({'error': 'No data provided'}), 400

    feedback_type = str(data.get('type') or data.get('feedback_type') or 'general').strip().lower()
    if feedback_type not in ALLOWED_FEEDBACK_TYPES:
        feedback_type = 'other'

    raw_message = data.get('message') if data.get('message') is not None else data.get('comment')
    message = str(raw_message).strip() if raw_message is not None else ''
    rating = data.get('rating')
    if rating is not None and not message:
        message = f'Rating: {rating}/5'
    elif rating is not None and message:
        message = f'[Rating: {rating}/5] {message}'

    if not message or len(message) < 3 or len(message) > 2000:
        return jsonify({'error': 'Feedback message must be between 3 and 2000 characters'}), 400

    session_id = data.get('session_id')
    if session_id is not None:
        session_id = str(session_id).strip()[:100] or None

    try:
        feedback = Feedback(
            user_id=_optional_customer_id(),
            session_id=session_id,
            type=feedback_type,
            message=message,
            status='open',
        )

        db.session.add(feedback)
        db.session.commit()

        return jsonify({
            'message': 'Feedback submitted successfully',
            'feedback_id': feedback.id,
            'feedback': feedback.to_dict(),
        }), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/session/<session_ref>', methods=['POST'])
def submit_session_feedback(session_ref):
    """Submit feedback for a specific chat session (by numeric ID or session_id token)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    session = None
    if str(session_ref).isdigit():
        session = ChatSession.query.get(int(session_ref))
    if session is None:
        session = ChatSession.query.filter_by(session_id=str(session_ref)).first()
    if not session:
        return jsonify({'error': 'Session not found'}), 404

    raw_message = data.get('message') if data.get('message') is not None else data.get('comment')
    message = str(raw_message).strip() if raw_message is not None else ''
    rating = data.get('rating')
    if rating is not None:
        message = f'[Rating: {rating}/5] {message}'.strip()

    if not message or len(message) < 3 or len(message) > 2000:
        return jsonify({'error': 'Feedback message or rating is required'}), 400

    try:
        feedback = Feedback(
            user_id=_optional_customer_id(),
            session_id=session.session_id,
            type='chat_session',
            message=message,
            status='open',
        )

        db.session.add(feedback)
        db.session.commit()

        return jsonify({
            'message': 'Session feedback submitted successfully',
            'feedback_id': feedback.id,
            'feedback': feedback.to_dict(),
        }), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/stats', methods=['GET'])
@admin_required
def get_feedback_stats():
    """Get feedback statistics (admin only)."""
    try:
        total_feedback = Feedback.query.count()
        open_feedback = Feedback.query.filter_by(status='open').count()
        resolved_feedback = Feedback.query.filter_by(status='resolved').count()

        type_dist = db.session.query(
            Feedback.type,
            func.count(Feedback.id).label('count'),
        ).group_by(Feedback.type).all()

        recent = Feedback.query.order_by(
            Feedback.created_at.desc()
        ).limit(10).all()

        return jsonify({
            'total_feedback': total_feedback,
            'open_feedback': open_feedback,
            'resolved_feedback': resolved_feedback,
            'type_distribution': {t: c for t, c in type_dist},
            'recent_feedback': [f.to_dict() for f in recent],
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/<int:feedback_id>', methods=['GET'])
@admin_required
def get_feedback(feedback_id):
    """Get specific feedback (admin only)."""
    try:
        feedback = Feedback.query.get(feedback_id)

        if not feedback:
            return jsonify({'error': 'Feedback not found'}), 404

        return jsonify({'feedback': feedback.to_dict()}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/all', methods=['GET'])
@admin_required
def get_all_feedback():
    """Get all feedback with pagination (admin only)."""
    try:
        page = max(1, request.args.get('page', 1, type=int))
        per_page = min(100, max(1, request.args.get('per_page', 20, type=int)))
        feedback_type = request.args.get('type')
        status = request.args.get('status')

        query = Feedback.query

        if feedback_type:
            query = query.filter_by(type=feedback_type)
        if status:
            query = query.filter_by(status=status)

        pagination = query.order_by(
            Feedback.created_at.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)

        return jsonify({
            'feedback': [f.to_dict() for f in pagination.items],
            'total': pagination.total,
            'page': page,
            'pages': pagination.pages,
            'has_next': pagination.has_next,
            'has_prev': pagination.has_prev,
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500
