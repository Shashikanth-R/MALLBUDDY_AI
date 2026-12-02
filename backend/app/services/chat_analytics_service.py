"""Privacy-conscious analytics over persisted customer chatbot conversations."""
import re
from collections import Counter
from datetime import timedelta

from sqlalchemy import desc, func, or_

from app import db
from app.models import Category, ChatMessage, ChatSession, Store

MAX_ANALYZED_MESSAGES = 5000
MIN_FORECAST_MESSAGES = 14
MIN_FORECAST_ACTIVE_DAYS = 5
FORECAST_HISTORY_DAYS = 14

INTENT_KEYWORDS = {
    'offers': ('offer', 'deal', 'discount', 'sale', 'coupon', 'promotion'),
    'events': ('event', 'happening', 'activity', 'concert', 'program'),
    'facilities': ('facility', 'washroom', 'restroom', 'toilet', 'parking', 'atm'),
    'navigation': ('where', 'location', 'locate', 'direction', 'navigate', 'floor', 'map'),
    'stores': ('store', 'shop', 'brand', 'restaurant', 'shopper'),
}

EMAIL_PATTERN = re.compile(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b')
URL_PATTERN = re.compile(r'https?://\S+|www\.\S+', re.IGNORECASE)
PHONE_PATTERN = re.compile(r'(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)')
SAFE_TOPIC_TERMS = {
    'accessibility', 'activities', 'atm', 'budget', 'coffee', 'deals',
    'discounts', 'directions', 'electronics', 'events', 'fashion', 'food',
    'kids', 'location', 'movies', 'navigation', 'offers', 'parking', 'price',
    'restaurants', 'restroom', 'sales', 'shoes', 'store', 'washroom',
}


def classify_chat_intent(message):
    """Classify a customer question into a broad, non-sensitive topic."""
    normalized = message.lower()
    for intent, keywords in INTENT_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            return intent
    return 'other'


def _safe_terms(message, allowed_terms):
    """Return only catalog terms and known shopping topics, never arbitrary text."""
    cleaned = EMAIL_PATTERN.sub(' ', message)
    cleaned = URL_PATTERN.sub(' ', cleaned)
    cleaned = PHONE_PATTERN.sub(' ', cleaned)
    cleaned = re.sub(r'\b\d{3,}\b', ' ', cleaned)
    normalized = cleaned.lower()
    matched_terms = []
    for term in sorted(allowed_terms, key=len, reverse=True):
        pattern = r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])'
        if re.search(pattern, normalized):
            matched_terms.append(term)
    return matched_terms


def get_conversation_analytics(start_date, end_date, mall_id=None):
    """Aggregate stored chatbot history and offer a conservative baseline forecast."""
    date_filter = (
        ChatMessage.timestamp >= start_date,
        ChatMessage.timestamp <= end_date,
    )
    message_query = ChatMessage.query.join(ChatSession).filter(*date_filter)
    if mall_id is not None:
        message_query = message_query.filter(ChatSession.mall_id == mall_id)
    user_messages = message_query.filter(ChatMessage.role == 'user')
    bot_messages = message_query.filter(ChatMessage.role == 'bot')

    user_query_count = user_messages.count()
    assistant_response_count = bot_messages.count()
    conversation_count = user_messages.with_entities(
        func.count(func.distinct(ChatMessage.session_id))
    ).scalar() or 0

    fallback_count = bot_messages.filter(or_(
        ChatMessage.intent.in_(('fallback', 'error')),
        ChatMessage.message.ilike("I'm having a bit of trouble right now%"),
    )).count()

    daily_rows = db.session.query(
        func.date(ChatMessage.timestamp).label('day'),
        func.count(ChatMessage.id).label('count'),
    ).select_from(ChatMessage).join(ChatSession).filter(
        ChatMessage.role == 'user',
        *date_filter,
        *([ChatSession.mall_id == mall_id] if mall_id is not None else []),
    ).group_by(func.date(ChatMessage.timestamp)).order_by('day').all()
    daily_counts = {str(row.day): int(row.count) for row in daily_rows}

    day = start_date.date()
    last_day = end_date.date()
    daily_queries = []
    while day <= last_day:
        day_key = day.isoformat()
        daily_queries.append({'date': day_key, 'count': daily_counts.get(day_key, 0)})
        day += timedelta(days=1)

    if db.engine.dialect.name == 'sqlite':
        hour_expr = func.cast(func.strftime('%H', ChatMessage.timestamp), db.Integer)
    else:
        hour_expr = func.cast(func.extract('hour', ChatMessage.timestamp), db.Integer)
    hourly_rows = db.session.query(
        hour_expr.label('hour'),
        func.count(ChatMessage.id).label('count'),
    ).select_from(ChatMessage).join(ChatSession).filter(
        ChatMessage.role == 'user',
        *date_filter,
        *([ChatSession.mall_id == mall_id] if mall_id is not None else []),
    ).group_by('hour').all()
    hourly_counts = {int(row.hour): int(row.count) for row in hourly_rows if row.hour is not None}
    hourly_queries = [{'hour': hour, 'count': hourly_counts.get(hour, 0)} for hour in range(24)]

    analyzed_rows = user_messages.with_entities(
        ChatMessage.message, ChatMessage.intent
    ).order_by(desc(ChatMessage.timestamp)).limit(MAX_ANALYZED_MESSAGES).all()
    intent_counts = Counter()
    term_counts = Counter()
    allowed_terms = set(SAFE_TOPIC_TERMS)
    stores_query = Store.query
    categories_query = db.session.query(Category.name).join(Store, Store.category_id == Category.id)
    if mall_id is not None:
        stores_query = stores_query.filter(Store.mall_id == mall_id)
        categories_query = categories_query.filter(Store.mall_id == mall_id)
    allowed_terms.update(
        term.lower() for (name,) in stores_query.with_entities(Store.name).all()
        for term in re.findall(r"[a-zA-Z0-9]+", name)
        if len(term) > 2
    )
    allowed_terms.update(
        term.lower() for (name,) in categories_query.distinct().all()
        for term in re.findall(r"[a-zA-Z0-9]+", name)
        if len(term) > 2
    )
    for message, stored_intent in analyzed_rows:
        intent_counts[stored_intent or classify_chat_intent(message)] += 1
        term_counts.update(_safe_terms(message, allowed_terms))

    intents = [
        {'intent': intent, 'count': count}
        for intent, count in intent_counts.most_common()
    ]
    terms = [
        {'term': term, 'count': count}
        for term, count in term_counts.most_common()
        if count >= 2
    ][:10]

    calendar_days = max(0, (end_date.date() - start_date.date()).days + 1)
    active_days = sum(1 for entry in daily_queries if entry['count'] > 0)
    forecast_available = (
        calendar_days >= FORECAST_HISTORY_DAYS
        and user_query_count >= MIN_FORECAST_MESSAGES
        and active_days >= MIN_FORECAST_ACTIVE_DAYS
    )
    forecast = {
        'available': forecast_available,
        'method': '14-day observed daily-average baseline',
        'forecast_days': 7,
        'training_days': min(calendar_days, FORECAST_HISTORY_DAYS),
        'data_points': user_query_count,
        'active_days': active_days,
        'expected_queries_next_7_days': None,
    }
    if forecast_available:
        recent_counts = [entry['count'] for entry in daily_queries[-FORECAST_HISTORY_DAYS:]]
        forecast['expected_queries_next_7_days'] = round(
            (sum(recent_counts) / FORECAST_HISTORY_DAYS) * 7, 1
        )
    else:
        forecast['message'] = (
            'Not enough conversation history. A forecast requires at least '
            '14 calendar days, 14 customer questions, and activity on 5 days.'
        )

    return {
        'period': {
            'start': start_date.isoformat(),
            'end': end_date.isoformat(),
        },
        'summary': {
            'conversations': int(conversation_count),
            'user_queries': int(user_query_count),
            'assistant_responses': int(assistant_response_count),
            'average_queries_per_conversation': round(
                user_query_count / conversation_count, 2
            ) if conversation_count else 0,
            'fallback_responses': int(fallback_count),
            'fallback_rate_percent': round(
                fallback_count / assistant_response_count * 100, 2
            ) if assistant_response_count else 0,
        },
        'daily_queries': daily_queries,
        'hourly_queries': hourly_queries,
        'intent_distribution': intents,
        'top_terms': terms,
        'coverage': {
            'source': 'persisted chatbot messages',
            'mall_id': mall_id,
            'total_user_messages': int(user_query_count),
            'analyzed_user_messages': len(analyzed_rows),
            'analysis_truncated': user_query_count > MAX_ANALYZED_MESSAGES,
            'raw_message_text_returned': False,
        },
        'forecast': forecast,
    }
