# services/leads/engine/routing.py
"""
Routing & SLA Service

Manages lead routing rules, owner assignment, and SLA enforcement.
"""

import json
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple

from .models import (
    RoutingRuleCreate, RoutingRuleUpdate,
    SLAConfigCreate, SLAConfigUpdate,
    RoutingActionType
)

logger = logging.getLogger(__name__)

from app.db.db import DB_PATH


class RoutingService:
    """Service for routing and SLA management"""

    # ========================================================================
    # ROUTING RULES CRUD
    # ========================================================================

    def create_routing_rule(
        self,
        data: RoutingRuleCreate,
        created_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Create a routing rule"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()
            conditions_json = json.dumps(data.conditions)
            action_params_json = json.dumps(data.action_params) if data.action_params else None

            cursor.execute("""
                INSERT INTO routing_rules
                (name, description, priority, conditions, action_type, action_params,
                 is_active, created_at, updated_at, created_by)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """, (
                data.name,
                data.description,
                data.priority,
                conditions_json,
                data.action_type.value,
                action_params_json,
                now,
                now,
                created_by
            ))

            rule_id = cursor.lastrowid
            conn.commit()

            logger.info(f"Created routing rule {rule_id}")
            return self.get_routing_rule(rule_id), "Routing rule created"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error creating routing rule: {e}")
            return None, str(e)
        finally:
            conn.close()

    def get_routing_rule(self, rule_id: int) -> Optional[Dict[str, Any]]:
        """Get routing rule by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM routing_rules WHERE id = ?", (rule_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        rule = dict(row)
        if rule.get('conditions'):
            try:
                rule['conditions'] = json.loads(rule['conditions'])
            except:
                pass
        if rule.get('action_params'):
            try:
                rule['action_params'] = json.loads(rule['action_params'])
            except:
                pass

        return rule

    def update_routing_rule(
        self,
        rule_id: int,
        data: RoutingRuleUpdate
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update a routing rule"""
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

            if data.priority is not None:
                fields.append("priority = ?")
                values.append(data.priority)

            if data.conditions is not None:
                fields.append("conditions = ?")
                values.append(json.dumps(data.conditions))

            if data.action_type is not None:
                fields.append("action_type = ?")
                values.append(data.action_type.value)

            if data.action_params is not None:
                fields.append("action_params = ?")
                values.append(json.dumps(data.action_params))

            if data.is_active is not None:
                fields.append("is_active = ?")
                values.append(1 if data.is_active else 0)

            if not fields:
                return self.get_routing_rule(rule_id), "No changes"

            fields.append("updated_at = ?")
            values.append(datetime.utcnow().isoformat())
            values.append(rule_id)

            query = f"UPDATE routing_rules SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)

            conn.commit()
            return self.get_routing_rule(rule_id), "Routing rule updated"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def delete_routing_rule(self, rule_id: int) -> bool:
        """Delete a routing rule"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM routing_rules WHERE id = ?", (rule_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        return affected > 0

    def list_routing_rules(
        self,
        is_active: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List routing rules"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        if is_active is not None:
            conditions.append("is_active = ?")
            params.append(1 if is_active else 0)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        cursor.execute(f"SELECT COUNT(*) FROM routing_rules WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        query = f"""
            SELECT * FROM routing_rules
            WHERE {where_clause}
            ORDER BY priority DESC, created_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        rules = []
        for row in cursor.fetchall():
            rule = dict(row)
            if rule.get('conditions'):
                try:
                    rule['conditions'] = json.loads(rule['conditions'])
                except:
                    pass
            if rule.get('action_params'):
                try:
                    rule['action_params'] = json.loads(rule['action_params'])
                except:
                    pass
            rules.append(rule)

        conn.close()

        return {
            "items": rules,
            "total": total,
            "limit": limit,
            "offset": offset
        }

    # ========================================================================
    # SLA CONFIG CRUD
    # ========================================================================

    def create_sla_config(
        self,
        data: SLAConfigCreate,
        created_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Create an SLA configuration"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()
            conditions_json = json.dumps(data.conditions) if data.conditions else None

            cursor.execute("""
                INSERT INTO sla_configs
                (name, description, conditions, response_time_minutes,
                 escalation_time_minutes, escalation_to, auto_reassign,
                 is_active, created_at, updated_at, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """, (
                data.name,
                data.description,
                conditions_json,
                data.response_time_minutes,
                data.escalation_time_minutes,
                data.escalation_to,
                1 if data.auto_reassign else 0,
                now,
                now,
                created_by
            ))

            sla_id = cursor.lastrowid
            conn.commit()

            logger.info(f"Created SLA config {sla_id}")
            return self.get_sla_config(sla_id), "SLA config created"

        except Exception as e:
            conn.rollback()
            logger.error(f"Error creating SLA config: {e}")
            return None, str(e)
        finally:
            conn.close()

    def get_sla_config(self, sla_id: int) -> Optional[Dict[str, Any]]:
        """Get SLA config by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM sla_configs WHERE id = ?", (sla_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        sla = dict(row)
        if sla.get('conditions'):
            try:
                sla['conditions'] = json.loads(sla['conditions'])
            except:
                pass

        return sla

    def update_sla_config(
        self,
        sla_id: int,
        data: SLAConfigUpdate
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update an SLA configuration"""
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

            if data.conditions is not None:
                fields.append("conditions = ?")
                values.append(json.dumps(data.conditions))

            if data.response_time_minutes is not None:
                fields.append("response_time_minutes = ?")
                values.append(data.response_time_minutes)

            if data.escalation_time_minutes is not None:
                fields.append("escalation_time_minutes = ?")
                values.append(data.escalation_time_minutes)

            if data.escalation_to is not None:
                fields.append("escalation_to = ?")
                values.append(data.escalation_to)

            if data.auto_reassign is not None:
                fields.append("auto_reassign = ?")
                values.append(1 if data.auto_reassign else 0)

            if data.is_active is not None:
                fields.append("is_active = ?")
                values.append(1 if data.is_active else 0)

            if not fields:
                return self.get_sla_config(sla_id), "No changes"

            fields.append("updated_at = ?")
            values.append(datetime.utcnow().isoformat())
            values.append(sla_id)

            query = f"UPDATE sla_configs SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)

            conn.commit()
            return self.get_sla_config(sla_id), "SLA config updated"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def delete_sla_config(self, sla_id: int) -> bool:
        """Delete an SLA configuration"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM sla_configs WHERE id = ?", (sla_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        return affected > 0

    def list_sla_configs(
        self,
        is_active: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List SLA configurations"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        conditions = []
        params = []

        if is_active is not None:
            conditions.append("is_active = ?")
            params.append(1 if is_active else 0)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        cursor.execute(f"SELECT COUNT(*) FROM sla_configs WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        query = f"""
            SELECT * FROM sla_configs
            WHERE {where_clause}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        slas = []
        for row in cursor.fetchall():
            sla = dict(row)
            if sla.get('conditions'):
                try:
                    sla['conditions'] = json.loads(sla['conditions'])
                except:
                    pass
            slas.append(sla)

        conn.close()

        return {
            "items": slas,
            "total": total,
            "limit": limit,
            "offset": offset
        }

    # ========================================================================
    # ROUTING LOGIC
    # ========================================================================

    def route_lead(
        self,
        lead: Dict[str, Any]
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Route a lead based on matching rules"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get active rules ordered by priority
        cursor.execute("""
            SELECT * FROM routing_rules
            WHERE is_active = 1
            ORDER BY priority DESC
        """)

        for row in cursor.fetchall():
            rule = dict(row)
            conditions = {}
            if rule.get('conditions'):
                try:
                    conditions = json.loads(rule['conditions'])
                except:
                    continue

            if self._matches_conditions(lead, conditions):
                # Apply rule action
                result = self._apply_routing_action(lead, rule)
                conn.close()
                return result, f"Routed by rule: {rule['name']}"

        conn.close()
        return None, "No matching routing rule"

    def _matches_conditions(
        self,
        lead: Dict[str, Any],
        conditions: Dict[str, Any]
    ) -> bool:
        """Check if lead matches routing conditions"""
        # Source matching
        if 'sources' in conditions:
            if lead.get('source') not in conditions['sources']:
                return False

        # Country matching
        if 'countries' in conditions:
            if lead.get('country') not in conditions['countries']:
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

        # Pool matching
        if 'pools' in conditions:
            if lead.get('routing_pool') not in conditions['pools']:
                return False

        return True

    def _apply_routing_action(
        self,
        lead: Dict[str, Any],
        rule: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Apply routing action to lead"""
        action_type = rule['action_type']
        action_params = {}
        if rule.get('action_params'):
            try:
                action_params = json.loads(rule['action_params'])
            except:
                pass

        result = {
            "rule_id": rule['id'],
            "rule_name": rule['name'],
            "action_type": action_type,
            "lead_id": lead['id']
        }

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        now = datetime.utcnow().isoformat()

        try:
            if action_type == RoutingActionType.ASSIGN_USER.value:
                user_id = action_params.get('user_id')
                if user_id:
                    cursor.execute("""
                        UPDATE leads SET owner_id = ?, updated_at = ?
                        WHERE id = ?
                    """, (user_id, now, lead['id']))
                    result['assigned_to'] = user_id

            elif action_type == RoutingActionType.ASSIGN_POOL.value:
                pool = action_params.get('pool')
                if pool:
                    cursor.execute("""
                        UPDATE leads SET routing_pool = ?, updated_at = ?
                        WHERE id = ?
                    """, (pool, now, lead['id']))
                    result['pool'] = pool

            elif action_type == RoutingActionType.ROUND_ROBIN.value:
                user_ids = action_params.get('user_ids', [])
                if user_ids:
                    # Get last assigned user for this rule
                    cursor.execute("""
                        SELECT owner_id FROM leads
                        WHERE owner_id IN ({})
                        ORDER BY updated_at DESC LIMIT 1
                    """.format(','.join('?' * len(user_ids))), user_ids)

                    last_row = cursor.fetchone()
                    last_user = last_row[0] if last_row else None

                    # Find next user in rotation
                    if last_user and last_user in user_ids:
                        idx = user_ids.index(last_user)
                        next_user = user_ids[(idx + 1) % len(user_ids)]
                    else:
                        next_user = user_ids[0]

                    cursor.execute("""
                        UPDATE leads SET owner_id = ?, updated_at = ?
                        WHERE id = ?
                    """, (next_user, now, lead['id']))
                    result['assigned_to'] = next_user

            elif action_type == RoutingActionType.LEAST_LOADED.value:
                user_ids = action_params.get('user_ids', [])
                if user_ids:
                    # Count open leads per user
                    placeholders = ','.join('?' * len(user_ids))
                    cursor.execute(f"""
                        SELECT owner_id, COUNT(*) as load
                        FROM leads
                        WHERE owner_id IN ({placeholders})
                        AND status NOT IN ('converted', 'lost', 'dnc')
                        GROUP BY owner_id
                    """, user_ids)

                    loads = {row[0]: row[1] for row in cursor.fetchall()}

                    # Find user with least load
                    min_load = float('inf')
                    selected_user = user_ids[0]
                    for uid in user_ids:
                        load = loads.get(uid, 0)
                        if load < min_load:
                            min_load = load
                            selected_user = uid

                    cursor.execute("""
                        UPDATE leads SET owner_id = ?, updated_at = ?
                        WHERE id = ?
                    """, (selected_user, now, lead['id']))
                    result['assigned_to'] = selected_user

            conn.commit()

        except Exception as e:
            conn.rollback()
            result['error'] = str(e)
        finally:
            conn.close()

        return result

    # ========================================================================
    # SLA ENFORCEMENT
    # ========================================================================

    def apply_sla_to_lead(
        self,
        lead: Dict[str, Any]
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Apply matching SLA config to a lead"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get active SLA configs
        cursor.execute("SELECT * FROM sla_configs WHERE is_active = 1")

        for row in cursor.fetchall():
            sla = dict(row)
            conditions = {}
            if sla.get('conditions'):
                try:
                    conditions = json.loads(sla['conditions'])
                except:
                    continue

            if not conditions or self._matches_conditions(lead, conditions):
                # Apply SLA
                deadline = datetime.utcnow() + timedelta(
                    minutes=sla['response_time_minutes']
                )

                cursor.execute("""
                    UPDATE leads
                    SET sla_deadline_at = ?, updated_at = ?
                    WHERE id = ?
                """, (deadline.isoformat(), datetime.utcnow().isoformat(), lead['id']))

                conn.commit()
                conn.close()

                return {
                    "sla_id": sla['id'],
                    "sla_name": sla['name'],
                    "deadline": deadline.isoformat(),
                    "response_time_minutes": sla['response_time_minutes']
                }, f"SLA applied: {sla['name']}"

        conn.close()
        return None, "No matching SLA config"

    def check_sla_breaches(self) -> List[Dict[str, Any]]:
        """Check for SLA breaches and flag leads"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        # Find leads past SLA deadline that aren't flagged
        cursor.execute("""
            SELECT * FROM leads
            WHERE sla_deadline_at IS NOT NULL
            AND sla_deadline_at < ?
            AND sla_breached = 0
            AND status NOT IN ('converted', 'lost', 'dnc')
        """, (now,))

        breached_leads = []
        for row in cursor.fetchall():
            lead = dict(row)

            # Flag as breached
            cursor.execute("""
                UPDATE leads SET sla_breached = 1, updated_at = ?
                WHERE id = ?
            """, (now, lead['id']))

            breached_leads.append(lead)
            logger.warning(f"SLA breached for lead {lead['id']}")

        conn.commit()
        conn.close()

        return breached_leads

    def get_sla_breached_leads(
        self,
        owner_id: Optional[int] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Get leads with breached SLAs"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        query = """
            SELECT * FROM leads
            WHERE sla_breached = 1
            AND status NOT IN ('converted', 'lost', 'dnc')
        """
        params = []

        if owner_id:
            query += " AND owner_id = ?"
            params.append(owner_id)

        query += " ORDER BY sla_deadline_at LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)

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

    def auto_reassign_breached_leads(self) -> List[Dict[str, Any]]:
        """Auto-reassign leads with breached SLAs (if configured)"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get SLA configs with auto_reassign enabled
        cursor.execute("""
            SELECT * FROM sla_configs
            WHERE is_active = 1 AND auto_reassign = 1
        """)

        reassigned = []

        for sla_row in cursor.fetchall():
            sla = dict(sla_row)
            escalation_to = sla.get('escalation_to')

            if not escalation_to:
                continue

            # Get breached leads for this SLA (simplified - in practice, track SLA per lead)
            cursor.execute("""
                SELECT * FROM leads
                WHERE sla_breached = 1
                AND status NOT IN ('converted', 'lost', 'dnc')
            """)

            for lead_row in cursor.fetchall():
                lead = dict(lead_row)

                # Reassign
                cursor.execute("""
                    UPDATE leads
                    SET owner_id = ?, sla_breached = 0, updated_at = ?
                    WHERE id = ?
                """, (escalation_to, datetime.utcnow().isoformat(), lead['id']))

                reassigned.append({
                    "lead_id": lead['id'],
                    "reassigned_to": escalation_to,
                    "sla_name": sla['name']
                })

                logger.info(f"Auto-reassigned lead {lead['id']} to {escalation_to}")

        conn.commit()
        conn.close()

        return reassigned


# Singleton
_routing_service: Optional[RoutingService] = None


def get_routing_service() -> RoutingService:
    """Get routing service singleton"""
    global _routing_service
    if _routing_service is None:
        _routing_service = RoutingService()
    return _routing_service
