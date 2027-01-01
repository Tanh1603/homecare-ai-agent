"""Supabase access-token verification and customer scope derivation."""

import asyncio
import hmac
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from jwt import PyJWK

_ALLOWED_ALGORITHMS = frozenset({"ES256", "RS256"})
_BLOCKED_STATUSES = frozenset({"SUSPENDED", "BANNED", "DISABLED", "INACTIVE"})
_MAX_JWKS_BYTES = 1_000_000


class AuthenticationError(Exception):
    """The supplied bearer token cannot establish a verified identity."""


class AuthorizationError(Exception):
    """The verified identity lacks customer access to the AI conversation API."""


@dataclass(frozen=True)
class AuthenticatedActor:
    """Verified actor and request-local token for downstream Gateway forwarding."""

    subject: str
    roles: frozenset[str]
    permissions: frozenset[str]
    access_token: str = field(repr=False)
    email: str | None = None
    phone: str | None = None


class SupabaseJwtVerifier:
    """Verify Supabase JWTs against configured claims and cached public keys."""

    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        jwks_url: str,
        client: httpx.AsyncClient,
        cache_seconds: float = 300,
        force_refresh_cooldown_seconds: float = 30,
    ) -> None:
        if not issuer.strip() or not audience.strip() or not jwks_url.strip():
            raise ValueError("JWT issuer, audience, and JWKS URL are required")
        if cache_seconds <= 0 or force_refresh_cooldown_seconds < 0:
            raise ValueError("JWKS cache durations must be non-negative")
        self._issuer = issuer
        self._audience = audience
        self._jwks_url = jwks_url
        self._client = client
        self._cache_seconds = cache_seconds
        self._force_refresh_cooldown = force_refresh_cooldown_seconds
        self._keys: dict[str, PyJWK] = {}
        self._expires_at = 0.0
        self._last_forced_refresh = float("-inf")
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> AuthenticatedActor:
        if not token or len(token) > 16_384:
            raise AuthenticationError("invalid bearer token")
        try:
            header = jwt.get_unverified_header(token)
            algorithm = header.get("alg")
            key_id = header.get("kid")
            if algorithm not in _ALLOWED_ALGORITHMS or not isinstance(key_id, str):
                raise AuthenticationError("unsupported bearer token header")
            key = await self._key_for(key_id, algorithm)
            claims = jwt.decode(
                token,
                key=key.key,
                algorithms=[algorithm],
                issuer=self._issuer,
                audience=self._audience,
                leeway=60,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
            if float(claims["exp"]) <= time.time():
                raise AuthenticationError("invalid bearer token")
        except AuthenticationError:
            raise
        except (jwt.PyJWTError, httpx.HTTPError, ValueError, TypeError) as exc:
            raise AuthenticationError("invalid bearer token") from exc

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise AuthenticationError("invalid bearer subject")

        metadata = claims.get("app_metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        status_claims = (claims.get("user_status"), metadata.get("user_status"))
        if any(
            isinstance(value, str) and value.strip().upper() in _BLOCKED_STATUSES
            for value in status_claims
        ):
            raise AuthorizationError("customer account is unavailable")

        roles = _claim_strings(claims.get("user_roles"))
        roles.update(_claim_strings(claims.get("roles")))
        roles.update(_claim_strings(metadata.get("user_roles")))
        roles.update(_claim_strings(metadata.get("roles")))
        roles = {role.removeprefix("ROLE_").upper() for role in roles}
        if "CUSTOMER" not in roles:
            raise AuthorizationError("customer role is required")

        permissions = _claim_strings(claims.get("permissions"))
        permissions.update(_claim_strings(metadata.get("permissions")))
        user_meta = claims.get("user_metadata")
        user_meta = user_meta if isinstance(user_meta, dict) else {}
        raw_email = claims.get("email") or user_meta.get("email")
        raw_phone = claims.get("phone") or user_meta.get("phone")
        actor_email = (
            raw_email.strip().lower()
            if isinstance(raw_email, str) and raw_email.strip()
            else None
        )
        actor_phone = (
            raw_phone.strip()
            if isinstance(raw_phone, str) and raw_phone.strip()
            else None
        )
        return AuthenticatedActor(
            subject=subject.strip(),
            roles=frozenset(roles),
            permissions=frozenset(permissions),
            access_token=token,
            email=actor_email,
            phone=actor_phone,
        )

    async def _key_for(self, key_id: str, algorithm: str) -> PyJWK:
        now = time.monotonic()
        cache_expired = now >= self._expires_at
        if cache_expired:
            await self._refresh_keys()
        key = self._keys.get(key_id)
        if key is None:
            # Refresh once for an unknown kid only outside the force-refresh cooldown.
            if (
                not cache_expired
                and (now - self._last_forced_refresh) >= self._force_refresh_cooldown
            ):
                await self._refresh_keys(force=True)
            key = self._keys.get(key_id)
        if key is None or key.algorithm_name != algorithm:
            raise AuthenticationError("signing key is unavailable")
        return key

    async def _refresh_keys(self, force: bool = False) -> None:
        async with self._lock:
            now = time.monotonic()
            if not force and now < self._expires_at:
                return
            if (
                force
                and (now - self._last_forced_refresh) < self._force_refresh_cooldown
            ):
                return
            if force:
                self._last_forced_refresh = now
            response = await self._client.get(
                self._jwks_url, headers={"Accept": "application/json"}
            )
            response.raise_for_status()
            if len(response.content) > _MAX_JWKS_BYTES:
                raise AuthenticationError("JWKS response is too large")
            body: Any = response.json()
            keys = body.get("keys") if isinstance(body, dict) else None
            if not isinstance(keys, list) or len(keys) > 100:
                raise AuthenticationError("invalid JWKS document")
            parsed: dict[str, PyJWK] = {}
            for value in keys:
                if not isinstance(value, dict):
                    continue
                key_id = value.get("kid")
                declared_algorithm = value.get("alg")
                if (
                    not isinstance(key_id, str)
                    or declared_algorithm not in _ALLOWED_ALGORITHMS
                    or value.get("use", "sig") != "sig"
                ):
                    continue
                try:
                    key = PyJWK.from_dict(value)
                except (jwt.PyJWTError, ValueError, TypeError):
                    continue
                if key.algorithm_name == declared_algorithm:
                    parsed[key_id] = key
            if not parsed:
                raise AuthenticationError("JWKS has no supported signing keys")
            self._keys = parsed
            self._expires_at = time.monotonic() + self._cache_seconds


def verify_gateway_secret(supplied: str | None, expected: str | None) -> bool:
    """Constant-time check for X-Internal-Gateway-Secret; fails closed when unconfigured."""
    expected_clean = expected.strip() if expected else ""
    supplied_clean = supplied.strip() if supplied else ""
    if not expected_clean or not supplied_clean:
        return False
    return hmac.compare_digest(supplied_clean, expected_clean)


def _claim_strings(value: object) -> set[str]:
    values = value if isinstance(value, list) else [value]
    return {item.strip() for item in values if isinstance(item, str) and item.strip()}
