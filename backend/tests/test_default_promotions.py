from flask_jwt_extended import create_access_token

from app import _seed_default_offers_and_events, create_app, db
from app.config import TestingConfig
from app.models import Admin


class DefaultPromotionsTestingConfig(TestingConfig):
    TESTING = False
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_ECHO = False
    SECRET_KEY = 'default-promotions-test-secret'
    JWT_SECRET_KEY = 'default-promotions-test-jwt-secret'


def test_default_offers_and_events_are_seeded_and_visible_to_admin_and_public():
    app = create_app(DefaultPromotionsTestingConfig)
    with app.app_context():
        _seed_default_offers_and_events(app)
        admin = Admin.query.filter_by(email=app.config['ADMIN_EMAIL']).one()
        token = create_access_token(
            identity=admin.id,
            additional_claims={'role': 'admin', 'is_admin': True},
        )

    client = app.test_client()
    public_offers = client.get('/api/offers/?mall_id=1').get_json()
    public_events = client.get('/api/events/?mall_id=1').get_json()
    admin_headers = {'Authorization': f'Bearer {token}'}
    admin_offers = client.get('/api/admin/offers', headers=admin_headers).get_json()
    admin_events = client.get('/api/admin/events', headers=admin_headers).get_json()

    assert public_offers['count'] == 3
    assert {offer['title'] for offer in public_offers['offers']} == {
        '30% off on Winter Collection',
        'Buy 2 Get 1 Free',
        '20% off on Movie Tickets',
    }
    assert public_events['count'] == 2
    assert admin_offers['count'] == 3
    assert admin_events['count'] == 2
