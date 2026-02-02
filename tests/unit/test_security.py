"""Security module tests."""

from datetime import datetime, timedelta, timezone

import pytest

from moldy.core.exceptions import AuthenticationError
from moldy.core.security import (
    create_access_token,
    decode_token,
    get_password_hash,
    validate_token,
    verify_password,
)


def test_password_hashing():
    """Test password hashing and verification."""
    password = "mysecretpassword"
    hashed = get_password_hash(password)

    assert hashed != password
    assert verify_password(password, hashed) is True
    assert verify_password("wrongpassword", hashed) is False


def test_create_access_token():
    """Test JWT token creation."""
    token = create_access_token({"sub": "testuser"})
    assert isinstance(token, str)
    assert len(token) > 0


def test_decode_token():
    """Test JWT token decoding."""
    token = create_access_token({"sub": "testuser"})
    token_data = decode_token(token)

    assert token_data.sub == "testuser"
    assert token_data.type == "access"
    assert token_data.exp > datetime.now(timezone.utc)


def test_validate_token():
    """Test token validation."""
    token = create_access_token({"sub": "testuser"})
    token_data = validate_token(token)

    assert token_data.sub == "testuser"


def test_validate_expired_token():
    """Test that expired tokens are rejected."""
    # Create token that expired 1 hour ago
    token = create_access_token(
        {"sub": "testuser"},
        expires_delta=timedelta(hours=-1),
    )

    with pytest.raises(AuthenticationError, match="expired"):
        validate_token(token)


def test_decode_invalid_token():
    """Test that invalid tokens raise errors."""
    with pytest.raises(AuthenticationError):
        decode_token("invalid-token")


def test_token_with_custom_expiry():
    """Test token with custom expiration."""
    token = create_access_token(
        {"sub": "testuser"},
        expires_delta=timedelta(hours=2),
    )
    token_data = decode_token(token)

    expected_exp = datetime.now(timezone.utc) + timedelta(hours=2)
    assert abs((token_data.exp - expected_exp).total_seconds()) < 5
