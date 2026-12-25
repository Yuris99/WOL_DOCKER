"""Server-side Google authorization code flow with a database-backed, single-use challenge."""
import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from functools import partial
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.views import LoginView
from django.contrib.sessions.models import Session
from django.http import HttpResponseForbidden, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.id_token import verify_oauth2_token

from .auth import (GOOGLE_ORIGIN, LOGIN_PROOF, google_enabled, google_proof, is_owner,
                   owner_id, password_enabled, proof_allowed)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FLOW = "wol_google_flow"
FLOW_TTL = timedelta(minutes=5)
SESSION_TTL = timedelta(hours=8)


def destination(request):
    # Only two landing pages, never redirect to a URL from the callback.
    target = request.POST.get("next", request.GET.get("next"))
    return "/admin/" if target == "/admin/" or request.path == "/admin/login/" else "/"


def finish(request, user, proof, target):
    request.session.flush()
    login(request, user, backend="wol_app.auth.OperatorBackend")
    request.session[LOGIN_PROOF] = proof
    request.session.set_expiry(SESSION_TTL)
    return HttpResponseRedirect(target if user.is_staff else "/")


class OwnerLoginView(LoginView):
    http_method_names = ["get", "post", "head", "options"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(google_enabled=google_enabled(self.request),
                       password_enabled=password_enabled(self.request), next=destination(self.request))
        return context

    def post(self, request, *args, **kwargs):
        if not password_enabled(request):
            return HttpResponseForbidden()
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        user = form.get_user()
        if not is_owner(user):
            return HttpResponseForbidden()
        return finish(self.request, user, "password", destination(self.request))


def redirect_uri():
    return GOOGLE_ORIGIN + reverse("google_callback")


@never_cache
@require_POST
def google_start(request):
    if not google_enabled(request):
        return HttpResponseForbidden()
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    request.session.flush()
    request.session[FLOW] = {"state": state, "nonce": nonce, "verifier": verifier,
                             "target": destination(request), "owner": owner_id(),
                             "client": settings.WOL_GOOGLE_CLIENT_ID}
    request.session.set_expiry(FLOW_TTL)
    return HttpResponseRedirect(AUTHORIZE_URL + "?" + urlencode({
        "client_id": settings.WOL_GOOGLE_CLIENT_ID, "redirect_uri": redirect_uri(),
        "response_type": "code", "scope": "openid email", "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    }))


@sensitive_variables()
def exchange(code, verifier):
    client_id = settings.WOL_GOOGLE_CLIENT_ID
    with requests.Session() as http:
        http.trust_env = False
        response = http.post(TOKEN_URL, data={
            "grant_type": "authorization_code", "code": code, "client_id": client_id,
            "client_secret": settings.WOL_GOOGLE_CLIENT_SECRET, "redirect_uri": redirect_uri(),
            "code_verifier": verifier,
        }, timeout=(3, 6), allow_redirects=False)
        if response.status_code != 200:
            raise ValueError("Token exchange failed")
        token = response.json()["id_token"]
        if not isinstance(token, str) or not token:
            raise ValueError("Missing ID token")
        fetch = partial(Request(session=http), timeout=(3, 6), allow_redirects=False)
        return verify_oauth2_token(token, fetch, audience=client_id, clock_skew_in_seconds=10)


def denied():
    return HttpResponseForbidden('로그인할 수 없습니다. <a href="/login/">다시 로그인</a>')


@never_cache
@require_GET
@sensitive_variables()
def google_callback(request):
    response = complete_google_login(request)
    response["Referrer-Policy"] = "no-referrer"
    return response


@sensitive_variables()
def complete_google_login(request):
    flow = request.session.get(FLOW)
    query = request.GET
    if (not google_enabled(request) or not flow or flow["client"] != settings.WOL_GOOGLE_CLIENT_ID
            or flow["owner"] != owner_id() or len(query.getlist("state")) != 1
            or not hmac.compare_digest(query["state"].encode(), flow["state"].encode())):
        return denied()
    # Only one concurrent callback can delete this unexpired anonymous session.
    consumed, _ = Session.objects.filter(session_key=request.session.session_key,
                                         expire_date__gt=timezone.now()).delete()
    request.session.flush()
    if not consumed or "error" in query or len(query.getlist("code")) != 1 or not query["code"]:
        return denied()
    try:
        claims = exchange(query["code"], flow["verifier"])
    except (requests.RequestException, GoogleAuthError, ValueError, KeyError, TypeError, AttributeError):
        return denied()
    if (not isinstance(claims, dict) or claims.get("nonce") != flow["nonce"]
            or claims.get("azp", flow["client"]) != flow["client"]
            or claims.get("email_verified") is not True):
        return denied()
    proof = google_proof(claims.get("email"), claims.get("sub"))
    if not proof_allowed(request, proof):
        return denied()
    user = get_user_model().objects.filter(pk=owner_id()).first()
    if user is None or not is_owner(user):
        return denied()
    return finish(request, user, proof, flow["target"])
