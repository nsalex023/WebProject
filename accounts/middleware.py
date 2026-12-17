from django.shortcuts import redirect
from django.urls import reverse
from django.utils.crypto import salted_hmac


def login_key(request, credentials):
    username = (credentials or {}).get("username") or request.POST.get("username", "")
    return salted_hmac("school-login", username.strip().casefold(), algorithm="sha256").hexdigest()


class TemporaryPasswordMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and request.user.must_change_password
            and request.path_info not in (reverse("password_change"), reverse("logout"))
        ):
            response = redirect("password_change")
            if request.headers.get("HX-Request") == "true":
                response.status_code = 200
                response["HX-Redirect"] = reverse("password_change")
            return response
        return self.get_response(request)


class BrowserPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response["Cache-Control"] = "private, no-store"
        return response


def proxy_ip(request):
    # Nginx заменяет заголовок фактическим адресом клиента.
    if request.META.get("REMOTE_ADDR") == "127.0.0.1":
        return request.META.get("HTTP_X_REAL_IP", "127.0.0.1")
    return request.META.get("REMOTE_ADDR")
