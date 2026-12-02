"""
Admin Dashboard API Routes
Comprehensive endpoints for admin dashboard functionality
"""
from flask import Blueprint, request, jsonify
from datetime import datetime, timedelta, date
from sqlalchemy import func, desc, or_
from app import db
from app.models import (
    User, Admin, Mall, Store, Offer, Event, Facility, 
    ChatSession, ChatMessage, Feedback, 
    KnowledgeDoc, AuditLog, Category,
    AccountRestriction
)
from app.services.customer_sessions import active_customer_user_ids, revoke_customer_sessions

bp = Blueprint('admin', __name__, url_prefix='/api/admin')


from functools import wraps
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
import app.services.analytics_service as service
import app.services.chat_analytics_service as chat_analytics_service

def admin_required(fn):
    """Decorator to require admin role or claim."""
    @wraps(fn)
    @jwt_required()
    def decorator(*args, **kwargs):
        claims = get_jwt()
        if not claims.get('is_admin') and claims.get('role') != 'admin':
            return jsonify({'error': 'Admin authorization required'}), 403
        admin_id = get_jwt_identity()
        admin = Admin.query.get(admin_id)
        if not admin or not admin.is_active:
            return jsonify({'error': 'Admin account is inactive or not found'}), 403
        return fn(*args, **kwargs)
    return decorator


def parse_period_args():
    """Parse start_date, end_date, or period from request query params."""
    period = request.args.get('period', '30d')
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')

    end_date = datetime.now()
    start_date = end_date - timedelta(days=30)

    if start_date_str and end_date_str:
        try:
            start_date = datetime.fromisoformat(start_date_str)
            end_date = datetime.fromisoformat(end_date_str)
        except ValueError:
            raise ValueError('Invalid date format. Use ISO format (YYYY-MM-DD)')
    elif period == 'today':
        start_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end_date = datetime.now()
    elif period == '7d':
        start_date = end_date - timedelta(days=7)
    elif period == '30d':
        start_date = end_date - timedelta(days=30)

    if start_date > end_date:
        raise ValueError('start_date must be before end_date')
    if (end_date - start_date).days > 366:
        raise ValueError('Date range cannot exceed 1 year')

    return start_date, end_date


@bp.route('/analytics', methods=['GET'])
@admin_required
def get_analytics():
    """Get comprehensive dashboard analytics"""
    try:
        # Basic counts
        total_stores = Store.query.count()
        active_offers = Offer.query.filter_by(is_active=True).count()
        total_events = Event.query.count()
        total_users = User.query.count()
        total_sessions = ChatSession.query.count()
        total_messages = ChatMessage.query.count()
        total_feedback = Feedback.query.count()
        
        # Chat sessions by day (last 7 days)
        seven_days_ago = datetime.utcnow() - timedelta(days=7)
        daily_sessions = db.session.query(
            func.date(ChatSession.created_at).label('date'),
            func.count(ChatSession.id).label('count')
        ).filter(
            ChatSession.created_at >= seven_days_ago
        ).group_by(func.date(ChatSession.created_at)).all()
        
        # Top stores by category
        stores_by_category = db.session.query(
            Category.name,
            func.count(Store.id).label('count')
        ).join(Store).group_by(Category.name).all()
        
        # Recent activity
        recent_sessions = ChatSession.query.order_by(
            desc(ChatSession.created_at)
        ).limit(5).all()
        
        return jsonify({
            'stats': {
                'total_stores': total_stores,
                'active_offers': active_offers,
                'total_events': total_events,
                'total_users': total_users,
                'total_sessions': total_sessions,
                'total_messages': total_messages,
                'total_feedback': total_feedback
            },
            'daily_sessions': [
                {'date': str(d.date), 'count': d.count} 
                for d in daily_sessions
            ],
            'stores_by_category': [
                {'category': s[0], 'count': s[1]} 
                for s in stores_by_category
            ],
            'recent_sessions': [s.to_dict() for s in recent_sessions]
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/stats/live', methods=['GET'])
@admin_required
def get_live_stats():
    """Get real-time visitor statistics"""
    try:
        # Active sessions in the last 30 minutes
        thirty_min_ago = datetime.utcnow() - timedelta(minutes=30)
        active_sessions = ChatSession.query.filter(
            ChatSession.updated_at >= thirty_min_ago
        ).count()
        
        # Messages in the last hour
        one_hour_ago = datetime.utcnow() - timedelta(hours=1)
        recent_messages = ChatMessage.query.filter(
            ChatMessage.timestamp >= one_hour_ago
        ).count()
        
        # Today's stats
        today = datetime.utcnow().date()
        today_sessions = ChatSession.query.filter(
            func.date(ChatSession.created_at) == today
        ).count()
        
        today_messages = ChatMessage.query.filter(
            func.date(ChatMessage.timestamp) == today
        ).count()
        
        return jsonify({
            'active_sessions': active_sessions,
            'recent_messages': recent_messages,
            'today_sessions': today_sessions,
            'today_messages': today_messages,
            'timestamp': datetime.utcnow().isoformat()
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/analytics/overview', methods=['GET'])
@admin_required
def get_overview_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_overview(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/visitors', methods=['GET'])
@admin_required
def get_visitors_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_visitors(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/categories', methods=['GET'])
@admin_required
def get_categories_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_categories(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/stores', methods=['GET'])
@admin_required
def get_stores_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_stores(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/offers', methods=['GET'])
@admin_required
def get_offers_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_offers(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/navigation', methods=['GET'])
@admin_required
def get_navigation_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_navigation(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/ai-queries', methods=['GET'])
@admin_required
def get_ai_queries_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_ai_queries(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/conversations', methods=['GET'])
@admin_required
def get_conversation_analytics():
    try:
        start_date, end_date = parse_period_args()
        mall_id = request.args.get('mall_id', default=1, type=int)
        if mall_id < 1 or not db.session.get(Mall, mall_id):
            return jsonify({'error': 'Invalid mall_id'}), 400
        data = chat_analytics_service.get_conversation_analytics(start_date, end_date, mall_id=mall_id)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/recommendations', methods=['GET'])
@admin_required
def get_recommendations_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_recommendations(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@bp.route('/analytics/demand', methods=['GET'])
@admin_required
def get_demand_analytics():
    try:
        start_date, end_date = parse_period_args()
        data = service.get_demand_signals(start_date, end_date)
        return jsonify(data), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


# =============================================
# USERS MANAGEMENT
# =============================================

@bp.route('/users', methods=['GET'])
@admin_required
def get_users():
    """Return a paginated, password-free customer account list and live counts."""
    try:
        page = max(1, request.args.get('page', 1, type=int))
        per_page = min(100, max(1, request.args.get('per_page', 20, type=int)))
        search = request.args.get('search', '').strip()
        status_filter = request.args.get('status', 'all').strip().lower()

        query = db.session.query(User, AccountRestriction).outerjoin(
            AccountRestriction,
            AccountRestriction.user_id == User.id,
        )
        if search:
            query = query.filter(
                (User.name.ilike(f'%{search}%')) | 
                (User.email.ilike(f'%{search}%'))
            )

        if status_filter == 'active':
            query = query.filter(User.is_active.is_(True))
        elif status_filter == 'blocked':
            query = query.filter(
                User.is_active.is_(False),
                or_(AccountRestriction.id.is_(None), AccountRestriction.status != 'suspended'),
            )
        elif status_filter == 'suspended':
            query = query.filter(
                User.is_active.is_(False),
                AccountRestriction.status == 'suspended',
            )
        elif status_filter != 'all':
            return jsonify({'error': 'status must be all, active, blocked, or suspended'}), 400

        users = query.order_by(desc(User.created_at)).paginate(
            page=page, per_page=per_page, error_out=False
        )
        logged_in_user_ids = active_customer_user_ids()
        return jsonify({
            'users': [
                {
                    'id': user.id,
                    'name': user.name,
                    'email': user.email,
                    'created_at': user.created_at.isoformat() if user.created_at else None,
                    'last_login': user.last_login.isoformat() if user.last_login else None,
                    'is_active': bool(user.is_active),
                    'account_status': (
                        'active' if user.is_active
                        else restriction.status if restriction else 'blocked'
                    ),
                    'is_logged_in': user.id in logged_in_user_ids,
                }
                for user, restriction in users.items
            ],
            'total': users.total,
            'pages': users.pages,
            'current_page': page,
            'stats': {
                'total_users': User.query.count(),
                'currently_logged_in': len(logged_in_user_ids),
                'active_accounts': User.query.filter(User.is_active.is_(True)).count(),
                'blocked_accounts': User.query.filter(User.is_active.is_(False)).count(),
            },
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/users/<int:user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    """Block, suspend, or unblock a customer account with an audited reason."""
    data = request.get_json(silent=True) or {}
    action = data.get('action')
    reason = data.get('reason')
    if action not in ('block', 'suspend', 'unblock'):
        return jsonify({'error': 'action must be block, suspend, or unblock'}), 400
    if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
        return jsonify({'error': 'A reason between 5 and 500 characters is required'}), 400

    try:
        user = User.query.get_or_404(user_id)
        target_status = {
            'block': 'blocked',
            'suspend': 'suspended',
            'unblock': 'active',
        }[action]
        restriction = AccountRestriction.query.filter_by(user_id=user.id).first()
        previous_status = (
            'active' if user.is_active
            else restriction.status if restriction else 'blocked'
        )
        now = datetime.utcnow()

        if action == 'unblock':
            if user.is_active:
                return jsonify({'error': 'This account is already active'}), 409
            user.is_active = True
            if restriction:
                restriction.status = 'active'
                restriction.reason = reason.strip()
                restriction.admin_id = int(get_jwt_identity())
                restriction.updated_at = now
        else:
            if previous_status == target_status:
                return jsonify({'error': f'This account is already {target_status}'}), 409
            user.is_active = False
            if restriction is None:
                restriction = AccountRestriction(
                    user_id=user.id,
                    status=target_status,
                    reason=reason.strip(),
                    admin_id=int(get_jwt_identity()),
                    created_at=now,
                    updated_at=now,
                )
                db.session.add(restriction)
            else:
                restriction.status = target_status
                restriction.reason = reason.strip()
                restriction.admin_id = int(get_jwt_identity())
                restriction.updated_at = now

            revoke_customer_sessions(user.id)

        db.session.add(AuditLog(
            admin_id=int(get_jwt_identity()),
            action=action,
            entity_type='customer_account',
            entity_id=user.id,
            details={
                'email': user.email,
                'previous_status': previous_status,
                'new_status': 'active' if action == 'unblock' else target_status,
                'reason': reason.strip(),
            },
        ))
        db.session.commit()

        current_status = 'active' if action == 'unblock' else target_status
        return jsonify({
            'message': f'Customer account {action} successful',
            'user': {
                'id': user.id,
                'name': user.name,
                'email': user.email,
                'is_active': bool(user.is_active),
                'account_status': current_status,
            },
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# =============================================
# CHAT HISTORY & ANALYTICS
# =============================================

@bp.route('/chats', methods=['GET'])
@admin_required
def get_chat_sessions():
    """Get all chat sessions with messages"""
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        sessions = ChatSession.query.order_by(
            desc(ChatSession.updated_at)
        ).paginate(page=page, per_page=per_page, error_out=False)
        
        result = []
        for session in sessions.items:
            session_data = session.to_dict()
            session_data['message_count'] = session.messages.count()
            session_data['last_message'] = None
            
            last_msg = session.messages.order_by(
                desc(ChatMessage.timestamp)
            ).first()
            if last_msg:
                session_data['last_message'] = last_msg.message[:100]
            
            result.append(session_data)
        
        return jsonify({
            'sessions': result,
            'total': sessions.total,
            'pages': sessions.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/chats/<int:session_id>', methods=['GET'])
@admin_required
def get_chat_detail(session_id):
    """Get detailed chat session with all messages"""
    try:
        session = ChatSession.query.get_or_404(session_id)
        messages = session.messages.order_by(ChatMessage.timestamp).all()
        
        return jsonify({
            'session': session.to_dict(),
            'messages': [m.to_dict() for m in messages]
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/chats/popular-questions', methods=['GET'])
@admin_required
def get_popular_questions():
    """Get most frequently asked questions"""
    try:
        start_date, end_date = parse_period_args()
        analytics = chat_analytics_service.get_conversation_analytics(start_date, end_date)
        
        return jsonify({
            'popular_keywords': [
                {'word': entry['term'], 'count': entry['count']}
                for entry in analytics['top_terms']
            ],
            'total_questions': analytics['summary']['user_queries']
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# =============================================
# FEEDBACK MANAGEMENT
# =============================================

@bp.route('/feedback', methods=['GET'])
@admin_required
def get_feedback():
    """Get all user feedback"""
    try:
        status = request.args.get('status', '')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        query = Feedback.query
        
        if status:
            query = query.filter_by(status=status)
        
        feedback_list = query.order_by(
            desc(Feedback.created_at)
        ).paginate(page=page, per_page=per_page, error_out=False)
        
        return jsonify({
            'feedback': [f.to_dict() for f in feedback_list.items],
            'total': feedback_list.total,
            'pages': feedback_list.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/feedback/<int:feedback_id>', methods=['PUT'])
@admin_required
def update_feedback(feedback_id):
    """Update feedback status"""
    try:
        feedback = Feedback.query.get_or_404(feedback_id)
        data = request.get_json(silent=True) or {}

        if 'status' not in data or data['status'] not in ('open', 'resolved'):
            return jsonify({'error': "status must be 'open' or 'resolved'"}), 400

        feedback.status = data['status']
        if data['status'] == 'resolved':
            feedback.resolved_at = datetime.utcnow()
        else:
            feedback.resolved_at = None

        db.session.commit()
        log_admin_action(int(get_jwt_identity()), 'update', 'feedback', feedback.id, {'status': feedback.status})

        return jsonify({
            'message': 'Feedback updated successfully',
            'feedback': feedback.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# =============================================
# FACILITIES MANAGEMENT
# =============================================

@bp.route('/facilities', methods=['GET'])
@admin_required
def get_facilities():
    """Get all facilities"""
    try:
        mall_id = request.args.get('mall_id', 1, type=int)
        facility_type = request.args.get('type', '')
        
        query = Facility.query.filter_by(mall_id=mall_id)
        
        if facility_type:
            query = query.filter_by(type=facility_type)
        
        facilities = query.all()
        
        return jsonify({
            'facilities': [f.to_dict() for f in facilities],
            'total': len(facilities)
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/facilities', methods=['POST'])
@admin_required
def create_facility():
    """Create new facility"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400
    for field in ('name', 'type'):
        if not data.get(field) or not str(data.get(field)).strip():
            return jsonify({'error': f'{field} is required'}), 400
    mall_id = data.get('mall_id', 1)
    if not Mall.query.get(mall_id):
        return jsonify({'error': 'Mall not found'}), 404

    try:
        facility = Facility(
            mall_id=mall_id,
            name=str(data['name']).strip(),
            type=str(data['type']).strip(),
            floor=str(data['floor']).strip() if data.get('floor') is not None else None,
            unit=str(data['unit']).strip() if data.get('unit') is not None else None,
            description=data.get('description'),
            is_active=bool(data.get('is_active', True))
        )

        db.session.add(facility)
        db.session.commit()
        log_admin_action(int(get_jwt_identity()), 'create', 'facility', facility.id, {'name': facility.name})

        return jsonify({
            'message': 'Facility created successfully',
            'facility': facility.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/facilities/<int:facility_id>', methods=['PUT'])
@admin_required
def update_facility(facility_id):
    """Update facility"""
    facility = Facility.query.get_or_404(facility_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    try:
        if 'name' in data:
            name = str(data['name']).strip()
            if not name:
                return jsonify({'error': 'name cannot be empty'}), 400
            facility.name = name
        if 'type' in data:
            ftype = str(data['type']).strip()
            if not ftype:
                return jsonify({'error': 'type cannot be empty'}), 400
            facility.type = ftype
        if 'floor' in data:
            facility.floor = data['floor']
        if 'unit' in data:
            facility.unit = data['unit']
        if 'description' in data:
            facility.description = data['description']
        if 'is_active' in data:
            facility.is_active = bool(data['is_active'])

        db.session.commit()
        log_admin_action(int(get_jwt_identity()), 'update', 'facility', facility.id, data)

        return jsonify({
            'message': 'Facility updated successfully',
            'facility': facility.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/facilities/<int:facility_id>', methods=['DELETE'])
@admin_required
def delete_facility(facility_id):
    """Delete facility"""
    facility = Facility.query.get_or_404(facility_id)
    try:
        name = facility.name
        db.session.delete(facility)
        db.session.commit()
        log_admin_action(int(get_jwt_identity()), 'delete', 'facility', facility_id, {'name': name})

        return jsonify({'message': 'Facility deleted successfully'}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# =============================================
# AUDIT LOGS
# =============================================

@bp.route('/audit-logs', methods=['GET'])
@admin_required
def get_audit_logs():
    """Get admin audit logs"""
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 50, type=int)
        action = request.args.get('action', '')
        
        query = AuditLog.query
        
        if action:
            query = query.filter_by(action=action)
        
        logs = query.order_by(
            desc(AuditLog.timestamp)
        ).paginate(page=page, per_page=per_page, error_out=False)
        
        return jsonify({
            'logs': [l.to_dict() for l in logs.items],
            'total': logs.total,
            'pages': logs.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def log_admin_action(admin_id, action, entity_type, entity_id=None, details=None):
    """Helper function to log admin actions"""
    try:
        log = AuditLog(
            admin_id=admin_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        print(f"Error logging admin action: {e}")


# =============================================
# STORES MANAGEMENT
# =============================================

@bp.route('/stores', methods=['GET'])
def get_all_stores():
    """Get all stores for admin"""
    try:
        stores = Store.query.all()
        return jsonify({
            'stores': [store.to_dict() for store in stores],
            'count': len(stores)
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/stores', methods=['POST'])
@admin_required
def create_store():
    """Create a new store"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    # Validate required fields
    required_fields = ['name', 'mall_id', 'category_id', 'floor', 'unit']
    for field in required_fields:
        val = data.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            return jsonify({'error': f'{field} is required'}), 400

    if not Mall.query.get(data['mall_id']):
        return jsonify({'error': 'Mall not found'}), 404
    if not Category.query.get(data['category_id']):
        return jsonify({'error': 'Category not found'}), 404

    status = str(data.get('status', 'open')).strip()
    if status not in ('open', 'closed', 'temporarily_closed'):
        return jsonify({'error': 'Invalid status'}), 400

    try:
        store = Store(
            name=str(data['name']).strip(),
            mall_id=int(data['mall_id']),
            category_id=int(data['category_id']),
            floor=str(data['floor']).strip(),
            unit=str(data['unit']).strip(),
            description=data.get('description'),
            status=status
        )

        db.session.add(store)
        db.session.commit()

        # Log action
        log_admin_action(int(get_jwt_identity()), 'create', 'store', store.id, {'name': store.name})

        return jsonify({
            'message': 'Store created successfully',
            'store': store.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/stores/<int:store_id>', methods=['PUT'])
@admin_required
def update_store(store_id):
    """Update a store"""
    store = Store.query.get_or_404(store_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    try:
        if 'name' in data:
            name = str(data['name']).strip()
            if not name:
                return jsonify({'error': 'name cannot be empty'}), 400
            store.name = name
        if 'category_id' in data:
            if not Category.query.get(data['category_id']):
                return jsonify({'error': 'Category not found'}), 404
            store.category_id = int(data['category_id'])
        if 'floor' in data:
            store.floor = str(data['floor']).strip()
        if 'unit' in data:
            store.unit = str(data['unit']).strip()
        if 'description' in data:
            store.description = data['description']
        if 'status' in data:
            status = str(data['status']).strip()
            if status not in ('open', 'closed', 'temporarily_closed'):
                return jsonify({'error': 'Invalid status'}), 400
            store.status = status

        db.session.commit()

        # Log action
        log_admin_action(int(get_jwt_identity()), 'update', 'store', store.id, data)

        return jsonify({
            'message': 'Store updated successfully',
            'store': store.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/stores/<int:store_id>', methods=['DELETE'])
@admin_required
def delete_store(store_id):
    """Delete a store"""
    store = Store.query.get_or_404(store_id)

    try:
        name = store.name
        db.session.delete(store)
        db.session.commit()

        # Log action
        log_admin_action(int(get_jwt_identity()), 'delete', 'store', store_id, {'name': name})

        return jsonify({'message': 'Store deleted successfully'}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# =============================================
# OFFERS MANAGEMENT
# =============================================

@bp.route('/offers', methods=['GET'])
@admin_required
def get_all_offers():
    """Get all offers for admin"""
    try:
        offers = Offer.query.all()
        return jsonify({
            'offers': [offer.to_dict() for offer in offers],
            'count': len(offers)
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/offers', methods=['POST'])
@admin_required
def create_offer():
    """Create a new offer"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    required_fields = ['store_id', 'title', 'description', 'start_date', 'end_date']
    for field in required_fields:
        val = data.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            return jsonify({'error': f'{field} is required'}), 400

    if not Store.query.get(data['store_id']):
        return jsonify({'error': 'Store not found'}), 404

    try:
        start_d = date.fromisoformat(str(data['start_date']))
        end_d = date.fromisoformat(str(data['end_date']))
    except ValueError:
        return jsonify({'error': 'Invalid date format; use YYYY-MM-DD'}), 400
    if end_d < start_d:
        return jsonify({'error': 'end_date must be on or after start_date'}), 400

    try:
        offer = Offer(
            store_id=int(data['store_id']),
            title=str(data['title']).strip(),
            description=str(data['description']).strip(),
            start_date=start_d,
            end_date=end_d,
            is_featured=bool(data.get('is_featured', False)),
            is_active=bool(data.get('is_active', True))
        )

        db.session.add(offer)
        db.session.commit()

        log_admin_action(int(get_jwt_identity()), 'create', 'offer', offer.id, {'title': offer.title})

        return jsonify({
            'message': 'Offer created successfully',
            'offer': offer.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/offers/<int:offer_id>', methods=['PUT'])
@admin_required
def update_offer(offer_id):
    """Update an offer"""
    offer = Offer.query.get_or_404(offer_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    try:
        if 'store_id' in data:
            if not Store.query.get(data['store_id']):
                return jsonify({'error': 'Store not found'}), 404
            offer.store_id = int(data['store_id'])
        if 'title' in data:
            offer.title = str(data['title']).strip()
        if 'description' in data:
            offer.description = str(data['description']).strip()
        if 'start_date' in data:
            try:
                offer.start_date = date.fromisoformat(str(data['start_date']))
            except ValueError:
                return jsonify({'error': 'Invalid start_date; use YYYY-MM-DD'}), 400
        if 'end_date' in data:
            try:
                offer.end_date = date.fromisoformat(str(data['end_date']))
            except ValueError:
                return jsonify({'error': 'Invalid end_date; use YYYY-MM-DD'}), 400
        if offer.end_date < offer.start_date:
            return jsonify({'error': 'end_date must be on or after start_date'}), 400
        if 'is_featured' in data:
            offer.is_featured = bool(data['is_featured'])
        if 'is_active' in data:
            offer.is_active = bool(data['is_active'])

        db.session.commit()

        log_admin_action(int(get_jwt_identity()), 'update', 'offer', offer.id, data)

        return jsonify({
            'message': 'Offer updated successfully',
            'offer': offer.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/offers/<int:offer_id>', methods=['DELETE'])
@admin_required
def delete_offer(offer_id):
    """Delete an offer"""
    offer = Offer.query.get_or_404(offer_id)

    try:
        title = offer.title
        db.session.delete(offer)
        db.session.commit()

        log_admin_action(int(get_jwt_identity()), 'delete', 'offer', offer_id, {'title': title})

        return jsonify({'message': 'Offer deleted successfully'}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# =============================================
# EVENTS MANAGEMENT
# =============================================

@bp.route('/events', methods=['GET'])
@admin_required
def get_all_events():
    """Get all events for admin"""
    try:
        events = Event.query.all()
        return jsonify({
            'events': [event.to_dict() for event in events],
            'count': len(events)
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/events', methods=['POST'])
@admin_required
def create_event():
    """Create a new event"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    required_fields = ['mall_id', 'name', 'description', 'event_date', 'location']
    for field in required_fields:
        val = data.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            return jsonify({'error': f'{field} is required'}), 400

    if not Mall.query.get(data['mall_id']):
        return jsonify({'error': 'Mall not found'}), 404

    try:
        parsed_date = datetime.fromisoformat(str(data['event_date']))
    except ValueError:
        return jsonify({'error': 'Invalid event_date format; use ISO datetime'}), 400

    try:
        event = Event(
            mall_id=int(data['mall_id']),
            name=str(data['name']).strip(),
            description=str(data['description']).strip(),
            event_date=parsed_date,
            location=str(data['location']).strip(),
            is_active=bool(data.get('is_active', True)),
        )

        db.session.add(event)
        db.session.commit()

        log_admin_action(int(get_jwt_identity()), 'create', 'event', event.id, {'name': event.name})

        return jsonify({
            'message': 'Event created successfully',
            'event': event.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/events/<int:event_id>', methods=['PUT'])
@admin_required
def update_event(event_id):
    """Update an event"""
    event = Event.query.get_or_404(event_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    try:
        if 'name' in data:
            event.name = str(data['name']).strip()
        if 'description' in data:
            event.description = str(data['description']).strip()
        if 'event_date' in data:
            try:
                event.event_date = datetime.fromisoformat(str(data['event_date']))
            except ValueError:
                return jsonify({'error': 'Invalid event_date format; use ISO datetime'}), 400
        if 'location' in data:
            event.location = str(data['location']).strip()
        if 'is_active' in data:
            event.is_active = bool(data['is_active'])

        db.session.commit()

        log_admin_action(int(get_jwt_identity()), 'update', 'event', event.id, data)

        return jsonify({
            'message': 'Event updated successfully',
            'event': event.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/events/<int:event_id>', methods=['DELETE'])
@admin_required
def delete_event(event_id):
    """Delete an event"""
    event = Event.query.get_or_404(event_id)

    try:
        name = event.name
        db.session.delete(event)
        db.session.commit()

        log_admin_action(int(get_jwt_identity()), 'delete', 'event', event_id, {'name': name})

        return jsonify({'message': 'Event deleted successfully'}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/ai/chat', methods=['POST'])
@admin_required
def admin_ai_chat():
    """Admin AI Business Intelligence Agent chatbot endpoint"""
    import time
    from app.services.admin_ai import run_admin_ai
    import logging
    
    data = request.get_json()
    if not data or not data.get('message'):
        return jsonify({'error': 'Message parameter is required'}), 400
        
    message = data['message']
    admin_id = get_jwt_identity()
    
    start_time = time.time()
    
    try:
        # Run agent
        result = run_admin_ai(message)
        
        execution_time = time.time() - start_time
        
        logging.getLogger('app.routes.admin_routes').info(
            f"Admin AI Request ID: {admin_id} | "
            f"Tools used: {result['tools_used']} | "
            f"Execution time: {execution_time:.3f}s | Success: True"
        )
        
        return jsonify({
            'answer': result['answer'],
            'evidence': result['evidence'],
            'tools_used': result['tools_used'],
            'confidence': result['confidence']
        }), 200
        
    except Exception as e:
        execution_time = time.time() - start_time
        logging.getLogger('app.routes.admin_routes').error(
            f"Admin AI Request ID: {admin_id} | "
            f"Execution time: {execution_time:.3f}s | Success: False | Error: {str(e)}"
        )
        return jsonify({'error': str(e)}), 500


@bp.route('/analytics/insights', methods=['GET'])
@admin_required
def get_insights_analytics():
    """Get AI business insights (stored or dynamically derived from real analytics)."""
    try:
        from app.models.analytics import AIBusinessInsight
        start_date, end_date = parse_period_args()
        insights = AIBusinessInsight.query.filter(
            AIBusinessInsight.created_at >= start_date,
            AIBusinessInsight.created_at <= end_date
        ).order_by(desc(AIBusinessInsight.created_at)).all()

        result = []
        for i in insights:
            result.append({
                'id': i.id,
                'insight_type': i.insight_type,
                'title': i.title,
                'summary': i.summary,
                'recommendation': i.recommendation,
                'severity': i.severity,
                'evidence': i.evidence,
                'created_at': i.created_at.isoformat() if i.created_at else None
            })
        if not result:
            result = service.get_dynamic_insights(start_date, end_date)
        return jsonify({'insights': result}), 200
    except ValueError as val_err:
        return jsonify({'error': str(val_err)}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/analytics/segments', methods=['GET'])
@admin_required
def get_segments_analytics():
    """Get customer segmentation data (stored or derived from real session/event activity)."""
    try:
        from app.models.analytics import CustomerSegment

        segments = db.session.query(
            CustomerSegment.segment_name,
            func.count(CustomerSegment.id).label('count')
        ).group_by(CustomerSegment.segment_name).all()

        result = []
        for s in segments:
            result.append({
                'segment_name': s.segment_name or 'Uncategorized',
                'count': s.count
            })
        if not result:
            result = service.get_dynamic_segments()

        return jsonify({'segments': result}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


