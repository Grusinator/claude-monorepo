"""Security headers on every response."""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

# Only our own scripts, styles and workers. Images also from the background map servers.


def build_csp(image_hosts: list[str] = ()) -> str:
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self'",
            "img-src " + " ".join(["'self'", "data:", *image_hosts]),
            "connect-src 'self'",
            "worker-src 'self'",
            "manifest-src 'self'",
            "font-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


def security_headers(image_hosts: list[str] = ()) -> dict[str, str]:
    return {
        "Strict-Transport-Security": "max-age=31536000",
        "Content-Security-Policy": build_csp(image_hosts),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "X-Frame-Options": "DENY",
        "Permissions-Policy": "geolocation=(self), camera=(self), microphone=(), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }


SECURITY_HEADERS = security_headers()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, image_hosts: list[str] = ()):
        super().__init__(app)
        self.headers = security_headers(image_hosts)

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        for name, value in self.headers.items():
            response.headers.setdefault(name, value)
        # Scripts and styles change with every update: the browser must ask each time
        # (a cheap 304 when unchanged), or phones keep running an old layout.
        path = request.url.path
        if path.startswith("/static/") or path in ("/sw.js", "/manifest.webmanifest"):
            response.headers["Cache-Control"] = "no-cache"
        return response
