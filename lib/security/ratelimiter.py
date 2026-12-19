"""
Rate limiting and DDOS protection module
"""
import json
import os
import time
import logging
from datetime import datetime, timedelta
from functools import wraps

import redis
from flask import abort, jsonify, request
from lib.data.sophia_db import load_json_document, save_json_document


class RateLimiter:
    """Distributed rate limiter with file fallback for single-node deployments."""

    _RATE_LIMIT_SCRIPT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local values = redis.call('LRANGE', KEYS[1], 0, -1)
local kept = {}

for _, value in ipairs(values) do
    local timestamp = tonumber(value)
    if timestamp and now - timestamp < window then
        table.insert(kept, value)
    end
end

redis.call('DEL', KEYS[1])
for _, value in ipairs(kept) do
    redis.call('RPUSH', KEYS[1], value)
end

if #kept >= max_requests then
    if #kept > 0 then
        redis.call('EXPIRE', KEYS[1], math.max(1, math.ceil(window)))
    end
    return 1
end

redis.call('RPUSH', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[1], math.max(1, math.ceil(window)))
return 0
"""
    _RECORD_FAILED_LOGIN_SCRIPT = """
local now = tonumber(ARGV[1])
local max_attempts = tonumber(ARGV[2])
local lockout_duration = tonumber(ARGV[3])
local attempts = tonumber(redis.call('HGET', KEYS[1], 'attempts')) or 0
local locked_until = tonumber(redis.call('HGET', KEYS[1], 'locked_until'))

if locked_until and now < locked_until then
    return attempts
end
if locked_until and now >= locked_until then
    attempts = 0
end

attempts = attempts + 1
if attempts >= max_attempts then
    locked_until = now + lockout_duration
else
    locked_until = ''
end

redis.call('HSET', KEYS[1], 'attempts', attempts, 'locked_until', locked_until)
redis.call('EXPIRE', KEYS[1], math.max(300, math.ceil(lockout_duration + 60)))
return attempts
"""
    _CHECK_LOCKOUT_SCRIPT = """
local locked_until = tonumber(redis.call('HGET', KEYS[1], 'locked_until'))
if not locked_until then
    return {0, 0}
end

local now = tonumber(ARGV[1])
if now < locked_until then
    return {1, math.max(0, math.floor(locked_until - now))}
end

redis.call('DEL', KEYS[1])
return {0, 0}
"""
    _DELETE_EXPIRED_LOCKOUT_SCRIPT = """
local locked_until = tonumber(redis.call('HGET', KEYS[1], 'locked_until'))
if locked_until and tonumber(ARGV[1]) >= locked_until then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

    @staticmethod
    def _decode_redis_value(value):
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)

    @staticmethod
    def _decode_redis_mapping(mapping):
        return {
            RateLimiter._decode_redis_value(key): RateLimiter._decode_redis_value(value)
            for key, value in mapping.items()
        }

    def __init__(
        self,
        base_path,
        max_requests=100,
        window_seconds=60,
        redis_url=None,
        load_balancing_enabled=False,
        namespace="siteforge",
        redis_client=None,
        limits_file=None,
        lockouts_file=None,
    ):
        self.base_path = base_path
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.redis_url = redis_url or os.environ.get("REDIS_URL") or os.environ.get("SITEFORGE_REDIS_URL") or "redis://localhost:6379/0"
        self.load_balancing_enabled = bool(load_balancing_enabled or str(os.environ.get("LOAD_BALANCING_ENABLED", "false")).lower() in {"1", "true", "yes", "on"})
        self.namespace = namespace
        self.limits_file = limits_file or os.path.join(base_path, "data", "rate_limits.json")
        self.lockouts_file = lockouts_file or os.path.join(base_path, "data", "lockouts.json")
        os.makedirs(os.path.dirname(self.limits_file), exist_ok=True)

        self._redis = redis_client
        if self.load_balancing_enabled and self._redis is None:
            self._redis = redis.Redis.from_url(self.redis_url, decode_responses=True)
            try:
                self._redis.ping()
            except Exception as exc:
                raise RuntimeError(
                    "Redis is required when load balancing is enabled. Set REDIS_URL to a reachable Redis instance or start Redis before enabling cluster mode."
                ) from exc

    def _rate_key(self, identifier):
        return f"{self.namespace}:rate:{identifier}"

    def _lockout_key(self, username):
        return f"{self.namespace}:lockout:{username}"

    def _load_limits(self):
        if self._redis is not None:
            data = {}
            for key in self._redis.scan_iter(match=f"{self.namespace}:rate:*"):
                key_name = self._decode_redis_value(key)
                values = [float(self._decode_redis_value(v)) for v in self._redis.lrange(key, 0, -1) if v]
                if values:
                    data[key_name.replace(f"{self.namespace}:rate:", "")] = values
            return data
        try:
            return load_json_document(self.limits_file, {})
        except (json.JSONDecodeError, RuntimeError):
            logging.getLogger(__name__).exception("Invalid rate limit JSON document")
            return {}

    def _save_limits(self, data):
        if self._redis is not None:
            for key_name, values in list(data.items()):
                redis_key = self._rate_key(key_name)
                if values:
                    pipeline = self._redis.pipeline()
                    pipeline.delete(redis_key)
                    if values:
                        pipeline.rpush(redis_key, *[str(v) for v in values])
                    pipeline.expire(redis_key, self.window_seconds)
                    pipeline.execute()
                else:
                    self._redis.delete(redis_key)
            existing_keys = set(self._decode_redis_value(key) for key in self._redis.scan_iter(match=f"{self.namespace}:rate:*"))
            for key in existing_keys:
                if key not in {self._rate_key(k) for k in data.keys()}:
                    self._redis.delete(key)
            return
        save_json_document(self.limits_file, data)

    def _load_lockouts(self):
        if self._redis is not None:
            data = {}
            for key in self._redis.scan_iter(match=f"{self.namespace}:lockout:*"):
                key_name = self._decode_redis_value(key)
                payload = self._decode_redis_mapping(self._redis.hgetall(key))
                if payload:
                    data[key_name.replace(f"{self.namespace}:lockout:", "")] = {
                        "attempts": int(payload.get("attempts", 0)),
                        "locked_until": float(payload["locked_until"]) if payload.get("locked_until") else None,
                    }
            return data
        try:
            return load_json_document(self.lockouts_file, {})
        except (json.JSONDecodeError, RuntimeError):
            logging.getLogger(__name__).exception("Invalid login lockout JSON document")
            return {}

    def _save_lockouts(self, data):
        if self._redis is not None:
            for username, payload in list(data.items()):
                redis_key = self._lockout_key(username)
                self._redis.delete(redis_key)
                if payload:
                    self._redis.hset(redis_key, mapping={
                        "attempts": str(payload.get("attempts", 0)),
                        "locked_until": str(payload.get("locked_until")) if payload.get("locked_until") is not None else "",
                    })
                    self._redis.expire(redis_key, max(300, int(self.window_seconds * 2)))
            existing_keys = set(self._decode_redis_value(key) for key in self._redis.scan_iter(match=f"{self.namespace}:lockout:*"))
            for key in existing_keys:
                if key not in {self._lockout_key(k) for k in data.keys()}:
                    self._redis.delete(key)
            return
        save_json_document(self.lockouts_file, data)

    def is_rate_limited(self, identifier):
        """Check if identifier has exceeded rate limit"""
        if self._redis is not None:
            key = self._rate_key(identifier)
            return bool(
                self._redis.eval(
                    self._RATE_LIMIT_SCRIPT,
                    1,
                    key,
                    time.time(),
                    self.window_seconds,
                    self.max_requests,
                )
            )

        limits = self._load_limits()
        now = time.time()

        if identifier not in limits:
            limits[identifier] = []

        limits[identifier] = [
            req_time for req_time in limits[identifier]
            if now - req_time < self.window_seconds
        ]

        is_limited = len(limits[identifier]) >= self.max_requests

        if not is_limited:
            limits[identifier].append(now)

        self._save_limits(limits)
        return is_limited

    def check_ip_limit(self, ip_address, max_requests=200, window_seconds=60):
        """Rate limit by IP address (DDOS protection)"""
        limiter = RateLimiter(self.base_path, max_requests=max_requests, window_seconds=window_seconds, redis_url=self.redis_url, load_balancing_enabled=self.load_balancing_enabled, namespace=self.namespace)
        return limiter.is_rate_limited(f"ip_{ip_address}")

    def check_endpoint_limit(self, endpoint, max_requests=100, window_seconds=60):
        """Rate limit by endpoint"""
        limiter = RateLimiter(self.base_path, max_requests=max_requests, window_seconds=window_seconds, redis_url=self.redis_url, load_balancing_enabled=self.load_balancing_enabled, namespace=self.namespace)
        return limiter.is_rate_limited(f"endpoint_{endpoint}")

    def check_login_attempt(self, username, max_attempts=5):
        """Track failed login attempts and lockout after N failures"""
        if self._redis is not None:
            locked, remaining = self._redis.eval(
                self._CHECK_LOCKOUT_SCRIPT,
                1,
                self._lockout_key(username),
                time.time(),
            )
            if int(locked):
                return True, f"Account locked for {remaining} more seconds"
            return False, None

        lockouts = self._load_lockouts()
        now = time.time()

        if username not in lockouts:
            lockouts[username] = {"attempts": 0, "locked_until": None}

        locked_until = lockouts[username].get("locked_until")
        if locked_until and now < locked_until:
            remaining = int(locked_until - now)
            return True, f"Account locked for {remaining} more seconds"

        if locked_until and now >= locked_until:
            lockouts[username] = {"attempts": 0, "locked_until": None}
            self._save_lockouts(lockouts)

        return False, None

    def record_failed_login(self, username, max_attempts=5, lockout_duration=300):
        """Record failed login and apply lockout after N attempts"""
        now = time.time()

        if self._redis is not None:
            self._redis.eval(
                self._RECORD_FAILED_LOGIN_SCRIPT,
                1,
                self._lockout_key(username),
                now,
                max_attempts,
                lockout_duration,
            )
            return

        lockouts = self._load_lockouts()

        if username not in lockouts:
            lockouts[username] = {"attempts": 0, "locked_until": None}

        locked_until = lockouts[username].get("locked_until")
        if locked_until and now < locked_until:
            return
        if locked_until and now >= locked_until:
            lockouts[username] = {"attempts": 0, "locked_until": None}

        if lockouts[username]["locked_until"] is not None and now >= lockouts[username]["locked_until"]:
            lockouts[username] = {"attempts": 0, "locked_until": None}

        lockouts[username]["attempts"] += 1

        if lockouts[username]["attempts"] >= max_attempts:
            lockouts[username]["locked_until"] = now + lockout_duration
        else:
            lockouts[username]["locked_until"] = None

        self._save_lockouts(lockouts)

    def reset_login_attempts(self, username):
        """Reset login attempts after successful login"""
        if self._redis is not None:
            self._redis.delete(self._lockout_key(username))
            return

        lockouts = self._load_lockouts()
        if username in lockouts:
            lockouts[username] = {"attempts": 0, "locked_until": None}
            self._save_lockouts(lockouts)

    def cleanup_old_data(self):
        """Clean up old tracking data (call periodically)"""
        if self._redis is not None:
            now = time.time()
            for key in self._redis.scan_iter(match=f"{self.namespace}:rate:*"):
                values = [float(self._decode_redis_value(v)) for v in self._redis.lrange(key, 0, -1) if v]
                values = [value for value in values if now - value < 86400]
                if values:
                    self._redis.delete(key)
                    self._redis.rpush(key, *[str(v) for v in values])
                    self._redis.expire(key, 86400)
                else:
                    self._redis.delete(key)
            for key in self._redis.scan_iter(match=f"{self.namespace}:lockout:*"):
                self._redis.eval(self._DELETE_EXPIRED_LOCKOUT_SCRIPT, 1, key, now)
            return

        limits = self._load_limits()
        lockouts = self._load_lockouts()
        now = time.time()

        for key in list(limits.keys()):
            limits[key] = [
                req_time for req_time in limits[key]
                if now - req_time < 86400
            ]
            if not limits[key]:
                del limits[key]

        for key in list(lockouts.keys()):
            locked_until = lockouts[key].get("locked_until")
            if locked_until and now >= locked_until:
                del lockouts[key]

        self._save_limits(limits)
        self._save_lockouts(lockouts)


def rate_limit(max_requests=100, window_seconds=60, key_func=None):
    """Decorator for rate limiting endpoints"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            from flask import current_app

            if key_func:
                identifier = key_func()
            else:
                identifier = request.remote_addr

            base_path = current_app.root_path
            limiter = RateLimiter(
                base_path,
                max_requests=max_requests,
                window_seconds=window_seconds,
                redis_url=current_app.config.get("REDIS_URL"),
                load_balancing_enabled=current_app.config.get("LOAD_BALANCING_ENABLED", False),
                namespace=current_app.config.get("LOAD_BALANCING_NAMESPACE", "siteforge"),
            )

            if limiter.is_rate_limited(identifier):
                abort(429)

            return f(*args, **kwargs)

        return decorated_function
    return decorator
