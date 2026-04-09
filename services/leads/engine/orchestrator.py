# services/leads/engine/orchestrator.py
"""
Leads Engine Orchestrator

The main engine that orchestrates lead maturation:
- Evaluates leads for next best action (NBA)
- Enforces policies before any action
- Integrates with LLM for intelligent decisions
- Logs all decisions for audit
"""

import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple

from .models import (
    EngineDecision, PolicyCheckResult, LeadState,
    ActionType, Channel, MaturityStage, HandoffStatus,
    PlaybookTrigger
)
from .playbooks import get_playbook_service
from .routing import get_routing_service
from .assets import get_asset_service
from .handoffs import get_handoff_service, HandoffCreate
from .policies import get_policy_service

logger = logging.getLogger(__name__)

from app.db.db import DB_PATH

# Optional: LLM integration
try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False


class LeadsEngine:
    """Main orchestrator for lead maturation engine"""

    def __init__(self):
        self.playbook_service = get_playbook_service()
        self.routing_service = get_routing_service()
        self.asset_service = get_asset_service()
        self.handoff_service = get_handoff_service()
        self.policy_service = get_policy_service()

        # LLM client
        self.llm_client = None
        self.llm_model = os.environ.get("LEADS_ENGINE_LLM_MODEL", "gpt-4o-mini")
        if OPENAI_AVAILABLE and os.environ.get("OPENAI_API_KEY"):
            self.llm_client = OpenAI()

    # ========================================================================
    # MAIN ENGINE METHODS
    # ========================================================================

    def process_lead(
        self,
        lead_id: str,
        trigger: str = "manual"
    ) -> EngineDecision:
        """
        Process a lead and determine next best action.

        Args:
            lead_id: Lead ID to process
            trigger: What triggered this processing (manual, scheduled, event)

        Returns:
            EngineDecision with action recommendation
        """
        start_time = time.time()

        # Get lead state
        lead = self._get_lead_state(lead_id)
        if not lead:
            return EngineDecision(
                lead_id=lead_id,
                decision_type="error",
                reason="Lead not found",
                blocked=True,
                blocked_reason="Lead not found"
            )

        # Determine preferred channel
        channel = self._determine_channel(lead)

        # Check all policies
        can_contact, policy_results, blocked_reason = self.policy_service.check_all_policies(
            lead, channel
        )

        if not can_contact:
            decision = EngineDecision(
                lead_id=lead_id,
                decision_type="blocked",
                reason=blocked_reason,
                policy_checks=policy_results,
                blocked=True,
                blocked_reason=blocked_reason
            )
            self._log_engine_run(lead_id, trigger, lead, decision, time.time() - start_time)
            return decision

        # Check if lead has active playbook
        if lead.get('assigned_playbook_id'):
            decision = self._process_playbook_step(lead, policy_results)
        else:
            # Determine NBA using scoring or LLM
            decision = self._determine_nba(lead, channel, policy_results)

        decision.execution_ms = int((time.time() - start_time) * 1000)
        self._log_engine_run(lead_id, trigger, lead, decision, time.time() - start_time)

        return decision

    def process_batch(
        self,
        limit: int = 100
    ) -> List[EngineDecision]:
        """Process batch of leads due for action"""
        # Get leads with pending actions
        leads = self.playbook_service.get_leads_due_for_action(limit)

        decisions = []
        for lead in leads:
            decision = self.process_lead(lead['id'], trigger="scheduled")
            decisions.append(decision)

        return decisions

    # ========================================================================
    # NBA DETERMINATION
    # ========================================================================

    def _determine_nba(
        self,
        lead: Dict[str, Any],
        channel: Channel,
        policy_results: List[PolicyCheckResult]
    ) -> EngineDecision:
        """Determine next best action for lead"""

        # Calculate composite score
        maturity_score = lead.get('maturity_score', 0)
        fit_score = lead.get('fit_score', 0)
        intent_score = lead.get('intent_score', 0)
        timing_score = lead.get('timing_score', 0)

        composite_score = (
            maturity_score * 0.3 +
            fit_score * 0.25 +
            intent_score * 0.25 +
            timing_score * 0.2
        )

        # Determine action based on stage and score
        stage = lead.get('maturity_stage', 'cold')
        call_attempts = lead.get('call_attempts', 0)
        msg_attempts = lead.get('msg_attempts', 0)

        # High score leads -> handoff
        if composite_score >= 80 and stage in ['warm', 'hot']:
            return EngineDecision(
                lead_id=lead['id'],
                decision_type="handoff",
                action=ActionType.HANDOFF,
                reason=f"High composite score ({composite_score:.1f}) - ready for sales",
                confidence=0.9,
                policy_checks=policy_results
            )

        # Hot leads with good timing -> call
        if stage == 'hot' and timing_score >= 60:
            return EngineDecision(
                lead_id=lead['id'],
                decision_type="engage",
                action=ActionType.CALL,
                channel=Channel.CALL,
                reason=f"Hot lead with good timing ({timing_score:.1f})",
                confidence=0.85,
                policy_checks=policy_results
            )

        # Warm leads -> multi-touch
        if stage == 'warm':
            if call_attempts < msg_attempts:
                return EngineDecision(
                    lead_id=lead['id'],
                    decision_type="engage",
                    action=ActionType.CALL,
                    channel=Channel.CALL,
                    reason="Warm lead - alternating to call",
                    confidence=0.75,
                    policy_checks=policy_results
                )
            else:
                return EngineDecision(
                    lead_id=lead['id'],
                    decision_type="engage",
                    action=ActionType.SMS,
                    channel=Channel.SMS,
                    reason="Warm lead - alternating to message",
                    confidence=0.75,
                    policy_checks=policy_results
                )

        # Warming leads -> nurture
        if stage == 'warming':
            # Find appropriate playbook
            playbook = self.playbook_service.find_matching_playbook(
                lead, PlaybookTrigger.ON_STAGE_CHANGE
            )
            if playbook:
                return EngineDecision(
                    lead_id=lead['id'],
                    decision_type="assign_playbook",
                    action=ActionType.WAIT,
                    reason=f"Assigning nurture playbook: {playbook['name']}",
                    confidence=0.8,
                    policy_checks=policy_results
                )

        # Cold leads -> initial outreach
        if stage == 'cold':
            if call_attempts == 0:
                return EngineDecision(
                    lead_id=lead['id'],
                    decision_type="engage",
                    action=ActionType.CALL,
                    channel=Channel.CALL,
                    reason="Cold lead - initial call attempt",
                    confidence=0.7,
                    policy_checks=policy_results
                )
            elif msg_attempts == 0:
                return EngineDecision(
                    lead_id=lead['id'],
                    decision_type="engage",
                    action=ActionType.SMS,
                    channel=Channel.SMS,
                    reason="Cold lead - follow-up message",
                    confidence=0.7,
                    policy_checks=policy_results
                )

        # Default: wait for more signals
        return EngineDecision(
            lead_id=lead['id'],
            decision_type="wait",
            action=ActionType.WAIT,
            scheduled_at=(datetime.utcnow() + timedelta(days=1)).isoformat(),
            reason="Insufficient signals - scheduling for tomorrow",
            confidence=0.5,
            policy_checks=policy_results
        )

    def _determine_nba_with_llm(
        self,
        lead: Dict[str, Any],
        channel: Channel,
        policy_results: List[PolicyCheckResult]
    ) -> EngineDecision:
        """Use LLM to determine next best action"""
        if not self.llm_client:
            return self._determine_nba(lead, channel, policy_results)

        prompt = self._build_llm_prompt(lead)

        try:
            response = self.llm_client.chat.completions.create(
                model=self.llm_model,
                messages=[
                    {"role": "system", "content": self._get_system_prompt()},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=500
            )

            llm_response = response.choices[0].message.content
            decision = self._parse_llm_response(lead['id'], llm_response, policy_results)
            decision.llm_reasoning = llm_response

            return decision

        except Exception as e:
            logger.error(f"LLM error: {e}")
            return self._determine_nba(lead, channel, policy_results)

    def _get_system_prompt(self) -> str:
        """Get system prompt for LLM"""
        return """You are a lead engagement strategist AI. Your job is to analyze lead data and recommend the next best action.

Consider:
1. Lead maturity stage (cold, warming, warm, hot)
2. Engagement scores (fit, intent, timing, reachability)
3. Previous contact attempts and responses
4. Time since last contact
5. Best channel for engagement

Output format (JSON):
{
    "action": "call|sms|whatsapp|email|wait|handoff",
    "reason": "Brief explanation",
    "confidence": 0.0-1.0,
    "timing": "now|later|tomorrow|next_week",
    "template_suggestion": "optional template name"
}

Be concise and action-oriented."""

    def _build_llm_prompt(self, lead: Dict[str, Any]) -> str:
        """Build prompt for LLM with lead data"""
        return f"""Analyze this lead and recommend the next best action:

Lead Profile:
- Name: {lead.get('full_name', 'Unknown')}
- Company: {lead.get('company', 'Unknown')}
- Stage: {lead.get('maturity_stage', 'cold')}
- Score: {lead.get('maturity_score', 0)}/100

Engagement History:
- Call attempts: {lead.get('call_attempts', 0)}
- Message attempts: {lead.get('msg_attempts', 0)}
- Last contacted: {lead.get('last_contacted_at', 'Never')}

Scores:
- Fit: {lead.get('fit_score', 0)}/100
- Intent: {lead.get('intent_score', 0)}/100
- Timing: {lead.get('timing_score', 0)}/100
- Reachability: {lead.get('reachability_score', 0)}/100

Current Status: {lead.get('status', 'new')}
Tags: {lead.get('tags', [])}

What should be the next action?"""

    def _parse_llm_response(
        self,
        lead_id: str,
        response: str,
        policy_results: List[PolicyCheckResult]
    ) -> EngineDecision:
        """Parse LLM response into EngineDecision"""
        try:
            # Extract JSON from response
            import re
            json_match = re.search(r'\{[^{}]+\}', response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())

                action_map = {
                    'call': ActionType.CALL,
                    'sms': ActionType.SMS,
                    'whatsapp': ActionType.WHATSAPP,
                    'email': ActionType.EMAIL,
                    'wait': ActionType.WAIT,
                    'handoff': ActionType.HANDOFF
                }

                channel_map = {
                    'call': Channel.CALL,
                    'sms': Channel.SMS,
                    'whatsapp': Channel.WHATSAPP,
                    'email': Channel.EMAIL
                }

                action_str = data.get('action', 'wait').lower()

                return EngineDecision(
                    lead_id=lead_id,
                    decision_type="llm_recommendation",
                    action=action_map.get(action_str, ActionType.WAIT),
                    channel=channel_map.get(action_str),
                    reason=data.get('reason', 'LLM recommendation'),
                    confidence=float(data.get('confidence', 0.7)),
                    policy_checks=policy_results
                )

        except Exception as e:
            logger.warning(f"Error parsing LLM response: {e}")

        # Fallback
        return EngineDecision(
            lead_id=lead_id,
            decision_type="llm_fallback",
            action=ActionType.WAIT,
            reason="Could not parse LLM response",
            confidence=0.5,
            policy_checks=policy_results
        )

    # ========================================================================
    # PLAYBOOK PROCESSING
    # ========================================================================

    def _process_playbook_step(
        self,
        lead: Dict[str, Any],
        policy_results: List[PolicyCheckResult]
    ) -> EngineDecision:
        """Process current playbook step for lead"""
        current_step = self.playbook_service.get_current_step(lead['id'])

        if not current_step:
            # Playbook complete or error
            return EngineDecision(
                lead_id=lead['id'],
                decision_type="playbook_complete",
                action=ActionType.WAIT,
                reason="Playbook completed or no current step",
                confidence=0.8,
                policy_checks=policy_results
            )

        action_type = ActionType(current_step['action_type'])
        channel = Channel(current_step['channel']) if current_step.get('channel') else None

        return EngineDecision(
            lead_id=lead['id'],
            decision_type="playbook_step",
            action=action_type,
            channel=channel,
            template_id=current_step.get('template_id'),
            reason=f"Playbook step {lead.get('playbook_step', 0)}",
            confidence=0.9,
            policy_checks=policy_results
        )

    # ========================================================================
    # HELPER METHODS
    # ========================================================================

    def _get_lead_state(self, lead_id: str) -> Optional[Dict[str, Any]]:
        """Get full lead state from database"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM leads WHERE id = ?", (lead_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        lead = dict(row)
        if lead.get('tags'):
            try:
                lead['tags'] = json.loads(lead['tags'])
            except:
                pass

        return lead

    def _determine_channel(self, lead: Dict[str, Any]) -> Channel:
        """Determine preferred channel for lead"""
        # Check WhatsApp availability
        if lead.get('whatsapp_enabled'):
            return Channel.WHATSAPP

        # Default to call for leads with phone
        if lead.get('phone'):
            return Channel.CALL

        # Email fallback
        if lead.get('email'):
            return Channel.EMAIL

        return Channel.SMS

    def _log_engine_run(
        self,
        lead_id: str,
        run_type: str,
        input_state: Dict[str, Any],
        decision: EngineDecision,
        execution_time: float
    ):
        """Log engine run for audit"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        policy_checks = [
            {"name": p.policy_name, "passed": p.passed, "reason": p.reason}
            for p in decision.policy_checks
        ]

        cursor.execute("""
            INSERT INTO lead_engine_runs
            (lead_id, run_type, input_state, decision, output_action,
             policy_checks, execution_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            lead_id,
            run_type,
            json.dumps({"stage": input_state.get('maturity_stage'), "score": input_state.get('maturity_score')}),
            decision.decision_type,
            decision.action.value if decision.action else None,
            json.dumps(policy_checks),
            int(execution_time * 1000),
            datetime.utcnow().isoformat()
        ))

        conn.commit()
        conn.close()

    # ========================================================================
    # EXECUTION METHODS
    # ========================================================================

    def execute_decision(
        self,
        decision: EngineDecision
    ) -> Tuple[bool, str]:
        """Execute an engine decision"""
        if decision.blocked:
            return False, decision.blocked_reason

        lead = self._get_lead_state(decision.lead_id)
        if not lead:
            return False, "Lead not found"

        try:
            if decision.action == ActionType.HANDOFF:
                return self._execute_handoff(lead, decision)

            elif decision.action == ActionType.CALL:
                return self._execute_call(lead, decision)

            elif decision.action in [ActionType.SMS, ActionType.WHATSAPP, ActionType.EMAIL]:
                return self._execute_message(lead, decision)

            elif decision.action == ActionType.WAIT:
                return self._execute_wait(lead, decision)

            else:
                return False, f"Unknown action: {decision.action}"

        except Exception as e:
            logger.error(f"Error executing decision: {e}")
            return False, str(e)

    def _execute_handoff(
        self,
        lead: Dict[str, Any],
        decision: EngineDecision
    ) -> Tuple[bool, str]:
        """Execute handoff action"""
        handoff_data = HandoffCreate(
            lead_id=lead['id'],
            priority="high",
            reason=decision.reason,
            context={
                "maturity_score": lead.get('maturity_score'),
                "stage": lead.get('maturity_stage'),
                "decision_confidence": decision.confidence
            }
        )

        result, message = self.handoff_service.create_handoff(handoff_data)
        return result is not None, message

    def _execute_call(
        self,
        lead: Dict[str, Any],
        decision: EngineDecision
    ) -> Tuple[bool, str]:
        """Execute call action - updates lead state for call scheduling"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        cursor.execute("""
            UPDATE leads
            SET next_action_type = 'call',
                next_action_at = ?,
                next_action_reason = ?,
                updated_at = ?
            WHERE id = ?
        """, (now, decision.reason, now, lead['id']))

        conn.commit()
        conn.close()

        logger.info(f"Scheduled call for lead {lead['id']}")
        return True, "Call scheduled"

    def _execute_message(
        self,
        lead: Dict[str, Any],
        decision: EngineDecision
    ) -> Tuple[bool, str]:
        """Execute message action - renders template and updates state"""
        # Get template if specified
        message_content = None
        if decision.template_id:
            rendered, error = self.asset_service.render_for_lead(
                decision.template_id, lead
            )
            if rendered:
                message_content = rendered

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        cursor.execute("""
            UPDATE leads
            SET next_action_type = ?,
                next_action_at = ?,
                next_action_reason = ?,
                updated_at = ?
            WHERE id = ?
        """, (decision.channel.value if decision.channel else 'sms', now, decision.reason, now, lead['id']))

        conn.commit()
        conn.close()

        logger.info(f"Scheduled {decision.channel} for lead {lead['id']}")
        return True, f"{decision.channel} scheduled"

    def _execute_wait(
        self,
        lead: Dict[str, Any],
        decision: EngineDecision
    ) -> Tuple[bool, str]:
        """Execute wait action - schedules next check"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()
        next_check = decision.scheduled_at or (
            datetime.utcnow() + timedelta(days=1)
        ).isoformat()

        cursor.execute("""
            UPDATE leads
            SET next_action_type = 'wait',
                next_action_at = ?,
                next_action_reason = ?,
                updated_at = ?
            WHERE id = ?
        """, (next_check, decision.reason, now, lead['id']))

        conn.commit()
        conn.close()

        return True, f"Wait scheduled until {next_check}"

    # ========================================================================
    # SCORE UPDATES
    # ========================================================================

    def update_lead_scores(
        self,
        lead_id: str,
        scores: Dict[str, float]
    ) -> Tuple[bool, str]:
        """Update lead scores and recalculate maturity"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()

            fields = []
            values = []

            score_fields = [
                'maturity_score', 'fit_score', 'intent_score',
                'timing_score', 'reachability_score', 'authority_score'
            ]

            for field in score_fields:
                if field in scores:
                    fields.append(f"{field} = ?")
                    values.append(scores[field])

            if not fields:
                return False, "No valid scores provided"

            # Calculate new stage based on maturity score
            maturity_score = scores.get('maturity_score')
            if maturity_score is not None:
                if maturity_score >= 80:
                    new_stage = MaturityStage.HOT.value
                elif maturity_score >= 60:
                    new_stage = MaturityStage.WARM.value
                elif maturity_score >= 40:
                    new_stage = MaturityStage.WARMING.value
                else:
                    new_stage = MaturityStage.COLD.value

                fields.append("maturity_stage = ?")
                values.append(new_stage)

            fields.append("updated_at = ?")
            values.append(now)
            values.append(lead_id)

            query = f"UPDATE leads SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)

            conn.commit()
            return True, "Scores updated"

        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    # ========================================================================
    # STATISTICS
    # ========================================================================

    def get_engine_stats(self, days: int = 7) -> Dict[str, Any]:
        """Get engine statistics in frontend-expected format"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

        # Total runs
        cursor.execute("""
            SELECT COUNT(*) FROM lead_engine_runs
            WHERE created_at >= ?
        """, (cutoff,))
        total_runs = cursor.fetchone()[0]

        # By decision type
        cursor.execute("""
            SELECT decision, COUNT(*) FROM lead_engine_runs
            WHERE created_at >= ?
            GROUP BY decision
        """, (cutoff,))
        by_decision = {row[0] or 'unknown': row[1] for row in cursor.fetchall()}

        # By action (decisions_by_action format)
        cursor.execute("""
            SELECT output_action, COUNT(*) FROM lead_engine_runs
            WHERE created_at >= ?
            GROUP BY output_action
        """, (cutoff,))
        decisions_by_action = {}
        for row in cursor.fetchall():
            action = row[0] or 'none'
            decisions_by_action[action] = row[1]

        # Average execution time
        cursor.execute("""
            SELECT AVG(execution_ms) FROM lead_engine_runs
            WHERE created_at >= ?
        """, (cutoff,))
        avg_execution = cursor.fetchone()[0] or 0

        # Leads by maturity stage
        cursor.execute("""
            SELECT maturity_stage, COUNT(*) FROM leads
            GROUP BY maturity_stage
        """)
        maturity_stages = {}
        for row in cursor.fetchall():
            stage = row[0] or 'cold'
            maturity_stages[stage] = row[1]

        # Hot leads count
        hot_leads_count = maturity_stages.get('hot', 0)

        # SLA compliance
        cursor.execute("""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN sla_breached = 1 THEN 1 ELSE 0 END) as breached
            FROM leads
            WHERE sla_deadline_at IS NOT NULL
        """)
        sla_row = cursor.fetchone()
        total_with_sla = sla_row[0] or 0
        breached = sla_row[1] or 0
        sla_compliance = round(((total_with_sla - breached) / total_with_sla * 100) if total_with_sla > 0 else 100, 1)

        # Breached SLAs with details
        cursor.execute("""
            SELECT l.id, l.full_name, l.owner_id, l.sla_deadline_at
            FROM leads l
            WHERE l.sla_breached = 1
            AND l.status NOT IN ('converted', 'lost', 'dnc')
            ORDER BY l.sla_deadline_at
            LIMIT 10
        """)
        breached_slas = []
        now = datetime.utcnow()
        for row in cursor.fetchall():
            deadline = datetime.fromisoformat(row[3]) if row[3] else now
            breach_minutes = int((now - deadline).total_seconds() / 60)
            severity = "high" if breach_minutes > 120 else "medium" if breach_minutes > 60 else "low"
            breached_slas.append({
                "lead_id": row[0],
                "name": row[1] or "Unknown",
                "owner": row[2],
                "breach_time": f"{breach_minutes} min ago",
                "severity": severity
            })

        # Conversion funnel
        cursor.execute("""
            SELECT
                SUM(CASE WHEN maturity_stage = 'cold' THEN 1 ELSE 0 END) as cold,
                SUM(CASE WHEN maturity_stage = 'warming' THEN 1 ELSE 0 END) as warming,
                SUM(CASE WHEN maturity_stage = 'warm' THEN 1 ELSE 0 END) as warm,
                SUM(CASE WHEN maturity_stage = 'hot' THEN 1 ELSE 0 END) as hot,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) as converted
            FROM leads
        """)
        funnel_row = cursor.fetchone()
        cold = funnel_row[0] or 0
        warming = funnel_row[1] or 0
        warm = funnel_row[2] or 0
        hot = funnel_row[3] or 0
        converted = funnel_row[4] or 0
        total_leads = cold + warming + warm + hot

        conversion_funnel = [
            {"stage": "cold", "count": cold, "rate": 100 if total_leads > 0 else 0},
            {"stage": "warming", "count": warming, "rate": round(warming / cold * 100, 1) if cold > 0 else 0},
            {"stage": "warm", "count": warm, "rate": round(warm / warming * 100, 1) if warming > 0 else 0},
            {"stage": "hot", "count": hot, "rate": round(hot / warm * 100, 1) if warm > 0 else 0},
            {"stage": "converted", "count": converted, "rate": round(converted / hot * 100, 1) if hot > 0 else 0},
        ]

        conn.close()

        return {
            "period_days": days,
            "total_runs": total_runs,
            "avg_execution_time_ms": round(avg_execution, 2),
            "hot_leads_count": hot_leads_count,
            "sla_compliance": sla_compliance,
            "decisions_by_action": decisions_by_action,
            "maturity_stages": maturity_stages,
            "conversion_funnel": conversion_funnel,
            "breached_slas": breached_slas,
            # Legacy fields for compatibility
            "by_decision": by_decision,
            "by_action": decisions_by_action,
            "avg_execution_ms": round(avg_execution, 2),
            "leads_by_stage": maturity_stages
        }


# Singleton
_leads_engine: Optional[LeadsEngine] = None


def get_leads_engine() -> LeadsEngine:
    """Get leads engine singleton"""
    global _leads_engine
    if _leads_engine is None:
        _leads_engine = LeadsEngine()
    return _leads_engine
