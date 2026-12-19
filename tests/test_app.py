import pytest
import os
import json
import re
from flask import render_template
from app import create_app
from config import TestingConfig
from unittest.mock import patch

@pytest.fixture
def app():
    """Create and configure a test app instance."""
    app = create_app('testing')
    return app

@pytest.fixture
def client(app):
    """A test client for the app."""
    return app.test_client()


@pytest.fixture
def auth_session(client):
    """A test client with authenticated session."""
    with client.session_transaction() as sess:
        sess['user'] = 'testadmin'
    return client


@pytest.fixture
def auth_patches():
    """Patches for auth methods."""
    with patch('lib.routes.admin.help.auth.current_user', return_value='testadmin'), \
         patch('lib.routes.admin.help.auth.get_user_role', return_value='administrator'):
        yield


@pytest.fixture(autouse=True)
def mock_setup_completed():
    """Mock setup as completed for all tests."""
    import lib.routes.setup.index as setup_module
    original_is_setup_completed = setup_module.is_setup_completed

    def mock_is_setup_completed(base_path):
        return True

    setup_module.is_setup_completed = mock_is_setup_completed

    yield

    # Restore original function
    setup_module.is_setup_completed = original_is_setup_completed
def test_home_page(client):
    """Test that home page loads."""
    response = client.get('/')
    assert response.status_code == 200


def test_rate_limit_rejects_spoofed_forwarded_ip(client):
    """A client must not be able to bypass rate limiting by faking X-Forwarded-For."""
    saw_429 = False
    for i in range(350):
        response = client.get('/', headers={'X-Forwarded-For': f'203.0.113.{i % 250}'})
        if response.status_code == 429:
            saw_429 = True
            break
    assert saw_429, 'spoofed forwarded IPs should still trigger the rate limit after the per-IP threshold is exceeded'


def test_testing_mode_ignores_trusted_proxy_env(monkeypatch):
    """Testing mode must never trust forwarded headers, even if a proxy is configured in the environment."""
    monkeypatch.setenv('TRUSTED_PROXY_IPS', '127.0.0.1')
    app = create_app('testing')
    with app.test_client() as client:
        saw_429 = False
        for i in range(350):
            response = client.get('/', headers={'X-Forwarded-For': f'203.0.113.{i % 250}'})
            if response.status_code == 429:
                saw_429 = True
                break
        assert saw_429, 'testing mode should ignore configured proxy trust for rate limiting'


def test_cluster_session_backend_failure_returns_503(monkeypatch):
    import redis
    from config import TestingConfig

    class BrokenRedis:
        def ping(self):
            return True

        def get(self, key):
            raise redis.ConnectionError('redis is unavailable')

    monkeypatch.setattr(TestingConfig, 'LOAD_BALANCING_ENABLED', True)
    monkeypatch.setattr(TestingConfig, 'REDIS_URL', 'redis://cluster-test/0')
    monkeypatch.setattr(redis.Redis, 'from_url', lambda *args, **kwargs: BrokenRedis())

    app = create_app('testing')
    app.config['PROPAGATE_EXCEPTIONS'] = False
    client = app.test_client()
    client.set_cookie(app.config['SESSION_COOKIE_NAME'], 'a' * 24)

    response = client.get('/health')

    assert response.status_code == 503
    assert b'Shared cluster storage' in response.data


def test_post_creation_requires_login(client):
    """Test that creating a post requires login."""
    response = client.post('/create/post', data={
        'title': 'Test Post',
        'content': 'Test content'
    })
    # Should redirect to login or return error
    assert response.status_code in [302, 403]


def test_admin_help_route_renders(auth_session, auth_patches):
    """Test that the admin help page is available."""
    response = auth_session.get('/admin/help')
    assert response.status_code == 200
    assert b'Hilfe' in response.data or b'Help' in response.data


def test_admin_help_url_for_builds(app):
    """Test that the named admin_help endpoint can be built."""
    with app.test_request_context():
        assert app.url_for('admin_help') == '/admin/help'


def test_admin_templates_include_help_link():
    """Test that admin templates include a link to the help page."""
    admin_template_files = [
        'templates/admin/posts/index.html',
        'templates/admin/settings/index.html',
        'templates/admin/backup/index.html',
        'templates/admin/users/index.html',
        'templates/admin/theme_creator/new.html',
        'templates/admin/theme_creator/index.html',
        'templates/admin/theme_creator/edit.html',
        'templates/admin/backup/remote_settings.html',
        'templates/admin/manage/templates/index.html',
        'templates/admin/analytics/index.html',
        'templates/admin/media/index.html',
    ]
    project_root = os.path.dirname(os.path.dirname(__file__))
    for relative_path in admin_template_files:
        path = os.path.join(project_root, relative_path)
        assert os.path.exists(path), f"Missing template file: {relative_path}"
        content = open(path, encoding='utf-8').read()
        assert 'url_for(\'admin_help\')' in content or '/admin/help' in content, f"Help link missing in {relative_path}"


def test_admin_stylesheet_page_uses_shared_admin_layout(app):
    """Admin pages should render through the shared admin sidebar."""
    with patch(
        'lib.core.load_engine_config',
        return_value={'active_design': 'classic-2000s'},
    ), app.test_request_context('/admin/manage/templates'):
        html = render_template(
            'admin/manage/templates/index.html',
            stylesheets=[],
            active_theme=None,
        )
        assert 'SiteForge Admin' in html
        assert 'Stylesheet Verwaltung' in html
        assert 'href="/admin/engine/"' in html
        assert html.count('<main') == 1
        assert html.rfind(
            '/designs/classic-2000s/static/admin.css'
        ) > html.rfind('</main>')


def test_post_editor_and_admin_pages_use_shared_admin_css():
    project_root = os.path.dirname(os.path.dirname(__file__))
    for relative_path in (
        'templates/admin/posts/create.html',
        'templates/admin/posts/edit.html',
    ):
        content = open(
            os.path.join(project_root, relative_path),
            encoding='utf-8',
        ).read()
        assert 'admin/posts/_editor.html' in content

    editor_partial = open(
        os.path.join(project_root, 'templates/admin/posts/_editor.html'),
        encoding='utf-8',
    ).read()
    assert '/static/post-editor.css' in editor_partial
    assert '/static/post-editor.js' in editor_partial
    assert 'href="/static/theme.css"' not in editor_partial
    assert 'href="{{ design_admin_css }}"' not in editor_partial
    assert 'href="{{ design_public_css }}"' not in editor_partial

    post_editor_css = open(
        os.path.join(project_root, 'static/post-editor.css'),
        encoding='utf-8',
    ).read()
    assert '.post-editor-app' in post_editor_css
    assert '.post-editor-topbar' in post_editor_css
    assert '.post-editor-canvas-sheet' in post_editor_css
    assert '.post-editor-palette' in post_editor_css
    assert '.post-editor-block__content' in post_editor_css

    admin_css = open(
        os.path.join(project_root, 'static/admin.css'),
        encoding='utf-8',
    ).read()
    assert '.admin-main .metric-card' in admin_css
    assert '.admin-main .file-card' in admin_css
    assert '.remote-settings-form' in admin_css


def test_remote_backup_page_uses_shared_admin_layout(app):
    with patch(
        'lib.core.load_engine_config',
        return_value={'active_design': 'classic-2000s'},
    ), app.test_request_context('/admin/manage/backup/remote-settings'):
        html = render_template(
            'admin/backup/remote_settings.html',
            settings={},
            messages=[],
        )

    assert 'SiteForge Admin' in html
    assert 'remote-settings-form' in html
    assert html.count('<main') == 1
    assert html.rfind(
        '/designs/classic-2000s/static/admin.css'
    ) > html.rfind('</main>')


def test_admin_help_page_highlights_help_tab(app):
    """The help page should mark the help entry as active in the shared sidebar."""
    with app.test_request_context('/admin/help'):
        html = render_template('admin/help.html')
        assert re.search(r'<a href="/admin/help"[^>]*class="active"', html, re.S)


def test_admin_roles_page_highlights_roles_tab(app):
    """The roles page should activate the roles link instead of the users link."""
    with app.test_request_context('/admin/users/roles'):
        html = render_template('admin/base.html')
        assert re.search(r'<a href="/admin/users/roles"[^>]*class="active"', html, re.S)
        assert not re.search(r'<a href="/admin/users"[^>]*class="active"', html, re.S)


def test_license_validation_requires_runtime_fingerprint(tmp_path, monkeypatch):
    """License signatures must change when the runtime fingerprint changes."""
    import hashlib
    import hmac
    import _license_check

    secret = 'test-secret'
    monkeypatch.setenv('SITEFORGE_LICENSE_SECRET', secret)

    base_file = tmp_path / 'stub.txt'
    base_file.write_text('hello', encoding='utf-8')
    fingerprint = hashlib.sha256(str(base_file).encode('utf-8')).hexdigest()

    payload = f'license-key:{fingerprint}'.encode('utf-8')
    expected_sig = hmac.new(secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()

    monkeypatch.setattr(_license_check, '_runtime_fingerprint', lambda base_dir: fingerprint)
    monkeypatch.setattr(_license_check, '_read_license_signature', lambda base_dir: expected_sig)

    assert _license_check._verify_local_signature(tmp_path, 'license-key') is True

    altered = tmp_path / 'altered.txt'
    altered.write_text('goodbye', encoding='utf-8')
    altered_fingerprint = hashlib.sha256(str(altered).encode('utf-8')).hexdigest()
    monkeypatch.setattr(_license_check, '_runtime_fingerprint', lambda base_dir: altered_fingerprint)

    assert _license_check._verify_local_signature(tmp_path, 'license-key') is False


def test_license_validation_skipped_in_ci():
    """Test that license validation is properly skipped in CI environments."""
    import os
    import sys
    from unittest.mock import patch, MagicMock
    
    # Mock the license check module to test the logic
    with patch('sys.modules', {'pytest': MagicMock()}):
        # Import should not fail when pytest is detected
        try:
            import _license_check
            # If we get here, the license check was skipped
            assert True
        except SystemExit:
            # If we get here, license validation ran and failed
            assert False, "License validation should be skipped in test environment"