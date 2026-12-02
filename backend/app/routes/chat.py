import uuid
from datetime import date, datetime
from flask import Blueprint, request, jsonify
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from app import db
from app.models import ChatSession, ChatMessage, Store, Offer, Event, Facility, Mall
from app.services.chat_analytics_service import classify_chat_intent
from app.services.gemini_chatbot import get_gemini_chatbot

bp = Blueprint('chat', __name__, url_prefix='/api/chat')

# Initialize Gemini-powered chatbot
chatbot = get_gemini_chatbot()


def _optional_customer_user_id():
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt()
        if claims and not claims.get('is_admin') and claims.get('role') != 'admin':
            return int(get_jwt_identity())
    except Exception:
        pass
    return None


@bp.route('/', methods=['POST'])
def chat():
    """Main chatbot endpoint with Gemini AI and grounded mall DB context."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data.get('user_message') or not str(data.get('user_message')).strip():
        return jsonify({'error': 'user_message required'}), 400

    session_id = str(data.get('session_id') or '').strip() or f"session_{uuid.uuid4().hex}"
    user_message = str(data.get('user_message')).strip()
    mall_id = data.get('mall_id', 1)
    if not isinstance(mall_id, int) or isinstance(mall_id, bool):
        try:
            mall_id = int(mall_id)
        except (TypeError, ValueError):
            return jsonify({'error': 'Invalid mall_id'}), 400
    detected_intent = classify_chat_intent(user_message)
    bot_intent = 'conversational'
    user_id = _optional_customer_user_id()

    # Get or create session safely
    session = None
    try:
        session = ChatSession.query.filter_by(session_id=session_id).first()
        if not session:
            session = ChatSession(
                session_id=session_id,
                user_id=user_id,
                mall_id=mall_id
            )
            db.session.add(session)
            db.session.commit()
        elif user_id and session.user_id is None:
            session.user_id = user_id

        # Save user message
        user_msg = ChatMessage(
            session_id=session.id,
            role='user',
            message=user_message,
            intent=detected_intent
        )
        session.updated_at = datetime.utcnow()
        db.session.add(user_msg)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"⚠️ Chat DB session/message error: {e}")

    # Gather accurate, active database context for better responses
    db_context = {'stores': [], 'offers': [], 'events': [], 'facilities': [], 'mall': None}
    try:
        mall = Mall.query.get(mall_id)
        if mall:
            db_context['mall'] = mall.to_dict()
        db_context['stores'] = [
            s.to_dict() for s in Store.query.filter_by(mall_id=mall_id).order_by(Store.name).limit(50).all()
        ]
        today = date.today()
        db_context['offers'] = [
            o.to_dict() for o in Offer.query.join(Offer.store).filter(
                Store.mall_id == mall_id,
                Offer.is_active == True,
                Offer.start_date <= today,
                Offer.end_date >= today,
            ).limit(15).all()
        ]
        db_context['events'] = [
            e.to_dict() for e in Event.query.filter(
                Event.mall_id == mall_id,
                Event.is_active == True,
                Event.event_date >= datetime.now(),
            ).order_by(Event.event_date).limit(10).all()
        ]
        db_context['facilities'] = [
            f.to_dict() for f in Facility.query.filter_by(mall_id=mall_id, is_active=True).limit(20).all()
        ]
    except Exception as e:
        db.session.rollback()
        print(f"⚠️ Chat DB context error: {e}")

    # Generate intelligent response using conversational chatbot
    try:
        result = chatbot.generate_response(
            user_message=user_message,
            session_id=session_id,
            db_context=db_context
        )

        response_text = result.get('response', 'I apologize, but I encountered an error.')
        suggestions = result.get('suggestions', [])
        bot_intent = result.get('intent') or 'conversational'
        intent = detected_intent

    except Exception as e:
        # Fallback if chatbot service fails
        print(f"❌ Chatbot Error: {e}")
        import traceback
        traceback.print_exc()
        response_text = "I'm having a bit of trouble right now. Please try again! 😊"
        bot_intent = 'error'
        intent = 'error'
        suggestions = ['Show me stores', 'What offers are available?', 'Upcoming events']

    # Save bot response safely
    if session:
        try:
            bot_msg = ChatMessage(
                session_id=session.id,
                role='bot',
                message=response_text,
                intent=bot_intent
            )
            db.session.add(bot_msg)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"⚠️ Chat save bot message error: {e}")

    return jsonify({
        'session_id': session_id,
        'response': response_text,
        'intent': intent,
        'suggestions': suggestions
    }), 200


@bp.route('/history', methods=['GET'])
def get_chat_history():
    """Get chat history for a session"""
    session_id = request.args.get('session_id')
    
    if not session_id:
        return jsonify({'error': 'session_id required'}), 400
    
    session = ChatSession.query.filter_by(session_id=session_id).first()
    
    if not session:
        return jsonify({'messages': []}), 200
    
    messages = ChatMessage.query.filter_by(session_id=session.id).order_by(ChatMessage.timestamp).all()
    
    return jsonify({
        'messages': [msg.to_dict() for msg in messages],
        'count': len(messages)
    }), 200


@bp.route('/clear', methods=['POST'])
def clear_history():
    """Clear chat history for a session"""
    data = request.get_json(silent=True) or {}
    session_id = data.get('session_id')

    if not session_id:
        return jsonify({'error': 'session_id required'}), 400

    session = ChatSession.query.filter_by(session_id=session_id).first()

    if session:
        # Delete all messages for this session
        ChatMessage.query.filter_by(session_id=session.id).delete()
        db.session.commit()
    chatbot.clear_conversation(session_id)

    return jsonify({'message': 'Chat history cleared'}), 200

