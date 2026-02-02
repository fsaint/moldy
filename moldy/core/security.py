"""Security utilities - JWT, password hashing, authentication."""

from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from moldy.core.config import settings
from moldy.core.exceptions import AuthenticationError

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class TokenData(BaseModel):
    """JWT token payload data."""

    sub: str
    exp: datetime
    type: str = "access"


class Token(BaseModel):
    """Token response model."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash a password."""
    return pwd_context.hash(password)


def create_access_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def decode_token(token: str) -> TokenData:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        sub: str | None = payload.get("sub")
        exp: datetime | None = payload.get("exp")
        token_type: str = payload.get("type", "access")

        if sub is None or exp is None:
            raise AuthenticationError("Invalid token payload")

        # Convert exp to datetime if it's a timestamp
        if isinstance(exp, int | float):
            exp = datetime.fromtimestamp(exp, tz=timezone.utc)

        return TokenData(sub=sub, exp=exp, type=token_type)
    except JWTError as e:
        raise AuthenticationError(f"Could not validate token: {e}")


def validate_token(token: str) -> TokenData:
    """Validate token and check expiration."""
    token_data = decode_token(token)

    if token_data.exp < datetime.now(timezone.utc):
        raise AuthenticationError("Token has expired")

    return token_data


# Default admin credentials for development
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD_HASH = get_password_hash("admin")  # Change in production!


def authenticate_user(username: str, password: str) -> str | None:
    """Authenticate a user and return their username if valid.

    In MVP, we use a simple hardcoded admin user.
    In production, this would check against the database.
    """
    if username == DEFAULT_ADMIN_USERNAME:
        if verify_password(password, DEFAULT_ADMIN_PASSWORD_HASH):
            return username
    return None
