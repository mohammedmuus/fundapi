"""Extra security headers that Django does not set by itself."""


class SecurityHeadersMiddleware:
    """Add browser hardening headers to every response.

    Permissions-Policy turns off browser features the site never uses.
    Cross-Origin-Resource-Policy stops other sites from embedding our responses.
    Cache-Control: no-store keeps signed-in API responses (client money data) out of
    browser and proxy caches.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        user = getattr(request, "user", None)
        if request.path.startswith("/api/") and user is not None and user.is_authenticated:
            response["Cache-Control"] = "no-store"
        return response
