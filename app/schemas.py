from pydantic import BaseModel, Field, field_validator


class UsernamePayload(BaseModel):
    """Base request schema enforcing trimmed, bounded usernames."""

    username: str = Field(..., min_length=1, max_length=255, examples=["satria"])

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username cannot be empty or whitespace only")
        if len(cleaned) > 255:
            raise ValueError("Username cannot exceed 255 characters")
        return cleaned


class LoginRequest(UsernamePayload):
    """Request payload for user login."""

    password: str = Field(..., min_length=1, examples=["rahasia123"])


class RegisterRequest(UsernamePayload):
    """Request payload for manual registration with user-supplied password."""

    password: str = Field(..., min_length=6, examples=["rahasia123"])

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password cannot exceed 72 bytes")
        return value


class AutoRegisterRequest(UsernamePayload):
    """Request payload for registration with server-generated password."""


class UserInfo(BaseModel):
    """Public user representation returned after login."""

    id: int
    username: str


class LoginResponse(BaseModel):
    """Response payload for successful login."""

    message: str
    user: UserInfo


class RegisterResponse(BaseModel):
    """Response payload for successful manual registration."""

    message: str
    id: int
    username: str


class AutoRegisterResponse(BaseModel):
    """Response payload for registration with an auto-generated password."""

    message: str
    id: int
    username: str
    generated_password: str
