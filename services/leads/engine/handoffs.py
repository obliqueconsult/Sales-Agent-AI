# services/leads/engine/handoffs.py
"""
Handoff Service

Manages lead handoffs to the sales inbox for human follow-up.
"""

import json
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple

from .models import HandoffCreate, HandoffUpdate, HandoffStatus

logger = logging.getLogger(__name__)

from app.db.db import DB_PATH


class HandoffService:
    """Service for managing lead handoffs to sales"""

    # ========================================================================
    # HANDOFF CRUD
    # ========================================================================

    def create_handoff(
        self,
        data: HandoffCreate,
        from_user_id: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Create a new handoff"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()
            context_json = json.dumps(data.context) if data.context else None

            # Calculate SLA deadline (default 4 hours)
            sla_deadline = datetime.utcnow() + timedelta(hours=4)

            cursor.execute("""
                INSERT INTO handoffs
                (lead_id, from_user_id, to_user_id, status, priority,
                 reason, context, notes, sla_deadline_at, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)
            """, (
                data.lead_id,
                from_user_id,
                data.to_user_id,
                data.priority,
                data.reason,
                context_json,
                data.notes,
                sla_deadline.isoformat(),
                now,
                now
            ))

            handoff_id = cursor.lastrowid

            # Update lead handoff status
            cursor.execute("""
                UPDATE leads
                SET handoff_status = 'pending',
                    handoff_at = ?,
                    handoff_to = ?,
                    updated_at = ?
                WHERE id = ?
            """, (now, data.to_user_id, now, data.lead_id))

            conn.commit()
            logger.info(f"Created handoff {handoff_id} for lead {data.lead_id}")

            return self.get_handoff(handoff_id), "Handoff created"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error creating handoff: {e}")
            return None, str(e)
        finally:
            conn.close()

    def get_handoff(self, handoff_id: int) -> Optional[Dict[str, Any]]:
        """Get handoff by ID with lead details"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM handoffs WHERE id = ?", (handoff_id,))
        row = cursor.fetchone()

        if not row:
            conn.close()
            return None

        handoff = dict(row)
        if handoff.get('context'):
            try:
                handoff['context'] = json.loads(handoff['context'])
            except:
                pass

        # Get lead details
        cursor.execute("""
            SELECT id, full_name, phone, email, company, status, maturity_stage, score
            FROM leads WHERE id = ?
        """, (handoff['lead_id'],))

        lead_row = cursor.fetchone()
        if lead_row:
            handoff['lead'] = dict(lead_row)

        conn.close()
        return handoff

    def update_handoff(
        self,
        handoff_id: int,
        data: HandoffUpdate,
        user_id: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update a handoff"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        try:
            # Get current handoff
            cursor.execute("SELECT * FROM handoffs WHERE id = ?", (handoff_id,))
            current = cursor.fetchone()
            if not current:
                conn.close()
                return None, "Handoff not found"

            current = dict(current)
            now = datetime.utcnow().isoformat()

            fields = []
            values = []

            if data.status is not None:
                fields.append("status = ?")
                values.append(data.status.value)

                # Handle status-specific updates
                if data.status == HandoffStatus.ACCEPTED:
                    fields.append("accepted_at = ?")
                    values.append(now)
                elif data.status == HandoffStatus.REJECTED:
                    fields.append("rejected_at = ?")
                    values.append(now)
                    if data.rejection_reason:
                        fields.append("rejection_reason = ?")
                        values.append(data.rejection_reason)

            if data.notes is not None:
                fields.append("notes = ?")
                values.append(data.notes)

            if not fields:
                return self.get_handoff(handoff_id), "No changes"

            fields.append("updated_at = ?")
            values.append(now)
            values.append(handoff_id)

            query = f"UPDATE handoffs SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)

            # Update lead handoff status
            if data.status:
                cursor.execute("""
                    UPDATE leads
                    SET handoff_status = ?,
                        updated_at = ?
                    WHERE id = ?
                """, (data.status.value, now, current['lead_id']))

            conn.commit()
            return self.get_handoff(handoff_id), "Handoff updated"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def accept_handoff(
        self,
        handoff_id: int,
        user_id: int
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Accept a handoff"""
        return self.update_handoff(
            handoff_id,
            HandoffUpdate(status=HandoffStatus.ACCEPTED),
            user_id
        )

    def reject_handoff(
        self,
        handoff_id: int,
        user_id: int,
        reason: Optional[str] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Reject a handoff"""
        return self.update_handoff(
            handoff_id,
            HandoffUpdate(status=HandoffStatus.REJECTED, rejection_reason=reason),
            user_id
        )

    def delete_handoff(self, handoff_id: int) -> bool:
        """Delete a handoff"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Get lead_id first
        cursor.execute("SELECT lead_id FROM handoffs WHERE id = ?", (handoff_id,))
        row = cursor.fetchone()

        if row:
            lead_id = row[0]
            cursor.execute("DELETE FROM handoffs WHERE id = ?", (handoff_id,))

            # Clear lead handoff status
            cursor.execute("""
                UPDATE leads
                SET handoff_status = NULL, handoff_to = NULL
                WHERE id = ?
            """, (lead_id,))

            conn.commit()
            conn.close()
            return True

        conn.close()
        return False

    # ========================================================================
    # INBOX QUERIES
    # ========================================================================

    def get_inbox(
        self,
        user_id: Optional[int] = None,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """Get sales inbox (pending handoffs)"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        if user_id:
            conditions.append("h.to_user_id = ?")
            params.append(user_id)

        if status:
            conditions.append("h.status = ?")
            params.append(status)
        else:
            # Default to pending
            conditions.append("h.status = 'pending'")

        if priority:
            conditions.append("h.priority = ?")
            params.append(priority)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Get total
        cursor.execute(f"""
            SELECT COUNT(*) FROM handoffs h WHERE {where_clause}
        """, params)
        total = cursor.fetchone()[0]

        # Get items with lead details
        query = f"""
            SELECT h.*, l.full_name, l.phone, l.email, l.company,
                   l.status as lead_status, l.maturity_stage, l.score
            FROM handoffs h
            LEFT JOIN leads l ON l.id = h.lead_id
            WHERE {where_clause}
            ORDER BY
                CASE h.priority
                    WHEN 'urgent' THEN 1
                    WHEN 'high' THEN 2
                    WHEN 'medium' THEN 3
                    ELSE 4
                END,
                h.created_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        handoffs = []
        for row in cursor.fetchall():
            handoff = dict(row)
            if handoff.get('context'):
                try:
                    handoff['context'] = json.loads(handoff['context'])
                except:
                    pass

            # Check if SLA breached
            if handoff.get('sla_deadline_at'):
                deadline = datetime.fromisoformat(handoff['sla_deadline_at'])
                handoff['sla_breached'] = datetime.utcnow() > deadline

            handoffs.append(handoff)

        conn.close()

        return {
            "items": handoffs,
            "total": total,
            "limit": limit,
            "offset": offset
        }

    def get_inbox_stats(self, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Get inbox statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        base_condition = "1=1"
        params = []
        if user_id:
            base_condition = "to_user_id = ?"
            params.append(user_id)

        # Total pending
        cursor.execute(f"""
            SELECT COUNT(*) FROM handoffs
            WHERE {base_condition} AND status = 'pending'
        """, params)
        pending = cursor.fetchone()[0]

        # By priority (pending only)
        cursor.execute(f"""
            SELECT priority, COUNT(*) FROM handoffs
            WHERE {base_condition} AND status = 'pending'
            GROUP BY priority
        """, params)
        by_priority = {row[0]: row[1] for row in cursor.fetchall()}

        # Overdue (past SLA)
        now = datetime.utcnow().isoformat()
        cursor.execute(f"""
            SELECT COUNT(*) FROM handoffs
            WHERE {base_condition} AND status = 'pending'
            AND sla_deadline_at IS NOT NULL AND sla_deadline_at < ?
        """, params + [now])
        overdue = cursor.fetchone()[0]

        # Accepted today
        today = datetime.utcnow().date().isoformat()
        cursor.execute(f"""
            SELECT COUNT(*) FROM handoffs
            WHERE {base_condition} AND status = 'accepted'
            AND DATE(accepted_at) = ?
        """, params + [today])
        accepted_today = cursor.fetchone()[0]

        # Rejected today
        cursor.execute(f"""
            SELECT COUNT(*) FROM handoffs
            WHERE {base_condition} AND status = 'rejected'
            AND DATE(rejected_at) = ?
        """, params + [today])
        rejected_today = cursor.fetchone()[0]

        # Average response time (accepted handoffs)
        cursor.execute(f"""
            SELECT AVG(
                (julianday(accepted_at) - julianday(created_at)) * 24 * 60
            ) as avg_minutes
            FROM handoffs
            WHERE {base_condition} AND status = 'accepted' AND accepted_at IS NOT NULL
        """, params)
        avg_row = cursor.fetchone()
        avg_response_minutes = avg_row[0] if avg_row[0] else 0

        conn.close()

        return {
            "pending": pending,
            "by_priority": by_priority,
            "overdue": overdue,
            "accepted_today": accepted_today,
            "rejected_today": rejected_today,
            "avg_response_minutes": round(avg_response_minutes, 1)
        }

    def list_handoffs_for_lead(self, lead_id: str) -> List[Dict[str, Any]]:
        """Get all handoffs for a lead"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM handoffs
            WHERE lead_id = ?
            ORDER BY created_at DESC
        """, (lead_id,))

        handoffs = []
        for row in cursor.fetchall():
            handoff = dict(row)
            if handoff.get('context'):
                try:
                    handoff['context'] = json.loads(handoff['context'])
                except:
                    pass
            handoffs.append(handoff)

        conn.close()
        return handoffs

    # ========================================================================
    # AUTO OPERATIONS
    # ========================================================================

    def check_expired_handoffs(self) -> List[Dict[str, Any]]:
        """Check for expired handoffs and mark them"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        # Find pending handoffs past SLA with no action
        cursor.execute("""
            SELECT * FROM handoffs
            WHERE status = 'pending'
            AND sla_deadline_at IS NOT NULL
            AND sla_deadline_at < ?
        """, (now,))

        expired = []
        for row in cursor.fetchall():
            handoff = dict(row)

            # Mark as expired
            cursor.execute("""
                UPDATE handoffs
                SET status = 'expired', updated_at = ?
                WHERE id = ?
            """, (now, handoff['id']))

            # Update lead
            cursor.execute("""
                UPDATE leads
                SET handoff_status = 'expired', updated_at = ?
                WHERE id = ?
            """, (now, handoff['lead_id']))

            expired.append(handoff)
            logger.warning(f"Handoff {handoff['id']} expired")

        conn.commit()
        conn.close()

        return expired

    def reassign_expired_handoffs(
        self,
        fallback_user_id: int
    ) -> List[Dict[str, Any]]:
        """Reassign expired handoffs to fallback user"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        now = datetime.utcnow()

        cursor.execute("""
            SELECT * FROM handoffs
            WHERE status = 'expired'
        """)

        reassigned = []
        for row in cursor.fetchall():
            handoff = dict(row)

            # Create new handoff
            new_deadline = now + timedelta(hours=4)

            cursor.execute("""
                INSERT INTO handoffs
                (lead_id, from_user_id, to_user_id, status, priority,
                 reason, context, notes, sla_deadline_at, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', 'high', ?, ?, ?, ?, ?, ?)
            """, (
                handoff['lead_id'],
                handoff['to_user_id'],  # Previous assignee becomes sender
                fallback_user_id,
                f"Reassigned from expired handoff #{handoff['id']}",
                handoff['context'],
                None,
                new_deadline.isoformat(),
                now.isoformat(),
                now.isoformat()
            ))

            # Update lead
            cursor.execute("""
                UPDATE leads
                SET handoff_status = 'pending',
                    handoff_to = ?,
                    updated_at = ?
                WHERE id = ?
            """, (fallback_user_id, now.isoformat(), handoff['lead_id']))

            reassigned.append({
                "original_handoff_id": handoff['id'],
                "new_handoff_id": cursor.lastrowid,
                "lead_id": handoff['lead_id'],
                "reassigned_to": fallback_user_id
            })

        conn.commit()
        conn.close()

        return reassigned

    # ========================================================================
    # BATCH OPERATIONS
    # ========================================================================

    def bulk_handoff(
        self,
        lead_ids: List[str],
        to_user_id: int,
        reason: Optional[str] = None,
        priority: str = "medium",
        from_user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Create handoffs for multiple leads"""
        created = 0
        failed = 0
        errors = []

        for lead_id in lead_ids:
            data = HandoffCreate(
                lead_id=lead_id,
                to_user_id=to_user_id,
                reason=reason,
                priority=priority
            )

            result, message = self.create_handoff(data, from_user_id)
            if result:
                created += 1
            else:
                failed += 1
                errors.append({"lead_id": lead_id, "error": message})

        return {
            "created": created,
            "failed": failed,
            "errors": errors
        }


# Singleton
_handoff_service: Optional[HandoffService] = None


def get_handoff_service() -> HandoffService:
    """Get handoff service singleton"""
    global _handoff_service
    if _handoff_service is None:
        _handoff_service = HandoffService()
    return _handoff_service
