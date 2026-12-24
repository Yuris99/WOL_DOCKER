"""Only the configured owner may use a browser. Agent credentials are independent."""
import hashlib

from django.conf import settings
from django.contrib.auth import SESSION_KEY, logout
from django.contrib.auth.backends import ModelBackend
from django.http import HttpResponseForbidden
from django.utils.deprecation import MiddlewareMixin


GOOGLE_ORIGIN = "https://wol.yuris.io"
LOGIN_PROOF = "wol_login"
AGENT_VIEWS = {"agent_claim", "agent_heartbeat", "agent_complete"}


def is_guest(user):
    return user.get_username().strip().casefold() == "guest"


def owner_id():
    value = settings.WOL_OWNER_ID
    if value.isascii() and value.isdecimal() and len(value) <= 19 and 0 < int(value) < 2**63:
        return int(value)
    return None


def is_owner(user):
    return user.is_active and not is_guest(user) and user.pk is not None and user.pk == owner_id()


def password_enabled(request):
    if not settings.WOL_PASSWORD_LOGIN or not owner_id() or request is None:
        return False
    if settings.SESSION_COOKIE_SECURE:
        return request.is_secure()
    # Local preview, development or the isolated NAS Unix socket.
    return (request.META.get("REMOTE_ADDR") in {"127.0.0.1", "::1", "localhost"}
            and request.get_host().split(":")[0] in {"localhost", "127.0.0.1"})


def google_enabled(request):
    return bool(owner_id() and settings.WOL_GOOGLE_CLIENT_ID and settings.WOL_GOOGLE_CLIENT_SECRET
                and isinstance(settings.WOL_GOOGLE_ALLOWED_ACCOUNTS, dict)
                and settings.WOL_GOOGLE_ALLOWED_ACCOUNTS and settings.SESSION_COOKIE_SECURE
                and not settings.DEBUG and request.is_secure()
                and f"https://{request.get_host()}" == GOOGLE_ORIGIN)


def google_proof(email, subject):
    if not (isinstance(email, str) and email.isascii() and email.count("@") == 1
            and all(email.split("@")) and isinstance(subject, str) and subject.isascii()
            and 0 < len(subject) <= 255 and not any(c.isspace() for c in email + subject)):
        return None
    # Bind each verified address to a stable Google account. Never store tokens in a session.
    data = f"{settings.WOL_GOOGLE_CLIENT_ID}\n{email.lower()}\n{subject}"
    return hashlib.sha256(data.encode()).hexdigest()


def proof_allowed(request, proof):
    if proof == "password":
        return password_enabled(request)
    return bool(proof and google_enabled(request) and any(
        proof == google_proof(email, subject)
        for email, subject in settings.WOL_GOOGLE_ALLOWED_ACCOUNTS.items()
    ))


class OperatorBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return is_owner(user)

    def authenticate(self, request, **credentials):
        if password_enabled(request):
            return super().authenticate(request, **credentials)

    async def aauthenticate(self, request, **credentials):
        if password_enabled(request):
            return await super().aauthenticate(request, **credentials)


class OperatorSessionMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.resolver_match.url_name in AGENT_VIEWS or SESSION_KEY not in request.session:
            return None
        # Also reject pre-cutover sessions and revoke sessions on a configuration change.
        if request.user.is_authenticated and not is_owner(request.user):
            logout(request)
            return HttpResponseForbidden()
        if not request.user.is_authenticated or not proof_allowed(request, request.session.get(LOGIN_PROOF)):
            logout(request)
