# services/auth.py - Authentication Service with JWT and Password Hashing
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, Tuple
from pathlib import Path
import hashlib
import secrets
import json

# JWT settings
JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", secrets.token_hex(32))
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.environ.get("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

DB_PATH = Path(__file__).parent.parent / "calls.db"

# Blacklisted tokens (in-memory, cleared on restart - for production use Redis)
_token_blacklist = set()


def _hash_password(password: str, salt: str = None) -> Tuple[str, str]:
    """
    Hash password using PBKDF2 with SHA-256.
    Returns (hashed_password, salt) tuple.
    """
    if salt is None:
        salt = secrets.token_hex(16)

    # Use PBKDF2 with SHA-256, 100000 iterations
    password_hash = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt.encode('utf-8'),
        100000
    ).hex()

    return f"{salt}${password_hash}", salt


def _verify_password(password: str, stored_hash: str) -> bool:
    """
    Verify password against stored hash.
    Returns True if password matches.
    """
    try:
        salt, hash_value = stored_hash.split('$')
        new_hash, _ = _hash_password(password, salt)
        return new_hash == stored_hash
    except (ValueError, AttributeError):
        return False


def _create_token(payload: dict, expires_delta: timedelta) -> str:
    """
    Create a JWT-like token using HMAC-SHA256.
    Simple implementation without external JWT library.
    """
    import base64
    import hmac

    # Create header
    header = {"alg": "HS256", "typ": "JWT"}

    # Add expiration to payload
    expire = datetime.utcnow() + expires_delta
    payload["exp"] = expire.isoformat()
    payload["iat"] = datetime.utcnow().isoformat()
    payload["jti"] = secrets.token_hex(16)  # Token ID for blacklisting

    # Encode header and payload
    header_b64 = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip('=')
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip('=')

    # Create signature
    message = f"{header_b64}.{payload_b64}"
    signature = hmac.new(
        JWT_SECRET_KEY.encode(),
        message.encode(),
        hashlib.sha256
    ).digest()
    signature_b64 = base64.urlsafe_b64encode(signature).decode().rstrip('=')

    return f"{header_b64}.{payload_b64}.{signature_b64}"


def _decode_token(token: str) -> Optional[dict]:
    """
    Decode and verify a JWT-like token.
    Returns payload dict if valid, None otherwise.
    """
    import base64
    import hmac

    try:
        parts = token.split('.')
        if len(parts) != 3:
            return None

        header_b64, payload_b64, signature_b64 = parts

        # Verify signature
        message = f"{header_b64}.{payload_b64}"
        expected_signature = hmac.new(
            JWT_SECRET_KEY.encode(),
            message.encode(),
            hashlib.sha256
        ).digest()

        # Decode signature (add padding if needed)
        signature_b64_padded = signature_b64 + '=' * (4 - len(signature_b64) % 4)
        actual_signature = base64.urlsafe_b64decode(signature_b64_padded)

        if not hmac.compare_digest(expected_signature, actual_signature):
            return None

        # Decode payload (add padding if needed)
        payload_b64_padded = payload_b64 + '=' * (4 - len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64_padded).decode())

        # Check expiration
        exp = datetime.fromisoformat(payload.get("exp", "1970-01-01"))
        if datetime.utcnow() > exp:
            return None

        # Check blacklist
        if payload.get("jti") in _token_blacklist:
            return None

        return payload

    except Exception as e:
        print(f"Token decode error: {e}")
        return None


class AuthService:
    """Authentication service for user login/logout and token management"""

    @staticmethod
    def authenticate(email: str, password: str) -> Optional[dict]:
        """
        Authenticate user with email and password.
        Returns user dict (without password_hash) if valid, None otherwise.
        """
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM users WHERE email = ? AND is_active = 1
        """, (email.lower().strip(),))

        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        user = dict(row)

        if not _verify_password(password, user.get('password_hash', '')):
            return None

        # Remove password_hash from returned user
        user.pop('password_hash', None)

        # Update last_login
        AuthService._update_last_login(user['id'])

        return user

    @staticmethod
    def _update_last_login(user_id: int):
        """Update user's last_login timestamp"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE users SET last_login = ? WHERE id = ?
        """, (datetime.utcnow().isoformat(), user_id))

        conn.commit()
        conn.close()

    @staticmethod
    def create_tokens(user: dict) -> dict:
        """
        Create access and refresh tokens for a user.
        Returns dict with access_token, refresh_token, token_type, and expires_in.
        """
        # Access token payload
        access_payload = {
            "sub": str(user['id']),
            "email": user['email'],
            "role": user.get('role', 'agent'),
            "type": "access"
        }

        # Refresh token payload (minimal data)
        refresh_payload = {
            "sub": str(user['id']),
            "type": "refresh"
        }

        access_token = _create_token(
            access_payload,
            timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        )

        refresh_token = _create_token(
            refresh_payload,
            timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
        )

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60  # seconds
        }

    @staticmethod
    def verify_token(token: str) -> Optional[dict]:
        """
        Verify an access token.
        Returns payload if valid, None otherwise.
        """
        payload = _decode_token(token)
        if payload and payload.get("type") == "access":
            return payload
        return None

    @staticmethod
    def refresh_access_token(refresh_token: str) -> Optional[dict]:
        """
        Create new access token from refresh token.
        Returns new tokens dict if valid, None otherwise.
        """
        payload = _decode_token(refresh_token)
        if not payload or payload.get("type") != "refresh":
            return None

        user_id = payload.get("sub")
        if not user_id:
            return None

        # Get fresh user data
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, email, role, is_active FROM users WHERE id = ? AND is_active = 1
        """, (int(user_id),))

        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        user = dict(row)
        return AuthService.create_tokens(user)

    @staticmethod
    def logout(token: str) -> bool:
        """
        Logout by blacklisting the token.
        Returns True if successful.
        """
        payload = _decode_token(token)
        if payload and payload.get("jti"):
            _token_blacklist.add(payload["jti"])
            return True
        return False

    @staticmethod
    def get_user_from_token(token: str) -> Optional[dict]:
        """
        Get full user details from a valid access token.
        Returns user dict (without password_hash) if valid, None otherwise.
        """
        payload = AuthService.verify_token(token)
        if not payload:
            return None

        user_id = payload.get("sub")
        if not user_id:
            return None

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, email, full_name, role, is_active, created_at, last_login
            FROM users WHERE id = ? AND is_active = 1
        """, (int(user_id),))

        row = cursor.fetchone()
        conn.close()

        if row:
            return dict(row)
        return None

    @staticmethod
    def change_password(user_id: int, old_password: str, new_password: str) -> Tuple[bool, str]:
        """
        Change user's password.
        Returns (success, message) tuple.
        """
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get current password hash
        cursor.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()

        if not row:
            conn.close()
            return False, "User not found"

        # Verify old password
        if not _verify_password(old_password, row['password_hash']):
            conn.close()
            return False, "Current password is incorrect"

        # Validate new password
        if len(new_password) < 8:
            conn.close()
            return False, "New password must be at least 8 characters"

        # Hash and update new password
        new_hash, _ = _hash_password(new_password)

        cursor.execute("""
            UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?
        """, (new_hash, datetime.utcnow().isoformat(), user_id))

        conn.commit()
        conn.close()

        return True, "Password changed successfully"

    @staticmethod
    def hash_password(password: str) -> str:
        """
        Hash a password for storage.
        Public method for user creation.
        """
        hashed, _ = _hash_password(password)
        return hashed


# Role-based permission checking
ROLE_PERMISSIONS = {
    "admin": ["*"],  # All permissions
    "manager": [
        "view_calls", "view_analytics", "view_customers", "manage_customers",
        "view_scripts", "manage_scripts", "view_actions", "manage_actions",
        "view_reports", "export_reports", "view_experiments", "manage_experiments",
        "view_users"
    ],
    "agent": [
        "view_calls", "view_customers", "view_scripts", "view_actions",
        "execute_actions", "view_own_stats"
    ]
}


def has_permission(role: str, permission: str) -> bool:
    """Check if a role has a specific permission"""
    permissions = ROLE_PERMISSIONS.get(role, [])
    return "*" in permissions or permission in permissions


def require_role(*allowed_roles):
    """
    Decorator/helper to check if user has one of the allowed roles.
    Usage: In endpoint, call require_role('admin', 'manager')(current_user)
    """
    def check_role(user: dict) -> bool:
        if not user:
            return False
        user_role = user.get('role', 'agent')
        return user_role in allowed_roles
    return check_role
