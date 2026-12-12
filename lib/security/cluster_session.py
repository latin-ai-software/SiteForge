"""Redis-backed sessions shared by multiple application instances."""

import logging
import re
import secrets
import time

from flask.sessions import SessionInterface, SessionMixin, TaggedJSONSerializer
from werkzeug.datastructures import CallbackDict


logger = logging.getLogger(__name__)
_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{20,128}$")


class RedisSession(CallbackDict, SessionMixin):
    def __init__(self, initial=None, sid=None, new=False):
        def on_update(_session):
            self.modified = True

        super().__init__(initial, on_update)
        self.sid = sid
        self.new = new
        self.modified = False
        self.accessed = False


class RedisSessionInterface(SessionInterface):
    """Store opaque session IDs in cookies and session data in Redis."""

    session_class = RedisSession

    def __init__(self, redis_client=None, prefix="session:", **kwargs):
        self.redis_client = redis_client
        self.prefix = prefix
        self.timeout = int(kwargs.get("timeout", 3600))
        self.serializer = TaggedJSONSerializer()

    def _new_session(self, initial=None):
        return self.session_class(initial, sid=secrets.token_urlsafe(32), new=True)

    def open_session(self, app, request):
        if self.redis_client is None:
            return self._new_session()

        session_id = request.cookies.get(self.get_cookie_name(app))
        if not session_id or not _SESSION_ID_PATTERN.fullmatch(session_id):
            return self._new_session()

        data = self.redis_client.get(f"{self.prefix}{session_id}")
        if data is None:
            return self._new_session()

        try:
            session_data = self.serializer.loads(data)
        except (TypeError, ValueError):
            logger.warning("Discarding malformed Redis session %s", session_id)
            self.redis_client.delete(f"{self.prefix}{session_id}")
            return self._new_session()

        if not isinstance(session_data, dict):
            logger.warning("Discarding non-object Redis session %s", session_id)
            self.redis_client.delete(f"{self.prefix}{session_id}")
            return self._new_session()

        session = self.session_class(session_data, sid=session_id)
        session.accessed = True
        return session

    def save_session(self, app, session, response):
        if self.redis_client is None or session is None:
            return

        cookie_name = self.get_cookie_name(app)
        cookie_domain = self.get_cookie_domain(app)
        cookie_path = self.get_cookie_path(app)

        if not session:
            if not session.new:
                self.redis_client.delete(f"{self.prefix}{session.sid}")
                response.delete_cookie(
                    cookie_name,
                    domain=cookie_domain,
                    path=cookie_path,
                    secure=self.get_cookie_secure(app),
                    httponly=self.get_cookie_httponly(app),
                    samesite=self.get_cookie_samesite(app),
                )
            return

        if session.accessed:
            response.vary.add("Cookie")

        if not session.modified and not session.new and not self.should_set_cookie(app, session):
            return

        expires = self.get_expiration_time(app, session)
        if expires is None:
            timeout = self.timeout
        else:
            timeout = max(1, int(expires.timestamp() - time.time()))

        self.redis_client.setex(
            f"{self.prefix}{session.sid}",
            timeout,
            self.serializer.dumps(dict(session)),
        )
        response.set_cookie(
            cookie_name,
            session.sid,
            expires=expires,
            httponly=self.get_cookie_httponly(app),
            secure=self.get_cookie_secure(app),
            samesite=self.get_cookie_samesite(app),
            domain=cookie_domain,
            path=cookie_path,
        )
