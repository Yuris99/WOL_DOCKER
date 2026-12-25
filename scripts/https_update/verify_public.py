"""Read-only HTTPS checks replacing the password-only November public check."""
import argparse
from http.client import HTTPSConnection
from http.cookies import SimpleCookie


DOMAIN = "wol.yuris.io"
COOKIES = {
    "google": ("__Host-wol-csrf", "__Host-wol-session"),
    "4dae536": ("csrftoken", "sessionid"),
}


def check_login(target, status, headers, body):
    csrf, _ = COOKIES[target]
    cookies = SimpleCookie()
    for value in headers:
        cookies.load(value)
    item = cookies.get(csrf)
    if (status != 200 or not item or not item.value or not item["secure"]
            or item["path"] != "/" or item["domain"]):
        raise RuntimeError("Missing or invalid secure CSRF cookie: " + csrf)
    form = b'action="/login/google/"' if target == "google" else b'name="password"'
    if form not in body or b'name="csrfmiddlewaretoken"' not in body:
        raise RuntimeError("Expected login form is not available")
    if target == "4dae536" and b'action="/login/google/"' in body:
        raise RuntimeError("Unexpected Google form on rollback")


def check_http(target, connection, headers=None):
    # No login submissions, redirects, credentials or cookies in diagnostics.
    try:
        connection.request("GET", "/login/", headers=headers or {})
        page = connection.getresponse()
        check_login(target, page.status, page.headers.get_all("Set-Cookie", []), page.read())
        connection.request("GET", "/api/state/", headers=headers or {})
        state = connection.getresponse()
        if state.status != 401:
            raise RuntimeError("Anonymous API must return 401")
        state.read()
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=COOKIES)
    args = parser.parse_args()
    check_http(args.target, HTTPSConnection(DOMAIN, timeout=8))
    print("Public login, secure CSRF cookie and anonymous API: OK")
