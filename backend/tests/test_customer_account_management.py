import pytest
from flask_jwt_extended import create_access_token
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.config import TestingConfig
from app.models import AccountRestriction, Admin, CustomerSession, User


class CustomerAccountTestingConfig(TestingConfig):
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_ECHO = False
    SECRET_KEY = 'customer-account-test-secret'
    JWT_SECRET_KEY = 'customer-account-test-jwt-secret'


@pytest.fixture()
def app():
    application = create_app(CustomerAccountTestingConfig)
    application.config.update(TESTING=True)
    with application.app_context():
        db.drop_all()
        db.create_all()
        customer = User(
            name='Customer One',
            email='customer@example.test',
            password_hash=generate_password_hash('CustomerPass1'),
        )
        idle_customer = User(
            name='Idle Customer',
            email='idle@example.test',
            password_hash=generate_password_hash('CustomerPass1'),
        )
        admin = Admin(
            name='Mall Administrator',
            email='admin@example.test',
            password_hash=generate_password_hash('AdminPass1'),
            role='admin',
        )
        db.session.add_all([customer, idle_customer, admin])
        db.session.commit()
        application.customer_id = customer.id
        application.idle_customer_id = idle_customer.id
        application.admin_id = admin.id
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def admin_headers(app):
    with app.app_context():
        token = create_access_token(
            identity=app.admin_id,
            additional_claims={'role': 'admin', 'is_admin': True},
        )
    return {'Authorization': f'Bearer {token}'}


def test_auth_guard_preflight_allows_no_cache_headers(client):
    response = client.options(
        '/api/auth/profile',
        headers={
            'Origin': 'http://localhost:3000',
            'Access-Control-Request-Method': 'GET',
            'Access-Control-Request-Headers': 'authorization, cache-control, pragma',
        },
    )

    assert response.status_code == 200
    allowed_headers = response.headers.get('Access-Control-Allow-Headers', '').lower()
    assert 'authorization' in allowed_headers
    assert 'cache-control' in allowed_headers
    assert 'pragma' in allowed_headers


def test_customer_list_is_admin_only_and_reports_real_session_counts(app, client, admin_headers):
    with app.app_context():
        customer_token = create_access_token(identity=app.customer_id)
    customer_headers = {'Authorization': f'Bearer {customer_token}'}

    assert client.get('/api/admin/users').status_code == 401
    assert client.get('/api/admin/users', headers=customer_headers).status_code == 403
    assert client.get('/api/admin/audit-logs').status_code == 401
    assert client.get('/api/admin/stores').status_code == 200

    response = client.get('/api/admin/users?search=customer%40example.test', headers=admin_headers)
    assert response.status_code == 200
    data = response.get_json()
    assert data['stats'] == {
        'total_users': 2,
        'currently_logged_in': 1,
        'active_accounts': 2,
        'blocked_accounts': 0,
    }
    assert data['total'] == 1
    assert data['users'][0]['email'] == 'customer@example.test'
    assert data['users'][0]['is_logged_in'] is True
    assert 'password' not in data['users'][0]
    assert 'password_hash' not in data['users'][0]


def test_block_unblock_and_suspend_revoke_existing_customer_tokens(app, client, admin_headers):
    login = client.post('/api/auth/login', json={
        'email': 'customer@example.test',
        'password': 'CustomerPass1',
    })
    assert login.status_code == 200
    customer_token = login.get_json()['access_token']
    customer_headers = {'Authorization': f'Bearer {customer_token}'}
    assert client.get('/api/auth/profile', headers=customer_headers).status_code == 200

    block_response = client.put(
        f'/api/admin/users/{app.customer_id}',
        headers=admin_headers,
        json={'action': 'block', 'reason': 'Repeated abusive activity'},
    )
    assert block_response.status_code == 200
    assert client.get('/api/auth/profile', headers=customer_headers).status_code == 401

    assert client.post('/api/auth/login', json={
        'email': 'customer@example.test',
        'password': 'CustomerPass1',
    }).status_code == 403

    blocked_list = client.get(
        '/api/admin/users?status=blocked',
        headers=admin_headers,
    ).get_json()
    assert blocked_list['stats']['blocked_accounts'] == 1
    assert blocked_list['users'][0]['account_status'] == 'blocked'
    assert blocked_list['stats']['currently_logged_in'] == 0

    logs_response = client.get('/api/admin/audit-logs', headers=admin_headers)
    assert logs_response.status_code == 200
    block_log = next(
        log for log in logs_response.get_json()['logs']
        if log['entity_type'] == 'customer_account' and log['action'] == 'block'
    )
    assert block_log['details']['reason'] == 'Repeated abusive activity'

    unblock_response = client.put(
        f'/api/admin/users/{app.customer_id}',
        headers=admin_headers,
        json={'action': 'unblock', 'reason': 'Review completed'},
    )
    assert unblock_response.status_code == 200
    assert client.get('/api/auth/profile', headers=customer_headers).status_code == 401

    relogin = client.post('/api/auth/login', json={
        'email': 'customer@example.test',
        'password': 'CustomerPass1',
    })
    assert relogin.status_code == 200
    refreshed_headers = {'Authorization': f"Bearer {relogin.get_json()['access_token']}"}
    assert client.get('/api/auth/profile', headers=refreshed_headers).status_code == 200

    suspend_response = client.put(
        f'/api/admin/users/{app.customer_id}',
        headers=admin_headers,
        json={'action': 'suspend', 'reason': 'Security review required'},
    )
    assert suspend_response.status_code == 200
    assert client.get('/api/auth/profile', headers=refreshed_headers).status_code == 401
    suspended = client.get(
        '/api/admin/users?status=suspended',
        headers=admin_headers,
    ).get_json()
    assert suspended['users'][0]['account_status'] == 'suspended', suspended
    actions = {
        log['action']
        for log in client.get('/api/admin/audit-logs', headers=admin_headers).get_json()['logs']
        if log['entity_type'] == 'customer_account'
    }
    assert actions == {'block', 'unblock', 'suspend'}

    with app.app_context():
        restriction = AccountRestriction.query.filter_by(user_id=app.customer_id).one()
        assert restriction.status == 'suspended'
        assert CustomerSession.query.filter_by(
            user_id=app.customer_id,
            revoked_at=None,
        ).count() == 0


def test_account_actions_require_valid_reason_and_admin(client, app):
    with app.app_context():
        customer_token = create_access_token(identity=app.customer_id)
    customer_headers = {'Authorization': f'Bearer {customer_token}'}
    response = client.put(
        f'/api/admin/users/{app.customer_id}',
        headers=customer_headers,
        json={'action': 'block', 'reason': 'bad'},
    )
    assert response.status_code == 403

    with app.app_context():
        admin_token = create_access_token(
            identity=app.admin_id,
            additional_claims={'role': 'admin', 'is_admin': True},
        )
    response = client.put(
        f'/api/admin/users/{app.customer_id}',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={'action': 'block', 'reason': 'bad'},
    )
    assert response.status_code == 400
    with app.app_context():
        assert User.query.get(app.customer_id).is_active is True
    print('phase: blocked login', flush=True)
