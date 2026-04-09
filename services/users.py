# services/users.py - User Management Service
import sqlite3
from datetime import datetime
from typing import Optional, List, Tuple
from pathlib import Path

from services.auth import AuthService

DB_PATH = Path(__file__).parent.parent / "calls.db"

# Valid roles
VALID_ROLES = ["admin", "manager", "agent"]


class UserService:
    """User management service for CRUD operations on users"""

    @staticmethod
    def create_user(
        email: str,
        password: str,
        full_name: str,
        role: str = "agent",
        is_active: bool = True
    ) -> Tuple[Optional[dict], str]:
        """
        Create a new user.
        Returns (user_dict, message) tuple. user_dict is None on failure.
        """
        # Validate email
        email = email.lower().strip()
        if not email or "@" not in email:
            return None, "Invalid email address"

        # Validate password
        if len(password) < 8:
            return None, "Password must be at least 8 characters"

        # Validate role
        if role not in VALID_ROLES:
            return None, f"Invalid role. Must be one of: {', '.join(VALID_ROLES)}"

        # Check if email already exists
        if UserService.get_user_by_email(email):
            return None, "Email already registered"

        # Hash password
        password_hash = AuthService.hash_password(password)

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        created_at = datetime.utcnow().isoformat()

        try:
            cursor.execute("""
                INSERT INTO users (email, password_hash, full_name, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (email, password_hash, full_name.strip(), role, 1 if is_active else 0, created_at, created_at))

            user_id = cursor.lastrowid
            conn.commit()
            conn.close()

            return {
                "id": user_id,
                "email": email,
                "full_name": full_name.strip(),
                "role": role,
                "is_active": is_active,
                "created_at": created_at,
                "last_login": None
            }, "User created successfully"

        except sqlite3.IntegrityError as e:
            conn.close()
            return None, f"Database error: {str(e)}"

    @staticmethod
    def get_user(user_id: int) -> Optional[dict]:
        """Get user by ID (without password_hash)"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, email, full_name, role, is_active, created_at, updated_at, last_login
            FROM users WHERE id = ?
        """, (user_id,))

        row = cursor.fetchone()
        conn.close()

        if row:
            user = dict(row)
            user['is_active'] = bool(user['is_active'])
            return user
        return None

    @staticmethod
    def get_user_by_email(email: str) -> Optional[dict]:
        """Get user by email (without password_hash)"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, email, full_name, role, is_active, created_at, updated_at, last_login
            FROM users WHERE email = ?
        """, (email.lower().strip(),))

        row = cursor.fetchone()
        conn.close()

        if row:
            user = dict(row)
            user['is_active'] = bool(user['is_active'])
            return user
        return None

    @staticmethod
    def list_users(
        role: str = None,
        is_active: bool = None,
        search: str = None,
        limit: int = 50,
        offset: int = 0
    ) -> dict:
        """
        List users with optional filters and pagination.
        Returns dict with items, total, limit, offset, has_more.
        """
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Build WHERE clause
        conditions = []
        params = []

        if role:
            conditions.append("role = ?")
            params.append(role)

        if is_active is not None:
            conditions.append("is_active = ?")
            params.append(1 if is_active else 0)

        if search:
            conditions.append("(email LIKE ? OR full_name LIKE ?)")
            search_pattern = f"%{search}%"
            params.extend([search_pattern, search_pattern])

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Get total count
        cursor.execute(f"SELECT COUNT(*) FROM users WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        # Get paginated results
        params.extend([limit, offset])
        cursor.execute(f"""
            SELECT id, email, full_name, role, is_active, created_at, updated_at, last_login
            FROM users
            WHERE {where_clause}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
        """, params)

        users = []
        for row in cursor.fetchall():
            user = dict(row)
            user['is_active'] = bool(user['is_active'])
            users.append(user)

        conn.close()

        return {
            "items": users,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(users) < total
        }

    @staticmethod
    def update_user(user_id: int, **kwargs) -> Tuple[Optional[dict], str]:
        """
        Update user fields.
        Allowed fields: full_name, role, is_active
        Returns (updated_user, message) tuple.
        """
        allowed_fields = ['full_name', 'role', 'is_active']

        # Filter to allowed fields only
        updates = {k: v for k, v in kwargs.items() if k in allowed_fields}

        if not updates:
            return None, "No valid fields to update"

        # Validate role if provided
        if 'role' in updates and updates['role'] not in VALID_ROLES:
            return None, f"Invalid role. Must be one of: {', '.join(VALID_ROLES)}"

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Build update query
        fields = []
        values = []
        for key, value in updates.items():
            fields.append(f"{key} = ?")
            if key == 'is_active':
                values.append(1 if value else 0)
            else:
                values.append(value)

        fields.append("updated_at = ?")
        values.append(datetime.utcnow().isoformat())
        values.append(user_id)

        cursor.execute(f"""
            UPDATE users SET {', '.join(fields)} WHERE id = ?
        """, values)

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        if affected == 0:
            return None, "User not found"

        return UserService.get_user(user_id), "User updated successfully"

    @staticmethod
    def delete_user(user_id: int) -> Tuple[bool, str]:
        """
        Delete a user (hard delete).
        Returns (success, message) tuple.
        """
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        if affected == 0:
            return False, "User not found"

        return True, "User deleted successfully"

    @staticmethod
    def deactivate_user(user_id: int) -> Tuple[bool, str]:
        """
        Deactivate a user (soft delete).
        Returns (success, message) tuple.
        """
        result, message = UserService.update_user(user_id, is_active=False)
        if result:
            return True, "User deactivated successfully"
        return False, message

    @staticmethod
    def activate_user(user_id: int) -> Tuple[bool, str]:
        """
        Activate a user.
        Returns (success, message) tuple.
        """
        result, message = UserService.update_user(user_id, is_active=True)
        if result:
            return True, "User activated successfully"
        return False, message

    @staticmethod
    def reset_password(user_id: int, new_password: str) -> Tuple[bool, str]:
        """
        Reset user's password (admin function, no old password required).
        Returns (success, message) tuple.
        """
        if len(new_password) < 8:
            return False, "Password must be at least 8 characters"

        password_hash = AuthService.hash_password(new_password)

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?
        """, (password_hash, datetime.utcnow().isoformat(), user_id))

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        if affected == 0:
            return False, "User not found"

        return True, "Password reset successfully"

    @staticmethod
    def get_user_stats() -> dict:
        """Get user statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Total users
        cursor.execute("SELECT COUNT(*) FROM users")
        total = cursor.fetchone()[0]

        # Active users
        cursor.execute("SELECT COUNT(*) FROM users WHERE is_active = 1")
        active = cursor.fetchone()[0]

        # By role
        cursor.execute("""
            SELECT role, COUNT(*) FROM users GROUP BY role
        """)
        by_role = {row[0]: row[1] for row in cursor.fetchall()}

        # Recently active (logged in within last 7 days)
        from datetime import timedelta
        seven_days_ago = (datetime.utcnow() - timedelta(days=7)).isoformat()
        cursor.execute("""
            SELECT COUNT(*) FROM users WHERE last_login >= ?
        """, (seven_days_ago,))
        recently_active = cursor.fetchone()[0]

        conn.close()

        return {
            "total": total,
            "active": active,
            "inactive": total - active,
            "by_role": by_role,
            "recently_active": recently_active
        }

    @staticmethod
    def ensure_admin_exists() -> bool:
        """
        Ensure at least one admin user exists.
        Creates default admin if none exist.
        Returns True if admin exists or was created.
        """
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
        admin_count = cursor.fetchone()[0]
        conn.close()

        if admin_count == 0:
            # Create default admin
            import os
            default_email = os.environ.get("DEFAULT_ADMIN_EMAIL", "admin@example.com")
            default_password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "admin123!")

            user, message = UserService.create_user(
                email=default_email,
                password=default_password,
                full_name="System Administrator",
                role="admin",
                is_active=True
            )

            if user:
                print(f"Created default admin user: {default_email}")
                return True
            else:
                print(f"Failed to create default admin: {message}")
                return False

        return True
