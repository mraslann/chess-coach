"""Defense-in-depth HTTP middleware for `/api/*` authentication and CSRF Origin checks."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.auth.rate_limit import extract_effective_origin, normalize_origin
from app.auth.session import verify_multiuser_session_token, verify_session_token

_PUBLIC_API_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("/api/health", "GET"),
        ("/api/health", "HEAD"),
        ("/api/auth/status", "GET"),
        ("/api/auth/login", "POST"),
        ("/api/auth/logout", "POST"),
        ("/api/auth/request-invite", "POST"),
        ("/api/auth/accept-invite", "POST"),
        ("/api/auth/forgot-password", "POST"),
        ("/api/auth/reset-password", "POST"),
    }
)


def _is_public_api_route(path: str, method: str) -> bool:
    if (path, method) in _PUBLIC_API_ROUTES:
        return True
    return method == "GET" and path.startswith("/api/auth/invite/") and len(path) > len(
        "/api/auth/invite/"
    )

_STATE_CHANGING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def _is_csrf_origin_valid(request: Request) -> bool:
    settings = request.app.state.settings
    trusted_proxies = request.app.state.trusted_proxies

    allowed: set[str] = set()
    effective = extract_effective_origin(request, trusted_proxies)
    if effective:
        allowed.add(effective)
    for raw_origin in (*settings.cors_origin_list(), *settings.auth_allowed_origin_list()):
        normalized = normalize_origin(raw_origin)
        if normalized:
            allowed.add(normalized)

    origin = request.headers.get("origin")
    if origin is not None:
        normalized_origin = normalize_origin(origin)
        return normalized_origin is not None and normalized_origin in allowed

    referer = request.headers.get("referer")
    if referer is not None:
        normalized_referer = normalize_origin(referer)
        return normalized_referer is not None and normalized_referer in allowed

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    return sec_fetch_site == "same-origin"


class AuthMiddleware(BaseHTTPMiddleware):
    """Enforce CSRF Origin validation and cookie session auth on `/api/*` in password mode.

    Must be registered BEFORE CORSMiddleware in `create_app()` so Starlette's LIFO
    stack places CORSMiddleware outermost (handling preflight OPTIONS cleanly).
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        settings = request.app.state.settings
        if settings.auth_mode == "local":
            return await call_next(request)

        path = request.url.path
        if not _is_api_path(path):
            return await call_next(request)

        method = request.method.upper()

        # 1. Verify session cookie (populates request.state for both protected & public routes)
        cookie_token = request.cookies.get(settings.auth_cookie_name)
        request.state.auth_user_slug = None
        request.state.auth_user_id = None
        request.state.auth_session_version = None
        request.state.authenticated = False

        if settings.auth_mode == "password":
            if cookie_token and settings.auth_session_secret and settings.auth_password_hash:
                payload = verify_session_token(
                    cookie_token,
                    secret=settings.auth_session_secret.strip(),
                    password_hash=settings.auth_password_hash.strip(),
                )
                if payload is not None:
                    request.state.auth_user_slug = payload.subject
                    request.state.authenticated = True
        elif (
            settings.auth_mode == "multiuser"
            and cookie_token
            and settings.auth_session_secret
        ):
                mu_payload = verify_multiuser_session_token(
                    cookie_token,
                    secret=settings.auth_session_secret.strip(),
                )
                if mu_payload is not None:
                    request.state.auth_user_id = mu_payload.user_id
                    request.state.auth_session_version = mu_payload.session_version
                    request.state.authenticated = True

        # 2. CSRF Origin/Referer/Sec-Fetch-Site defense on all state-changing API requests
        if method in _STATE_CHANGING_METHODS and not _is_csrf_origin_valid(request):
            return JSONResponse(
                status_code=403,
                content={
                    "detail": {
                        "code": "csrf_origin_rejected",
                        "message": "Request origin is not allowed.",
                    }
                },
                headers={"Cache-Control": "no-store"},
            )

        # 3. Allowlist check — every other /api/* route fails closed with 401
        if not _is_public_api_route(path, method) and not request.state.authenticated:
            return JSONResponse(
                status_code=401,
                content={
                    "detail": {
                        "code": "auth_required",
                        "message": "Sign in to access Chess Study Room.",
                    }
                },
                headers={"Cache-Control": "no-store"},
            )

        return await call_next(request)
