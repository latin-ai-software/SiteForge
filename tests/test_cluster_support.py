from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
import importlib.util
import time
import uuid

import fakeredis
import pytest
import redis
from flask import Flask, request, session

from lib.security.cluster_session import RedisSessionInterface
from lib.security.ratelimiter import RateLimiter


requires_lua = pytest.mark.skipif(
    importlib.util.find_spec("lupa") is None,
    reason="fakeredis[lua] is required for Redis script tests",
)


@pytest.fixture
def redis_server():
    return fakeredis.FakeServer()


def create_limiter(server, namespace, max_requests=100, window_seconds=60):
    client = fakeredis.FakeRedis(server=server, decode_responses=True)
    return RateLimiter(
        "/tmp/siteforge-cluster-test",
        max_requests=max_requests,
        window_seconds=window_seconds,
        load_balancing_enabled=True,
        namespace=namespace,
        redis_client=client,
    )


def create_session_app(redis_client, prefix="siteforge:session:", timeout=3600):
    app = Flask(f"cluster-node-{uuid.uuid4().hex}")
    app.config.update(
        SECRET_KEY="cluster-test-secret",
        SESSION_COOKIE_NAME="siteforge_session",
        SESSION_COOKIE_SECURE=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timeout,
    )
    app.session_interface = RedisSessionInterface(
        redis_client=redis_client,
        prefix=prefix,
        timeout=timeout,
    )

    @app.get("/set")
    def set_value():
        session["user_id"] = "shared-user"
        session["language"] = "de"
        session.permanent = True
        return "saved"

    @app.get("/read")
    def read_value():
        return session.get("user_id", "anonymous")

    @app.get("/clear")
    def clear_value():
        session.clear()
        return "cleared"

    return app


def session_id_from(response):
    cookie = SimpleCookie()
    cookie.load(response.headers["Set-Cookie"])
    return cookie["siteforge_session"].value


@requires_lua
def test_rate_limit_is_shared_across_independent_nodes(redis_server):
    namespace = f"cluster-proof:{uuid.uuid4().hex}"
    limiter_a = create_limiter(redis_server, namespace, max_requests=2)
    limiter_b = create_limiter(redis_server, namespace, max_requests=2)

    assert limiter_a.is_rate_limited("shared-ip") is False
    assert limiter_b.is_rate_limited("shared-ip") is False
    assert limiter_a.is_rate_limited("shared-ip") is True


@requires_lua
def test_concurrent_nodes_cannot_exceed_shared_rate_limit(redis_server):
    namespace = f"cluster-race:{uuid.uuid4().hex}"
    limit = 7
    limiters = [
        create_limiter(redis_server, namespace, max_requests=limit)
        for _ in range(20)
    ]

    def request(index):
        return limiters[index % len(limiters)].is_rate_limited("contended-client")

    with ThreadPoolExecutor(max_workers=len(limiters)) as executor:
        results = list(executor.map(request, range(40)))

    assert results.count(False) == limit
    assert results.count(True) == 40 - limit


@requires_lua
def test_rate_limit_window_expires(redis_server):
    namespace = f"cluster-window:{uuid.uuid4().hex}"
    limiter = create_limiter(
        redis_server,
        namespace,
        max_requests=1,
        window_seconds=1,
    )

    assert limiter.is_rate_limited("client") is False
    assert limiter.is_rate_limited("client") is True
    time.sleep(1.1)
    assert limiter.is_rate_limited("client") is False


@requires_lua
def test_failed_login_attempts_are_shared_and_atomic(redis_server):
    namespace = f"cluster-lockout:{uuid.uuid4().hex}"
    limiter_a = create_limiter(redis_server, namespace)
    limiter_b = create_limiter(redis_server, namespace)

    def failed_login(index):
        limiter = limiter_a if index % 2 else limiter_b
        limiter.record_failed_login(
            "alice",
            max_attempts=5,
            lockout_duration=30,
        )

    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(failed_login, range(24)))

    locked, message = limiter_b.check_login_attempt("alice")
    assert locked is True
    assert "locked" in message.lower()
    payload = limiter_a._decode_redis_mapping(
        limiter_a._redis.hgetall(limiter_a._lockout_key("alice"))
    )
    assert int(payload["attempts"]) == 5


@requires_lua
def test_expired_lockout_is_removed_safely(redis_server):
    namespace = f"cluster-lockout-expiry:{uuid.uuid4().hex}"
    limiter = create_limiter(redis_server, namespace)

    limiter.record_failed_login("alice", max_attempts=1, lockout_duration=1)
    assert limiter.check_login_attempt("alice")[0] is True
    time.sleep(1.1)

    assert limiter.check_login_attempt("alice") == (False, None)
    assert limiter._redis.exists(limiter._lockout_key("alice")) == 0


def test_redis_rate_limiter_fails_closed_when_backend_is_down(monkeypatch, tmp_path):
    class BrokenRedis:
        def ping(self):
            raise redis.ConnectionError("redis is down")

    monkeypatch.setattr(redis.Redis, "from_url", lambda *args, **kwargs: BrokenRedis())

    with pytest.raises(RuntimeError, match="Redis is required"):
        RateLimiter(
            str(tmp_path),
            redis_url="redis://unavailable/0",
            load_balancing_enabled=True,
        )


def test_redis_rate_check_does_not_allow_when_backend_fails(redis_server):
    limiter = create_limiter(redis_server, f"cluster-outage:{uuid.uuid4().hex}")

    def fail_eval(*args, **kwargs):
        raise redis.ConnectionError("redis is down")

    limiter._redis.eval = fail_eval
    with pytest.raises(redis.ConnectionError):
        limiter.is_rate_limited("client")


def test_sessions_round_trip_across_independent_nodes(redis_server):
    prefix = f"cluster-sessions:{uuid.uuid4().hex}:"
    app_a = create_session_app(
        fakeredis.FakeRedis(server=redis_server, decode_responses=True),
        prefix,
    )
    app_b = create_session_app(
        fakeredis.FakeRedis(server=redis_server, decode_responses=True),
        prefix,
    )

    response = app_a.test_client().get("/set")
    session_id = session_id_from(response)
    assert response.headers["Set-Cookie"].lower().find("httponly") >= 0

    client_b = app_b.test_client()
    client_b.set_cookie("siteforge_session", session_id)
    assert client_b.get("/read").get_data(as_text=True) == "shared-user"


def test_logout_removes_shared_session_and_cookie(redis_server):
    prefix = f"cluster-logout:{uuid.uuid4().hex}:"
    client = create_session_app(
        fakeredis.FakeRedis(server=redis_server, decode_responses=True),
        prefix,
    ).test_client()

    session_id = session_id_from(client.get("/set"))
    response = client.get("/clear")

    assert "Max-Age=0" in response.headers["Set-Cookie"]
    assert fakeredis.FakeRedis(server=redis_server).exists(f"{prefix}{session_id}") == 0


def test_expired_or_corrupt_session_is_not_restored(redis_server):
    prefix = f"cluster-invalid-session:{uuid.uuid4().hex}:"
    redis_client = fakeredis.FakeRedis(server=redis_server, decode_responses=True)
    app = create_session_app(redis_client, prefix, timeout=1)
    response = app.test_client().get("/set")
    session_id = session_id_from(response)
    time.sleep(1.1)

    with app.test_request_context(
        "/read",
        headers={"Cookie": f"siteforge_session={session_id}"},
    ):
        recovered = app.session_interface.open_session(app, request)
        assert recovered.get("user_id") is None
        assert recovered.sid != session_id

    corrupt_id = "a" * 24
    redis_client.set(f"{prefix}{corrupt_id}", "not-json")
    with app.test_request_context(
        "/read",
        headers={"Cookie": f"siteforge_session={corrupt_id}"},
    ):
        recovered = app.session_interface.open_session(app, request)
        assert recovered.get("user_id") is None
        assert recovered.sid != corrupt_id
    assert redis_client.exists(f"{prefix}{corrupt_id}") == 0


def test_permanent_session_expiry_refreshes_on_access(redis_server):
    prefix = f"cluster-session-refresh:{uuid.uuid4().hex}:"
    redis_client = fakeredis.FakeRedis(server=redis_server, decode_responses=True)
    app = create_session_app(redis_client, prefix, timeout=5)
    client = app.test_client()

    session_id = session_id_from(client.get("/set"))
    time.sleep(2.1)
    remaining_before_access = redis_client.ttl(f"{prefix}{session_id}")

    assert client.get("/read").get_data(as_text=True) == "shared-user"
    assert redis_client.ttl(f"{prefix}{session_id}") > remaining_before_access


def test_session_backend_errors_are_not_silently_downgraded():
    class BrokenRedis:
        def get(self, key):
            raise redis.ConnectionError("redis is down")

    app = create_session_app(BrokenRedis())
    with pytest.raises(redis.ConnectionError):
        with app.test_request_context(
            "/read",
            headers={"Cookie": "siteforge_session=" + "a" * 24},
        ):
            app.session_interface.open_session(app, request)
