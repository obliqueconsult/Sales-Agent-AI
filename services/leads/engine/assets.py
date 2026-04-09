# services/leads/engine/assets.py
"""
Assets Service

Manages templates, objections, scripts, and snippets used in lead engagement.
"""

import json
import logging
import sqlite3
import uuid
import re
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple

from .models import AssetCreate, AssetUpdate, AssetType, Channel

logger = logging.getLogger(__name__)

from app.db.db import DB_PATH


class AssetService:
    """Service for managing engagement assets"""

    # ========================================================================
    # ASSET CRUD
    # ========================================================================

    def create_asset(
        self,
        data: AssetCreate,
        created_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Create a new asset"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            asset_id = str(uuid.uuid4())
            now = datetime.utcnow().isoformat()

            tags_json = json.dumps(data.tags) if data.tags else None
            variables_json = json.dumps(data.variables) if data.variables else None

            cursor.execute("""
                INSERT INTO assets
                (id, asset_type, name, description, content, language, channel,
                 tags, variables, is_active, usage_count, created_at, updated_at, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
            """, (
                asset_id,
                data.asset_type.value,
                data.name,
                data.description,
                data.content,
                data.language,
                data.channel.value if data.channel else None,
                tags_json,
                variables_json,
                now,
                now,
                created_by
            ))

            conn.commit()
            logger.info(f"Created asset {asset_id}")

            return self.get_asset(asset_id), "Asset created"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error creating asset: {e}")
            return None, str(e)
        finally:
            conn.close()

    def get_asset(self, asset_id: str) -> Optional[Dict[str, Any]]:
        """Get asset by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM assets WHERE id = ?", (asset_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        asset = dict(row)
        if asset.get('tags'):
            try:
                asset['tags'] = json.loads(asset['tags'])
            except:
                pass
        if asset.get('variables'):
            try:
                asset['variables'] = json.loads(asset['variables'])
            except:
                pass

        return asset

    def update_asset(
        self,
        asset_id: str,
        data: AssetUpdate
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update an asset"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            fields = []
            values = []

            if data.name is not None:
                fields.append("name = ?")
                values.append(data.name)

            if data.description is not None:
                fields.append("description = ?")
                values.append(data.description)

            if data.content is not None:
                fields.append("content = ?")
                values.append(data.content)

            if data.language is not None:
                fields.append("language = ?")
                values.append(data.language)

            if data.channel is not None:
                fields.append("channel = ?")
                values.append(data.channel.value)

            if data.tags is not None:
                fields.append("tags = ?")
                values.append(json.dumps(data.tags))

            if data.variables is not None:
                fields.append("variables = ?")
                values.append(json.dumps(data.variables))

            if data.is_active is not None:
                fields.append("is_active = ?")
                values.append(1 if data.is_active else 0)

            if not fields:
                return self.get_asset(asset_id), "No changes"

            fields.append("updated_at = ?")
            values.append(datetime.utcnow().isoformat())
            values.append(asset_id)

            query = f"UPDATE assets SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)

            conn.commit()
            return self.get_asset(asset_id), "Asset updated"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def delete_asset(self, asset_id: str) -> bool:
        """Delete an asset"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        return affected > 0

    def list_assets(
        self,
        asset_type: Optional[AssetType] = None,
        channel: Optional[Channel] = None,
        language: Optional[str] = None,
        tags: Optional[List[str]] = None,
        is_active: Optional[bool] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List assets with filters"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        if asset_type:
            conditions.append("asset_type = ?")
            params.append(asset_type.value)

        if channel:
            conditions.append("channel = ?")
            params.append(channel.value)

        if language:
            conditions.append("language = ?")
            params.append(language)

        if is_active is not None:
            conditions.append("is_active = ?")
            params.append(1 if is_active else 0)

        if search:
            conditions.append("(name LIKE ? OR description LIKE ? OR content LIKE ?)")
            search_term = f"%{search}%"
            params.extend([search_term, search_term, search_term])

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Get total
        cursor.execute(f"SELECT COUNT(*) FROM assets WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        # Get items
        query = f"""
            SELECT * FROM assets
            WHERE {where_clause}
            ORDER BY usage_count DESC, created_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        assets = []
        for row in cursor.fetchall():
            asset = dict(row)
            if asset.get('tags'):
                try:
                    asset['tags'] = json.loads(asset['tags'])
                except:
                    pass
            if asset.get('variables'):
                try:
                    asset['variables'] = json.loads(asset['variables'])
                except:
                    pass

            # Filter by tags if specified
            if tags:
                asset_tags = asset.get('tags') or []
                if not any(tag in asset_tags for tag in tags):
                    continue

            assets.append(asset)

        conn.close()

        return {
            "items": assets,
            "total": total,
            "limit": limit,
            "offset": offset
        }

    # ========================================================================
    # TEMPLATE RENDERING
    # ========================================================================

    def render_template(
        self,
        asset_id: str,
        variables: Dict[str, Any]
    ) -> Tuple[Optional[str], str]:
        """Render a template with variables"""
        asset = self.get_asset(asset_id)
        if not asset:
            return None, "Asset not found"

        content = asset['content']

        # Replace variables in format {{variable_name}}
        def replace_var(match):
            var_name = match.group(1).strip()
            return str(variables.get(var_name, match.group(0)))

        rendered = re.sub(r'\{\{([^}]+)\}\}', replace_var, content)

        # Increment usage count
        self._increment_usage(asset_id)

        return rendered, "Template rendered"

    def render_for_lead(
        self,
        asset_id: str,
        lead: Dict[str, Any]
    ) -> Tuple[Optional[str], str]:
        """Render template with lead data"""
        # Map lead fields to template variables
        variables = {
            "lead_name": lead.get('full_name') or "there",
            "first_name": (lead.get('full_name') or "").split()[0] if lead.get('full_name') else "there",
            "company": lead.get('company') or "",
            "phone": lead.get('phone') or "",
            "email": lead.get('email') or "",
            "city": lead.get('city') or "",
            "country": lead.get('country') or "",
        }

        return self.render_template(asset_id, variables)

    def _increment_usage(self, asset_id: str):
        """Increment asset usage count"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE assets SET usage_count = usage_count + 1
            WHERE id = ?
        """, (asset_id,))

        conn.commit()
        conn.close()

    # ========================================================================
    # OBJECTION HANDLING
    # ========================================================================

    def find_objection_response(
        self,
        objection_text: str,
        language: str = "en"
    ) -> Optional[Dict[str, Any]]:
        """Find matching objection response"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get all objection assets
        cursor.execute("""
            SELECT * FROM assets
            WHERE asset_type = 'objection'
            AND language = ?
            AND is_active = 1
        """, (language,))

        objection_lower = objection_text.lower()
        best_match = None
        best_score = 0

        for row in cursor.fetchall():
            asset = dict(row)
            if asset.get('tags'):
                try:
                    asset['tags'] = json.loads(asset['tags'])
                except:
                    asset['tags'] = []

            # Simple keyword matching
            keywords = asset.get('tags', [])
            score = sum(1 for kw in keywords if kw.lower() in objection_lower)

            # Check name and description
            if asset['name'].lower() in objection_lower:
                score += 2
            if asset.get('description') and asset['description'].lower() in objection_lower:
                score += 1

            if score > best_score:
                best_score = score
                best_match = asset

        conn.close()

        if best_match:
            self._increment_usage(best_match['id'])

        return best_match

    def list_objections(
        self,
        language: str = "en",
        channel: Optional[Channel] = None
    ) -> List[Dict[str, Any]]:
        """List all objection assets"""
        result = self.list_assets(
            asset_type=AssetType.OBJECTION,
            language=language,
            channel=channel,
            is_active=True,
            limit=100
        )
        return result['items']

    # ========================================================================
    # BULK OPERATIONS
    # ========================================================================

    def bulk_create_assets(
        self,
        assets: List[AssetCreate],
        created_by: Optional[int] = None
    ) -> Dict[str, Any]:
        """Bulk create assets"""
        created = 0
        failed = 0
        errors = []

        for asset_data in assets:
            result, message = self.create_asset(asset_data, created_by)
            if result:
                created += 1
            else:
                failed += 1
                errors.append({"name": asset_data.name, "error": message})

        return {
            "created": created,
            "failed": failed,
            "errors": errors
        }

    def duplicate_asset(
        self,
        asset_id: str,
        new_name: Optional[str] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Duplicate an asset"""
        original = self.get_asset(asset_id)
        if not original:
            return None, "Asset not found"

        create_data = AssetCreate(
            asset_type=AssetType(original['asset_type']),
            name=new_name or f"{original['name']} (Copy)",
            description=original.get('description'),
            content=original['content'],
            language=original['language'],
            channel=Channel(original['channel']) if original.get('channel') else None,
            tags=original.get('tags'),
            variables=original.get('variables')
        )

        return self.create_asset(create_data)

    # ========================================================================
    # STATISTICS
    # ========================================================================

    def get_asset_stats(self) -> Dict[str, Any]:
        """Get asset statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Total by type
        cursor.execute("""
            SELECT asset_type, COUNT(*) as count
            FROM assets
            WHERE is_active = 1
            GROUP BY asset_type
        """)
        by_type = {row[0]: row[1] for row in cursor.fetchall()}

        # Total by channel
        cursor.execute("""
            SELECT channel, COUNT(*) as count
            FROM assets
            WHERE is_active = 1 AND channel IS NOT NULL
            GROUP BY channel
        """)
        by_channel = {row[0]: row[1] for row in cursor.fetchall()}

        # Total by language
        cursor.execute("""
            SELECT language, COUNT(*) as count
            FROM assets
            WHERE is_active = 1
            GROUP BY language
        """)
        by_language = {row[0]: row[1] for row in cursor.fetchall()}

        # Most used
        cursor.execute("""
            SELECT id, name, asset_type, usage_count
            FROM assets
            WHERE is_active = 1
            ORDER BY usage_count DESC
            LIMIT 10
        """)
        most_used = [
            {"id": row[0], "name": row[1], "type": row[2], "usage_count": row[3]}
            for row in cursor.fetchall()
        ]

        # Total count
        cursor.execute("SELECT COUNT(*) FROM assets WHERE is_active = 1")
        total = cursor.fetchone()[0]

        conn.close()

        return {
            "total": total,
            "by_type": by_type,
            "by_channel": by_channel,
            "by_language": by_language,
            "most_used": most_used
        }


# Singleton
_asset_service: Optional[AssetService] = None


def get_asset_service() -> AssetService:
    """Get asset service singleton"""
    global _asset_service
    if _asset_service is None:
        _asset_service = AssetService()
    return _asset_service
