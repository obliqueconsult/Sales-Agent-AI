# services/leads/engine/playbooks.py
"""
Playbook Service

Manages maturation playbooks - automated sequences of actions
to nurture leads through the funnel.
"""

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple

from .models import (
    PlaybookCreate, PlaybookUpdate, PlaybookStepCreate,
    PlaybookTrigger, ActionType, Channel
)

logger = logging.getLogger(__name__)

# Database path
from app.db.db import DB_PATH


class PlaybookService:
    """Service for managing playbooks and their execution"""

    # ========================================================================
    # PLAYBOOK CRUD
    # ========================================================================

    def create_playbook(
        self,
        data: PlaybookCreate,
        created_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Create a new playbook with steps"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        try:
            playbook_id = str(uuid.uuid4())
            now = datetime.utcnow().isoformat()

            # Insert playbook
            trigger_conditions = json.dumps(data.trigger_conditions) if data.trigger_conditions else None

            cursor.execute("""
                INSERT INTO playbooks
                (id, name, description, trigger_conditions, is_active, priority, created_at, updated_at, created_by)
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
            """, (
                playbook_id,
                data.name,
                data.description,
                trigger_conditions,
                data.priority,
                now,
                now,
                created_by
            ))

            # Insert steps
            for step in data.steps:
                conditions_json = json.dumps(step.conditions) if step.conditions else None
                cursor.execute("""
                    INSERT INTO playbook_steps
                    (playbook_id, step_order, action_type, channel, template_id,
                     delay_minutes, delay_type, conditions, fallback_action, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    playbook_id,
                    step.step_order,
                    step.action_type.value,
                    step.channel.value if step.channel else None,
                    step.template_id,
                    step.delay_minutes,
                    step.delay_type,
                    conditions_json,
                    step.fallback_action,
                    now
                ))

            conn.commit()
            logger.info(f"Created playbook {playbook_id} with {len(data.steps)} steps")

            playbook = self.get_playbook(playbook_id)
            return playbook, "Playbook created successfully"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error creating playbook: {e}")
            return None, str(e)
        finally:
            conn.close()

    def get_playbook(self, playbook_id: str) -> Optional[Dict[str, Any]]:
        """Get playbook by ID with steps"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM playbooks WHERE id = ?", (playbook_id,))
        row = cursor.fetchone()

        if not row:
            conn.close()
            return None

        playbook = dict(row)

        # Parse trigger_conditions
        if playbook.get('trigger_conditions'):
            try:
                playbook['trigger_conditions'] = json.loads(playbook['trigger_conditions'])
            except:
                pass

        # Get steps
        cursor.execute("""
            SELECT * FROM playbook_steps
            WHERE playbook_id = ?
            ORDER BY step_order
        """, (playbook_id,))

        steps = []
        for step_row in cursor.fetchall():
            step = dict(step_row)
            if step.get('conditions'):
                try:
                    step['conditions'] = json.loads(step['conditions'])
                except:
                    pass
            steps.append(step)

        playbook['steps'] = steps
        conn.close()

        return playbook

    def update_playbook(
        self,
        playbook_id: str,
        data: PlaybookUpdate
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update a playbook"""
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

            if data.trigger_conditions is not None:
                fields.append("trigger_conditions = ?")
                values.append(json.dumps(data.trigger_conditions))

            if data.priority is not None:
                fields.append("priority = ?")
                values.append(data.priority)

            if data.is_active is not None:
                fields.append("is_active = ?")
                values.append(1 if data.is_active else 0)

            if not fields:
                return self.get_playbook(playbook_id), "No changes"

            fields.append("updated_at = ?")
            values.append(datetime.utcnow().isoformat())
            values.append(playbook_id)

            query = f"UPDATE playbooks SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)

            conn.commit()
            logger.info(f"Updated playbook {playbook_id}")

            return self.get_playbook(playbook_id), "Playbook updated"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error updating playbook: {e}")
            return None, str(e)
        finally:
            conn.close()

    def delete_playbook(self, playbook_id: str) -> bool:
        """Delete a playbook and its steps"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM playbooks WHERE id = ?", (playbook_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        if affected > 0:
            logger.info(f"Deleted playbook {playbook_id}")

        return affected > 0

    def list_playbooks(
        self,
        is_active: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List playbooks with pagination"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        if is_active is not None:
            conditions.append("is_active = ?")
            params.append(1 if is_active else 0)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Get total
        cursor.execute(f"SELECT COUNT(*) FROM playbooks WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        # Get items
        query = f"""
            SELECT * FROM playbooks
            WHERE {where_clause}
            ORDER BY priority DESC, created_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        playbooks = []
        for row in cursor.fetchall():
            playbook = dict(row)
            if playbook.get('trigger_conditions'):
                try:
                    playbook['trigger_conditions'] = json.loads(playbook['trigger_conditions'])
                except:
                    pass

            # Get step count
            cursor.execute(
                "SELECT COUNT(*) FROM playbook_steps WHERE playbook_id = ?",
                (playbook['id'],)
            )
            playbook['step_count'] = cursor.fetchone()[0]
            playbooks.append(playbook)

        conn.close()

        return {
            "items": playbooks,
            "total": total,
            "limit": limit,
            "offset": offset
        }

    # ========================================================================
    # STEP MANAGEMENT
    # ========================================================================

    def add_step(
        self,
        playbook_id: str,
        step: PlaybookStepCreate
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Add a step to a playbook"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            conditions_json = json.dumps(step.conditions) if step.conditions else None
            now = datetime.utcnow().isoformat()

            cursor.execute("""
                INSERT INTO playbook_steps
                (playbook_id, step_order, action_type, channel, template_id,
                 delay_minutes, delay_type, conditions, fallback_action, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                playbook_id,
                step.step_order,
                step.action_type.value,
                step.channel.value if step.channel else None,
                step.template_id,
                step.delay_minutes,
                step.delay_type,
                conditions_json,
                step.fallback_action,
                now
            ))

            # Update playbook timestamp
            cursor.execute(
                "UPDATE playbooks SET updated_at = ? WHERE id = ?",
                (now, playbook_id)
            )

            conn.commit()
            return self.get_playbook(playbook_id), "Step added"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error adding step: {e}")
            return None, str(e)
        finally:
            conn.close()

    def remove_step(self, playbook_id: str, step_order: int) -> bool:
        """Remove a step from a playbook"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM playbook_steps
            WHERE playbook_id = ? AND step_order = ?
        """, (playbook_id, step_order))

        affected = cursor.rowcount

        if affected > 0:
            # Reorder remaining steps
            cursor.execute("""
                UPDATE playbook_steps
                SET step_order = step_order - 1
                WHERE playbook_id = ? AND step_order > ?
            """, (playbook_id, step_order))

            cursor.execute(
                "UPDATE playbooks SET updated_at = ? WHERE id = ?",
                (datetime.utcnow().isoformat(), playbook_id)
            )

        conn.commit()
        conn.close()

        return affected > 0

    def reorder_steps(
        self,
        playbook_id: str,
        step_orders: List[int]
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Reorder steps in a playbook"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            # Get current steps
            cursor.execute(
                "SELECT id FROM playbook_steps WHERE playbook_id = ? ORDER BY step_order",
                (playbook_id,)
            )
            step_ids = [row[0] for row in cursor.fetchall()]

            if len(step_orders) != len(step_ids):
                return None, "Step count mismatch"

            # Update step orders
            for new_order, step_id in enumerate(step_ids, start=1):
                if new_order <= len(step_orders):
                    cursor.execute(
                        "UPDATE playbook_steps SET step_order = ? WHERE id = ?",
                        (step_orders[new_order - 1], step_id)
                    )

            cursor.execute(
                "UPDATE playbooks SET updated_at = ? WHERE id = ?",
                (datetime.utcnow().isoformat(), playbook_id)
            )

            conn.commit()
            return self.get_playbook(playbook_id), "Steps reordered"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    # ========================================================================
    # PLAYBOOK EXECUTION
    # ========================================================================

    def assign_playbook_to_lead(
        self,
        lead_id: str,
        playbook_id: str
    ) -> Tuple[bool, str]:
        """Assign a playbook to a lead"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()

            cursor.execute("""
                UPDATE leads
                SET assigned_playbook_id = ?,
                    playbook_step = 0,
                    playbook_started_at = ?,
                    updated_at = ?
                WHERE id = ?
            """, (playbook_id, now, now, lead_id))

            if cursor.rowcount == 0:
                return False, "Lead not found"

            conn.commit()
            logger.info(f"Assigned playbook {playbook_id} to lead {lead_id}")
            return True, "Playbook assigned"

        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def advance_playbook_step(
        self,
        lead_id: str
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Advance lead to next playbook step"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        try:
            # Get current lead state
            cursor.execute("""
                SELECT assigned_playbook_id, playbook_step
                FROM leads WHERE id = ?
            """, (lead_id,))

            lead = cursor.fetchone()
            if not lead:
                return None, "Lead not found"

            if not lead['assigned_playbook_id']:
                return None, "No playbook assigned"

            current_step = lead['playbook_step']
            playbook_id = lead['assigned_playbook_id']

            # Get next step
            cursor.execute("""
                SELECT * FROM playbook_steps
                WHERE playbook_id = ? AND step_order = ?
            """, (playbook_id, current_step + 1))

            next_step = cursor.fetchone()

            if not next_step:
                # Playbook complete
                cursor.execute("""
                    UPDATE leads
                    SET assigned_playbook_id = NULL,
                        playbook_step = 0,
                        next_action_type = NULL,
                        next_action_at = NULL,
                        updated_at = ?
                    WHERE id = ?
                """, (datetime.utcnow().isoformat(), lead_id))
                conn.commit()
                return {"completed": True}, "Playbook completed"

            # Calculate next action time
            delay_minutes = next_step['delay_minutes']
            next_action_at = datetime.utcnow() + timedelta(minutes=delay_minutes)

            # Update lead
            cursor.execute("""
                UPDATE leads
                SET playbook_step = ?,
                    next_action_type = ?,
                    next_action_at = ?,
                    next_action_reason = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                current_step + 1,
                next_step['action_type'],
                next_action_at.isoformat(),
                f"Playbook step {current_step + 1}",
                datetime.utcnow().isoformat(),
                lead_id
            ))

            conn.commit()

            step_data = dict(next_step)
            if step_data.get('conditions'):
                try:
                    step_data['conditions'] = json.loads(step_data['conditions'])
                except:
                    pass

            return step_data, "Advanced to next step"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def get_current_step(self, lead_id: str) -> Optional[Dict[str, Any]]:
        """Get current playbook step for a lead"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT l.assigned_playbook_id, l.playbook_step,
                   ps.action_type, ps.channel, ps.template_id,
                   ps.delay_minutes, ps.conditions
            FROM leads l
            LEFT JOIN playbook_steps ps ON ps.playbook_id = l.assigned_playbook_id
                AND ps.step_order = l.playbook_step
            WHERE l.id = ?
        """, (lead_id,))

        row = cursor.fetchone()
        conn.close()

        if not row or not row['assigned_playbook_id']:
            return None

        step = dict(row)
        if step.get('conditions'):
            try:
                step['conditions'] = json.loads(step['conditions'])
            except:
                pass

        return step

    # ========================================================================
    # TRIGGER MATCHING
    # ========================================================================

    def find_matching_playbook(
        self,
        lead: Dict[str, Any],
        trigger_type: PlaybookTrigger
    ) -> Optional[Dict[str, Any]]:
        """Find a playbook that matches the lead and trigger type"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get active playbooks ordered by priority
        cursor.execute("""
            SELECT * FROM playbooks
            WHERE is_active = 1
            ORDER BY priority DESC
        """)

        for row in cursor.fetchall():
            playbook = dict(row)

            conditions = {}
            if playbook.get('trigger_conditions'):
                try:
                    conditions = json.loads(playbook['trigger_conditions'])
                except:
                    continue

            # Check trigger type
            if conditions.get('trigger_type') != trigger_type.value:
                continue

            # Check conditions
            if self._matches_conditions(lead, conditions):
                conn.close()
                return self.get_playbook(playbook['id'])

        conn.close()
        return None

    def _matches_conditions(
        self,
        lead: Dict[str, Any],
        conditions: Dict[str, Any]
    ) -> bool:
        """Check if lead matches playbook conditions"""
        # Source matching
        if 'sources' in conditions:
            if lead.get('source') not in conditions['sources']:
                return False

        # Tag matching
        if 'tags' in conditions:
            lead_tags = lead.get('tags') or []
            if isinstance(lead_tags, str):
                try:
                    lead_tags = json.loads(lead_tags)
                except:
                    lead_tags = []
            if not any(tag in lead_tags for tag in conditions['tags']):
                return False

        # Score threshold
        if 'min_score' in conditions:
            if (lead.get('maturity_score') or 0) < conditions['min_score']:
                return False

        # Stage matching
        if 'stages' in conditions:
            if lead.get('maturity_stage') not in conditions['stages']:
                return False

        # Country matching
        if 'countries' in conditions:
            if lead.get('country') not in conditions['countries']:
                return False

        return True

    def get_leads_due_for_action(
        self,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Get leads with pending playbook actions"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        cursor.execute("""
            SELECT l.*, ps.action_type as step_action_type,
                   ps.channel as step_channel, ps.template_id as step_template_id
            FROM leads l
            INNER JOIN playbook_steps ps ON ps.playbook_id = l.assigned_playbook_id
                AND ps.step_order = l.playbook_step
            WHERE l.assigned_playbook_id IS NOT NULL
                AND l.next_action_at IS NOT NULL
                AND l.next_action_at <= ?
                AND l.status NOT IN ('converted', 'lost', 'dnc')
            ORDER BY l.next_action_at
            LIMIT ?
        """, (now, limit))

        leads = []
        for row in cursor.fetchall():
            lead = dict(row)
            if lead.get('tags'):
                try:
                    lead['tags'] = json.loads(lead['tags'])
                except:
                    pass
            leads.append(lead)

        conn.close()
        return leads


# Singleton
_playbook_service: Optional[PlaybookService] = None


def get_playbook_service() -> PlaybookService:
    """Get playbook service singleton"""
    global _playbook_service
    if _playbook_service is None:
        _playbook_service = PlaybookService()
    return _playbook_service
