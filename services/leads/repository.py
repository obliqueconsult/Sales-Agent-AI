# services/leads/repository.py
"""
Lead Management Module - Database Repository Layer

Handles all database operations for leads, activities, imports, and connectors.
Follows the existing pattern from db.py with static methods.
"""

import sqlite3
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
import uuid

from .models import (
    LeadStatus, LeadSource, LeadTimeline, DecisionMaker,
    ImportStrategy, ImportJobStatus, LeadActivityType,
    normalize_phone, normalize_email
)

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent.parent / "calls.db"


class LeadDB:
    """Database operations for leads"""

    # ========================================================================
    # LEAD CRUD
    # ========================================================================

    @staticmethod
    def create_lead(
        phone: str,
        full_name: Optional[str] = None,
        whatsapp_enabled: bool = False,
        email: Optional[str] = None,
        company: Optional[str] = None,
        city: Optional[str] = None,
        country: Optional[str] = None,
        source: str = "manual",
        campaign: Optional[str] = None,
        tags: Optional[List[str]] = None,
        notes: Optional[str] = None,
        use_case: Optional[str] = None,
        timeline: str = "unknown",
        budget_range: Optional[str] = None,
        decision_maker: str = "unknown",
        score: Optional[int] = None,
        owner_id: Optional[int] = None,
        created_by: Optional[int] = None,
        external_id: Optional[str] = None,
        external_source: Optional[str] = None,
        default_country: str = "US"
    ) -> Dict[str, Any]:
        """Create a new lead"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        lead_id = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()

        phone_normalized = normalize_phone(phone, default_country)
        email_normalized = normalize_email(email) if email else None
        tags_json = json.dumps(tags) if tags else None

        cursor.execute("""
            INSERT INTO leads (
                id, full_name, phone, phone_normalized, whatsapp_enabled,
                email, email_normalized, company, city, country, source,
                campaign, tags, notes, status, owner_id,
                use_case, timeline, budget_range, decision_maker, score,
                external_id, external_source, created_at, updated_at, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            lead_id, full_name, phone, phone_normalized, 1 if whatsapp_enabled else 0,
            email, email_normalized, company, city, country, source,
            campaign, tags_json, notes, LeadStatus.NEW.value, owner_id,
            use_case, timeline, budget_range, decision_maker, score,
            external_id, external_source, now, now, created_by
        ))

        conn.commit()
        conn.close()

        logger.info(f"Created lead {lead_id} with phone {phone_normalized}")

        return LeadDB.get_lead(lead_id)

    @staticmethod
    def get_lead(lead_id: str) -> Optional[Dict[str, Any]]:
        """Get lead by ID with owner name"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT l.*, u.full_name as owner_name
            FROM leads l
            LEFT JOIN users u ON l.owner_id = u.id
            WHERE l.id = ?
        """, (lead_id,))

        row = cursor.fetchone()

        if row:
            lead = dict(row)
            # Parse tags JSON
            if lead.get('tags'):
                try:
                    lead['tags'] = json.loads(lead['tags'])
                except:
                    lead['tags'] = []
            else:
                lead['tags'] = []

            # Convert boolean
            lead['whatsapp_enabled'] = bool(lead.get('whatsapp_enabled'))

            # Get activity count
            cursor.execute(
                "SELECT COUNT(*) FROM lead_activities WHERE lead_id = ?",
                (lead_id,)
            )
            lead['activity_count'] = cursor.fetchone()[0]

        conn.close()
        return lead if row else None

    @staticmethod
    def get_lead_by_phone(phone_normalized: str) -> Optional[Dict[str, Any]]:
        """Get lead by normalized phone number"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id FROM leads WHERE phone_normalized = ?
        """, (phone_normalized,))

        row = cursor.fetchone()
        conn.close()

        if row:
            return LeadDB.get_lead(row['id'])
        return None

    @staticmethod
    def get_lead_by_email(email_normalized: str) -> Optional[Dict[str, Any]]:
        """Get lead by normalized email"""
        if not email_normalized:
            return None

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id FROM leads WHERE email_normalized = ?
        """, (email_normalized,))

        row = cursor.fetchone()
        conn.close()

        if row:
            return LeadDB.get_lead(row['id'])
        return None

    @staticmethod
    def find_duplicate(
        phone: str,
        email: Optional[str] = None,
        default_country: str = "US"
    ) -> Optional[Dict[str, Any]]:
        """Find duplicate lead by phone (primary) or email (secondary)"""
        phone_normalized = normalize_phone(phone, default_country)

        # Check phone first (primary dedup key)
        lead = LeadDB.get_lead_by_phone(phone_normalized)
        if lead:
            return lead

        # Check email if provided
        if email:
            email_normalized = normalize_email(email)
            lead = LeadDB.get_lead_by_email(email_normalized)
            if lead:
                return lead

        return None

    @staticmethod
    def update_lead(lead_id: str, updated_by: Optional[int] = None, **kwargs) -> Optional[Dict[str, Any]]:
        """Update lead fields"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        allowed_fields = [
            'full_name', 'phone', 'whatsapp_enabled', 'email', 'company',
            'city', 'country', 'campaign', 'tags', 'notes', 'status',
            'stage_reason', 'owner_id', 'last_contacted_at', 'next_followup_at',
            'use_case', 'timeline', 'budget_range', 'decision_maker', 'score'
        ]

        fields = []
        values = []

        for key, value in kwargs.items():
            if key in allowed_fields and value is not None:
                if key == 'tags' and isinstance(value, list):
                    value = json.dumps(value)
                elif key == 'phone':
                    # Also update normalized phone
                    fields.append("phone_normalized = ?")
                    values.append(normalize_phone(value))
                elif key == 'email':
                    # Also update normalized email
                    fields.append("email_normalized = ?")
                    values.append(normalize_email(value) if value else None)
                elif key == 'whatsapp_enabled':
                    value = 1 if value else 0

                fields.append(f"{key} = ?")
                values.append(value)

        if not fields:
            conn.close()
            return LeadDB.get_lead(lead_id)

        fields.append("updated_at = ?")
        values.append(datetime.utcnow().isoformat())
        values.append(lead_id)

        query = f"UPDATE leads SET {', '.join(fields)} WHERE id = ?"
        cursor.execute(query, values)

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        if affected > 0:
            logger.info(f"Updated lead {lead_id}")
            return LeadDB.get_lead(lead_id)
        return None

    @staticmethod
    def delete_lead(lead_id: str) -> bool:
        """Delete a lead"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        if affected > 0:
            logger.info(f"Deleted lead {lead_id}")
        return affected > 0

    @staticmethod
    def list_leads(
        q: Optional[str] = None,
        status: Optional[str] = None,
        source: Optional[str] = None,
        owner_id: Optional[int] = None,
        tags: Optional[List[str]] = None,
        created_from: Optional[str] = None,
        created_to: Optional[str] = None,
        last_contacted_from: Optional[str] = None,
        last_contacted_to: Optional[str] = None,
        score_min: Optional[int] = None,
        score_max: Optional[int] = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List leads with filters and pagination"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        # Search query
        if q:
            conditions.append("""
                (full_name LIKE ? OR phone LIKE ? OR email LIKE ? OR company LIKE ?)
            """)
            search = f"%{q}%"
            params.extend([search, search, search, search])

        # Filters
        if status:
            conditions.append("status = ?")
            params.append(status)

        if source:
            conditions.append("source = ?")
            params.append(source)

        if owner_id is not None:
            conditions.append("owner_id = ?")
            params.append(owner_id)

        if tags:
            # Check if any tag matches (JSON contains)
            tag_conditions = []
            for tag in tags:
                tag_conditions.append("tags LIKE ?")
                params.append(f'%"{tag}"%')
            conditions.append(f"({' OR '.join(tag_conditions)})")

        if created_from:
            conditions.append("created_at >= ?")
            params.append(created_from)

        if created_to:
            conditions.append("created_at <= ?")
            params.append(created_to)

        if last_contacted_from:
            conditions.append("last_contacted_at >= ?")
            params.append(last_contacted_from)

        if last_contacted_to:
            conditions.append("last_contacted_at <= ?")
            params.append(last_contacted_to)

        if score_min is not None:
            conditions.append("score >= ?")
            params.append(score_min)

        if score_max is not None:
            conditions.append("score <= ?")
            params.append(score_max)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Validate sort
        valid_sort_fields = ['created_at', 'updated_at', 'full_name', 'status', 'score', 'last_contacted_at']
        if sort_by not in valid_sort_fields:
            sort_by = 'created_at'
        sort_order = 'DESC' if sort_order.lower() == 'desc' else 'ASC'

        # Get total count
        cursor.execute(f"SELECT COUNT(*) FROM leads WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        # Get paginated results
        query = f"""
            SELECT l.*, u.full_name as owner_name
            FROM leads l
            LEFT JOIN users u ON l.owner_id = u.id
            WHERE {where_clause}
            ORDER BY l.{sort_by} {sort_order}
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        leads = []
        for row in cursor.fetchall():
            lead = dict(row)
            if lead.get('tags'):
                try:
                    lead['tags'] = json.loads(lead['tags'])
                except:
                    lead['tags'] = []
            else:
                lead['tags'] = []
            lead['whatsapp_enabled'] = bool(lead.get('whatsapp_enabled'))
            lead['activity_count'] = 0  # Not fetching for list performance
            leads.append(lead)

        conn.close()

        return {
            "items": leads,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(leads) < total
        }

    # ========================================================================
    # LEAD ACTIVITIES
    # ========================================================================

    @staticmethod
    def add_activity(
        lead_id: str,
        activity_type: str,
        payload: Optional[Dict[str, Any]] = None,
        created_by: Optional[int] = None
    ) -> int:
        """Add an activity to lead audit log"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()
        payload_json = json.dumps(payload) if payload else None

        cursor.execute("""
            INSERT INTO lead_activities (lead_id, activity_type, payload, created_at, created_by)
            VALUES (?, ?, ?, ?, ?)
        """, (lead_id, activity_type, payload_json, now, created_by))

        activity_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return activity_id

    @staticmethod
    def get_activities(
        lead_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get activities for a lead"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT la.*, u.full_name as created_by_name
            FROM lead_activities la
            LEFT JOIN users u ON la.created_by = u.id
            WHERE la.lead_id = ?
            ORDER BY la.created_at DESC
            LIMIT ? OFFSET ?
        """, (lead_id, limit, offset))

        activities = []
        for row in cursor.fetchall():
            activity = dict(row)
            if activity.get('payload'):
                try:
                    activity['payload'] = json.loads(activity['payload'])
                except:
                    pass
            activities.append(activity)

        conn.close()
        return activities

    # ========================================================================
    # IMPORT JOBS
    # ========================================================================

    @staticmethod
    def create_import_job(
        source_type: str,
        connector_name: Optional[str] = None,
        file_name: Optional[str] = None,
        strategy: str = "skip",
        created_by: Optional[int] = None
    ) -> Dict[str, Any]:
        """Create an import job"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        job_id = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()

        cursor.execute("""
            INSERT INTO lead_import_jobs (
                id, source_type, connector_name, file_name, strategy,
                status, created_at, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (job_id, source_type, connector_name, file_name, strategy,
              ImportJobStatus.PENDING.value, now, created_by))

        conn.commit()
        conn.close()

        return LeadDB.get_import_job(job_id)

    @staticmethod
    def get_import_job(job_id: str) -> Optional[Dict[str, Any]]:
        """Get import job by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM lead_import_jobs WHERE id = ?", (job_id,))
        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    @staticmethod
    def update_import_job(job_id: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Update import job"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        allowed_fields = [
            'status', 'total_rows', 'imported', 'updated',
            'skipped_duplicates', 'failed', 'error_message',
            'started_at', 'completed_at'
        ]

        fields = []
        values = []

        for key, value in kwargs.items():
            if key in allowed_fields:
                fields.append(f"{key} = ?")
                values.append(value)

        if not fields:
            conn.close()
            return LeadDB.get_import_job(job_id)

        values.append(job_id)
        query = f"UPDATE lead_import_jobs SET {', '.join(fields)} WHERE id = ?"
        cursor.execute(query, values)

        conn.commit()
        conn.close()

        return LeadDB.get_import_job(job_id)

    @staticmethod
    def list_import_jobs(
        status: Optional[str] = None,
        limit: int = 20,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List import jobs"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        if status:
            conditions.append("status = ?")
            params.append(status)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Get total
        cursor.execute(f"SELECT COUNT(*) FROM lead_import_jobs WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        # Get jobs
        params.extend([limit, offset])
        cursor.execute(f"""
            SELECT * FROM lead_import_jobs
            WHERE {where_clause}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
        """, params)

        jobs = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return {
            "items": jobs,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(jobs) < total
        }

    @staticmethod
    def add_import_error(
        job_id: str,
        row_number: Optional[int],
        raw_data: Optional[Dict[str, Any]],
        error_message: str
    ) -> int:
        """Add an import error"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()
        raw_json = json.dumps(raw_data) if raw_data else None

        cursor.execute("""
            INSERT INTO lead_import_errors (job_id, row_number, raw_data, error_message, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (job_id, row_number, raw_json, error_message, now))

        error_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return error_id

    @staticmethod
    def get_import_errors(job_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Get errors for an import job"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM lead_import_errors
            WHERE job_id = ?
            ORDER BY row_number
            LIMIT ?
        """, (job_id, limit))

        errors = []
        for row in cursor.fetchall():
            error = dict(row)
            if error.get('raw_data'):
                try:
                    error['raw_data'] = json.loads(error['raw_data'])
                except:
                    pass
            errors.append(error)

        conn.close()
        return errors

    # ========================================================================
    # CONNECTOR CONFIGS
    # ========================================================================

    @staticmethod
    def save_connector_config(
        connector_name: str,
        auth_type: str,
        config_encrypted: Optional[str] = None,
        created_by: Optional[int] = None
    ) -> Dict[str, Any]:
        """Save or update connector config"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        # Check if exists
        cursor.execute(
            "SELECT id FROM lead_connector_configs WHERE connector_name = ?",
            (connector_name,)
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute("""
                UPDATE lead_connector_configs
                SET config_encrypted = ?, is_connected = 1, updated_at = ?
                WHERE connector_name = ?
            """, (config_encrypted, now, connector_name))
        else:
            cursor.execute("""
                INSERT INTO lead_connector_configs
                (connector_name, auth_type, config_encrypted, is_connected, created_at, updated_at, created_by)
                VALUES (?, ?, ?, 1, ?, ?, ?)
            """, (connector_name, auth_type, config_encrypted, now, now, created_by))

        conn.commit()
        conn.close()

        return LeadDB.get_connector_config(connector_name)

    @staticmethod
    def get_connector_config(connector_name: str) -> Optional[Dict[str, Any]]:
        """Get connector config"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute(
            "SELECT * FROM lead_connector_configs WHERE connector_name = ?",
            (connector_name,)
        )
        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    @staticmethod
    def disconnect_connector(connector_name: str) -> bool:
        """Disconnect a connector"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE lead_connector_configs
            SET is_connected = 0, config_encrypted = NULL, updated_at = ?
            WHERE connector_name = ?
        """, (datetime.utcnow().isoformat(), connector_name))

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        return affected > 0

    @staticmethod
    def update_connector_sync(connector_name: str) -> None:
        """Update last sync timestamp"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()
        cursor.execute("""
            UPDATE lead_connector_configs
            SET last_sync_at = ?, updated_at = ?
            WHERE connector_name = ?
        """, (now, now, connector_name))

        conn.commit()
        conn.close()

    # ========================================================================
    # REPORTS
    # ========================================================================

    @staticmethod
    def get_summary_report() -> Dict[str, Any]:
        """Get lead summary statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Total leads
        cursor.execute("SELECT COUNT(*) FROM leads")
        total = cursor.fetchone()[0]

        # By status
        cursor.execute("""
            SELECT status, COUNT(*) FROM leads GROUP BY status
        """)
        by_status = {row[0]: row[1] for row in cursor.fetchall()}

        # By source
        cursor.execute("""
            SELECT source, COUNT(*) FROM leads GROUP BY source
        """)
        by_source = {row[0]: row[1] for row in cursor.fetchall()}

        # By owner
        cursor.execute("""
            SELECT l.owner_id, u.full_name, COUNT(*) as count
            FROM leads l
            LEFT JOIN users u ON l.owner_id = u.id
            WHERE l.owner_id IS NOT NULL
            GROUP BY l.owner_id
            ORDER BY count DESC
        """)
        by_owner = [
            {"owner_id": row[0], "owner_name": row[1], "count": row[2]}
            for row in cursor.fetchall()
        ]

        # Unassigned
        cursor.execute("SELECT COUNT(*) FROM leads WHERE owner_id IS NULL")
        unassigned = cursor.fetchone()[0]

        # DNC count
        cursor.execute("SELECT COUNT(*) FROM leads WHERE status = 'dnc'")
        dnc_count = cursor.fetchone()[0]

        # Average score
        cursor.execute("SELECT AVG(score) FROM leads WHERE score IS NOT NULL")
        avg_score = cursor.fetchone()[0]

        conn.close()

        return {
            "total_leads": total,
            "by_status": by_status,
            "by_source": by_source,
            "by_owner": by_owner,
            "unassigned": unassigned,
            "dnc_count": dnc_count,
            "avg_score": round(avg_score, 2) if avg_score else None
        }

    @staticmethod
    def get_trend_report(
        days: int = 30,
        bucket: str = "daily"
    ) -> List[Dict[str, Any]]:
        """Get lead trends over time"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Determine date format based on bucket
        if bucket == "weekly":
            date_format = "%Y-W%W"
        else:
            date_format = "%Y-%m-%d"

        # Get counts by date and status
        cursor.execute(f"""
            SELECT
                strftime('{date_format}', created_at) as date,
                SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END) as new,
                SUM(CASE WHEN status = 'qualified' THEN 1 ELSE 0 END) as qualified,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) as converted,
                SUM(CASE WHEN status = 'dead' THEN 1 ELSE 0 END) as dead
            FROM leads
            WHERE created_at >= datetime('now', '-{days} days')
            GROUP BY strftime('{date_format}', created_at)
            ORDER BY date
        """)

        trends = [
            {
                "date": row[0],
                "new": row[1] or 0,
                "qualified": row[2] or 0,
                "converted": row[3] or 0,
                "dead": row[4] or 0
            }
            for row in cursor.fetchall()
        ]

        conn.close()
        return trends
