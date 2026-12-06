from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from homecare_ai.auth import (
    AuthenticationError,
    AuthorizationError,
    SupabaseJwtVerifier,
    verify_gateway_secret,
)

ISSUER = "https://project.supabase.co/auth/v1"
AUDIENCE = "authenticated"
KID = "local-test-key"


def _key_pair() -> tuple[ec.EllipticCurvePrivateKey, dict[str, Any]]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_jwk.update({"kid": KID, "alg": "ES256", "use": "sig"})
    return private_key, public_jwk


def _token(private_key: ec.EllipticCurvePrivateKey, **overrides: object) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "customer-123",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "app_metadata": {"roles": ["CUSTOMER"]},
    }
    claims.update(overrides)
    kid = str(claims.pop("kid", KID))
    return jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": kid})


@pytest_asyncio.fixture
async def verifier_fixture():
    private_key, jwk = _key_pair()

    async def serve_jwks(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "project.supabase.co"
        assert request.url.path == "/auth/v1/.well-known/jwks.json"
        return httpx.Response(200, json={"keys": [jwk]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(serve_jwks))
    verifier = SupabaseJwtVerifier(
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks_url="https://project.supabase.co/auth/v1/.well-known/jwks.json",
        client=client,
    )
    try:
        yield private_key, verifier
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_valid_supabase_token_derives_customer_from_signed_subject(
    verifier_fixture,
) -> None:
    private_key, verifier = verifier_fixture

    actor = await verifier.verify(_token(private_key))

    assert actor.subject == "customer-123"
    assert actor.roles == frozenset({"CUSTOMER"})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claims", "error"),
    [
        ({"iss": "https://attacker.test/auth/v1"}, AuthenticationError),
        ({"aud": "service_role"}, AuthenticationError),
        ({"exp": int(datetime.now(UTC).timestamp()) - 1}, AuthenticationError),
        ({"sub": ""}, AuthenticationError),
        ({"app_metadata": {"roles": ["PROVIDER"]}}, AuthorizationError),
        ({"user_status": "SUSPENDED"}, AuthorizationError),
        (
            {"app_metadata": {"user_status": "BANNED", "roles": ["CUSTOMER"]}},
            AuthorizationError,
        ),
    ],
)
async def test_rejects_invalid_or_unauthorized_customer_claims(
    verifier_fixture, claims: dict[str, object], error: type[Exception]
) -> None:
    private_key, verifier = verifier_fixture

    with pytest.raises(error):
        await verifier.verify(_token(private_key, **claims))


@pytest.mark.asyncio
async def test_rejects_bad_signature(verifier_fixture) -> None:
    _, verifier = verifier_fixture
    other_key = ec.generate_private_key(ec.SECP256R1())

    with pytest.raises(AuthenticationError):
        await verifier.verify(_token(other_key))


@pytest.mark.asyncio
async def test_jwks_outage_fails_closed() -> None:
    private_key, _ = _key_pair()

    async def unavailable(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(unavailable)) as client:
        verifier = SupabaseJwtVerifier(
            issuer=ISSUER,
            audience=AUDIENCE,
            jwks_url="https://project.supabase.co/auth/v1/.well-known/jwks.json",
            client=client,
        )
        with pytest.raises(AuthenticationError):
            await verifier.verify(_token(private_key))


@pytest.mark.asyncio
async def test_unknown_kid_does_not_spam_jwks_within_cooldown() -> None:
    private_key, jwk = _key_pair()
    calls = 0

    async def respond(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"keys": [jwk]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        verifier = SupabaseJwtVerifier(
            issuer=ISSUER,
            audience=AUDIENCE,
            jwks_url="https://project.supabase.co/auth/v1/.well-known/jwks.json",
            client=client,
            force_refresh_cooldown_seconds=30,
        )
        assert (await verifier.verify(_token(private_key))).subject == "customer-123"
        assert calls == 1

        for _ in range(3):
            with pytest.raises(AuthenticationError):
                await verifier.verify(_token(private_key, kid="unknown-kid"))
        assert calls == 2


def test_verify_gateway_secret_fails_closed_and_trims_whitespace() -> None:
    assert verify_gateway_secret("secret", None) is False
    assert verify_gateway_secret("secret", "   ") is False
    assert verify_gateway_secret(None, "secret") is False
    assert verify_gateway_secret(" wrong ", "secret") is False
    assert verify_gateway_secret(" secret\n", "secret") is True
