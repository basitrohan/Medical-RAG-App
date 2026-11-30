"""Input validation for signup. Pure functions, no heavy imports."""
import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
# one address only: no spaces, commas, semicolons, angle brackets or newlines
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
PASSWORD_MIN = 8
PASSWORD_MAX = 128


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def validate_signup(username: str, email: str, password: str) -> tuple[str, str]:
    """Returns (normalized_username, normalized_email) or raises ValueError with a user-friendly message."""
    username = normalize_username(username)
    email = normalize_email(email)
    if not USERNAME_RE.match(username):
        raise ValueError("Username must be 3-32 characters: letters, numbers, dot, dash or underscore.")
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address.")
    if not isinstance(password, str) or not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
        raise ValueError(f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters.")
    return username, email
