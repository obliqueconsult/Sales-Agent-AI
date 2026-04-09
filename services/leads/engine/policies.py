# services/leads/engine/policies.py
"""
Policy Service

Enforces engagement policies:
- DNC (Do Not Contact) protection
- Quiet hours enforcement
- Channel attempt limits
- Consent validation
"""

import json
import logging
import sqlite3
from datetime import datetime, time, timedelta
from typing import Optional, List, Dict, Any, Tuple
import pytz

from .models import (
    PolicyCheckResult, Channel, ConsentStatus,
    QuietHoursConfig, AttemptLimitsConfig
)

logger = logging.getLogger(__name__)

from app.db.db import DB_PATH


class PolicyService:
    """Service for policy enforcement"""

    # ========================================================================
    # POLICY CHECK METHODS
    # ========================================================================

    def check_all_policies(
        self,
        lead: Dict[str, Any],
        channel: Channel
    ) -> Tuple[bool, List[PolicyCheckResult], Optional[str]]:
        """
        Check all policies for a lead.

        Returns:
            (can_contact, policy_results, blocked_reason)
        """
        results = []
        blocked_reason = None

        # 1. Check DNC status
        dnc_result = self.check_dnc(lead)
        results.append(dnc_result)
        if not dnc_result.passed:
            blocked_reason = dnc_result.reason
            return False, results, blocked_reason

        # 2. Check consent
        consent_result = self.check_consent(lead, channel)
        results.append(consent_result)
        if not consent_result.passed:
            blocked_reason = consent_result.reason
            return False, results, blocked_reason

        # 3. Check quiet hours
        quiet_result = self.check_quiet_hours(lead)
        results.append(quiet_result)
        if not quiet_result.passed:
            blocked_reason = quiet_result.reason
            return False, results, blocked_reason

        # 4. Check attempt limits
        limit_result = self.check_attempt_limits(lead, channel)
        results.append(limit_result)
        if not limit_result.passed:
            blocked_reason = limit_result.reason
            return False, results, blocked_reason

        # 5. Check cooldown
        cooldown_result = self.check_cooldown(lead, channel)
        results.append(cooldown_result)
        if not cooldown_result.passed:
            blocked_reason = cooldown_result.reason
            return False, results, blocked_reason

        return True, results, None

    def check_dnc(self, lead: Dict[str, Any]) -> PolicyCheckResult:
        """Check if lead is on DNC list"""
        status = lead.get('status', '')

        if status == 'dnc':
            return PolicyCheckResult(
                policy_name="dnc",
                passed=False,
                reason="Lead is on Do Not Contact list"
            )

        return PolicyCheckResult(
            policy_name="dnc",
            passed=True
        )

    def check_consent(
        self,
        lead: Dict[str, Any],
        channel: Channel
    ) -> PolicyCheckResult:
        """Check if lead has consented to contact"""
        consent_status = lead.get('consent_status', 'pending')

        if consent_status == ConsentStatus.OPTED_OUT.value:
            return PolicyCheckResult(
                policy_name="consent",
                passed=False,
                reason="Lead has opted out of contact"
            )

        # Stricter consent for marketing channels
        if channel in [Channel.SMS, Channel.WHATSAPP, Channel.EMAIL]:
            if consent_status != ConsentStatus.OPTED_IN.value:
                return PolicyCheckResult(
                    policy_name="consent",
                    passed=False,
                    reason=f"Explicit consent required for {channel.value}"
                )

        return PolicyCheckResult(
            policy_name="consent",
            passed=True
        )

    def check_quiet_hours(self, lead: Dict[str, Any]) -> PolicyCheckResult:
        """Check if current time is within quiet hours for lead"""
        lead_tz_str = lead.get('timezone', 'UTC')

        try:
            lead_tz = pytz.timezone(lead_tz_str)
        except:
            lead_tz = pytz.UTC

        now_local = datetime.now(lead_tz)
        current_time = now_local.time()
        current_day = now_local.weekday()

        # Check lead-specific quiet hours
        lead_start = lead.get('quiet_hours_start')
        lead_end = lead.get('quiet_hours_end')

        if lead_start and lead_end:
            try:
                start_time = time.fromisoformat(lead_start)
                end_time = time.fromisoformat(lead_end)

                if self._is_in_quiet_hours(current_time, start_time, end_time):
                    return PolicyCheckResult(
                        policy_name="quiet_hours",
                        passed=False,
                        reason=f"Lead quiet hours: {lead_start} - {lead_end}",
                        blocked_until=self._get_quiet_hours_end(now_local, end_time)
                    )
            except:
                pass

        # Check global quiet hours
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM quiet_hours_config
            WHERE is_active = 1
            AND (country IS NULL OR country = ?)
        """, (lead.get('country'),))

        for row in cursor.fetchall():
            config = dict(row)

            # Check days
            days_str = config.get('days_of_week', '0,1,2,3,4,5,6')
            days = [int(d) for d in days_str.split(',')]
            if current_day not in days:
                continue

            try:
                config_tz = pytz.timezone(config['timezone'])
                now_in_config_tz = datetime.now(config_tz)
                current_time_config = now_in_config_tz.time()

                start_time = time.fromisoformat(config['start_time'])
                end_time = time.fromisoformat(config['end_time'])

                if self._is_in_quiet_hours(current_time_config, start_time, end_time):
                    conn.close()
                    return PolicyCheckResult(
                        policy_name="quiet_hours",
                        passed=False,
                        reason=f"Global quiet hours ({config['name']}): {config['start_time']} - {config['end_time']}",
                        blocked_until=self._get_quiet_hours_end(now_in_config_tz, end_time)
                    )
            except Exception as e:
                logger.warning(f"Error checking quiet hours config: {e}")

        conn.close()

        return PolicyCheckResult(
            policy_name="quiet_hours",
            passed=True
        )

    def _is_in_quiet_hours(
        self,
        current: time,
        start: time,
        end: time
    ) -> bool:
        """Check if current time is within quiet hours"""
        if start <= end:
            return start <= current <= end
        else:
            # Overnight quiet hours (e.g., 22:00 - 08:00)
            return current >= start or current <= end

    def _get_quiet_hours_end(self, now: datetime, end: time) -> str:
        """Calculate when quiet hours end"""
        end_datetime = now.replace(
            hour=end.hour,
            minute=end.minute,
            second=0,
            microsecond=0
        )

        if end_datetime <= now:
            end_datetime += timedelta(days=1)

        return end_datetime.isoformat()

    def check_attempt_limits(
        self,
        lead: Dict[str, Any],
        channel: Channel
    ) -> PolicyCheckResult:
        """Check if attempt limits have been exceeded"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get limits config
        cursor.execute("""
            SELECT * FROM attempt_limits_config
            WHERE channel = ? AND is_active = 1
        """, (channel.value,))

        config_row = cursor.fetchone()
        conn.close()

        if not config_row:
            # No limits configured
            return PolicyCheckResult(
                policy_name="attempt_limits",
                passed=True
            )

        config = dict(config_row)
        max_per_day = config.get('max_attempts_per_day', 3)
        max_total = config.get('max_attempts_total', 10)

        # Check channel-specific attempts
        if channel == Channel.CALL:
            attempts_today = lead.get('call_attempts', 0)  # Would need daily tracking
            total_attempts = lead.get('call_attempts', 0)
        else:
            attempts_today = lead.get('msg_attempts', 0)  # Would need daily tracking
            total_attempts = lead.get('msg_attempts', 0)

        # Check total limit
        if total_attempts >= max_total:
            return PolicyCheckResult(
                policy_name="attempt_limits",
                passed=False,
                reason=f"Maximum {channel.value} attempts ({max_total}) reached"
            )

        # For daily limit, we'd need more granular tracking
        # Simplified check here
        if attempts_today >= max_per_day:
            tomorrow = datetime.utcnow().replace(
                hour=0, minute=0, second=0, microsecond=0
            ) + timedelta(days=1)

            return PolicyCheckResult(
                policy_name="attempt_limits",
                passed=False,
                reason=f"Daily {channel.value} limit ({max_per_day}) reached",
                blocked_until=tomorrow.isoformat()
            )

        return PolicyCheckResult(
            policy_name="attempt_limits",
            passed=True
        )

    def check_cooldown(
        self,
        lead: Dict[str, Any],
        channel: Channel
    ) -> PolicyCheckResult:
        """Check if cooldown period has passed since last contact"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT cooldown_minutes FROM attempt_limits_config
            WHERE channel = ? AND is_active = 1
        """, (channel.value,))

        config_row = cursor.fetchone()
        conn.close()

        if not config_row:
            return PolicyCheckResult(
                policy_name="cooldown",
                passed=True
            )

        cooldown_minutes = config_row['cooldown_minutes']
        if not cooldown_minutes:
            return PolicyCheckResult(
                policy_name="cooldown",
                passed=True
            )

        # Get last contact time
        if channel == Channel.CALL:
            last_contact = lead.get('last_call_at')
        else:
            last_contact = lead.get('last_msg_at')

        if not last_contact:
            return PolicyCheckResult(
                policy_name="cooldown",
                passed=True
            )

        try:
            last_contact_dt = datetime.fromisoformat(last_contact.replace('Z', '+00:00'))
            cooldown_end = last_contact_dt + timedelta(minutes=cooldown_minutes)

            if datetime.utcnow() < cooldown_end.replace(tzinfo=None):
                return PolicyCheckResult(
                    policy_name="cooldown",
                    passed=False,
                    reason=f"Cooldown period ({cooldown_minutes} min) not elapsed",
                    blocked_until=cooldown_end.isoformat()
                )
        except Exception as e:
            logger.warning(f"Error checking cooldown: {e}")

        return PolicyCheckResult(
            policy_name="cooldown",
            passed=True
        )

    # ========================================================================
    # QUIET HOURS CONFIG
    # ========================================================================

    def create_quiet_hours_config(
        self,
        config: QuietHoursConfig
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Create quiet hours configuration"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()
            days_str = ','.join(str(d) for d in config.days_of_week)

            cursor.execute("""
                INSERT INTO quiet_hours_config
                (name, country, timezone, start_time, end_time, days_of_week, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
            """, (
                config.name,
                config.country,
                config.timezone,
                config.start_time,
                config.end_time,
                days_str,
                now,
                now
            ))

            config_id = cursor.lastrowid
            conn.commit()

            return self.get_quiet_hours_config(config_id), "Quiet hours config created"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def get_quiet_hours_config(self, config_id: int) -> Optional[Dict[str, Any]]:
        """Get quiet hours config by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM quiet_hours_config WHERE id = ?", (config_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            config = dict(row)
            config['days_of_week'] = [int(d) for d in config['days_of_week'].split(',')]
            return config
        return None

    def list_quiet_hours_configs(self) -> List[Dict[str, Any]]:
        """List all quiet hours configs"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM quiet_hours_config ORDER BY created_at DESC")

        configs = []
        for row in cursor.fetchall():
            config = dict(row)
            config['days_of_week'] = [int(d) for d in config['days_of_week'].split(',')]
            configs.append(config)

        conn.close()
        return configs

    def delete_quiet_hours_config(self, config_id: int) -> bool:
        """Delete quiet hours config"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM quiet_hours_config WHERE id = ?", (config_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        return affected > 0

    # ========================================================================
    # ATTEMPT LIMITS CONFIG
    # ========================================================================

    def set_attempt_limits(
        self,
        config: AttemptLimitsConfig
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Set attempt limits for a channel"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()

            # Upsert
            cursor.execute("""
                INSERT INTO attempt_limits_config
                (channel, max_attempts_per_day, max_attempts_total, cooldown_minutes, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(channel) DO UPDATE SET
                    max_attempts_per_day = excluded.max_attempts_per_day,
                    max_attempts_total = excluded.max_attempts_total,
                    cooldown_minutes = excluded.cooldown_minutes,
                    updated_at = excluded.updated_at
            """, (
                config.channel.value,
                config.max_attempts_per_day,
                config.max_attempts_total,
                config.cooldown_minutes,
                now,
                now
            ))

            conn.commit()
            return self.get_attempt_limits(config.channel), "Attempt limits set"

        except Exception as e:
            conn.rollback()
            return None, str(e)
        finally:
            conn.close()

    def get_attempt_limits(self, channel: Channel) -> Optional[Dict[str, Any]]:
        """Get attempt limits for a channel"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM attempt_limits_config WHERE channel = ?
        """, (channel.value,))

        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    def list_attempt_limits(self) -> List[Dict[str, Any]]:
        """List all attempt limits"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM attempt_limits_config ORDER BY channel")

        limits = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return limits

    # ========================================================================
    # DNC MANAGEMENT
    # ========================================================================

    def add_to_dnc(
        self,
        lead_id: str,
        reason: Optional[str] = None
    ) -> Tuple[bool, str]:
        """Add lead to DNC list"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()

            cursor.execute("""
                UPDATE leads
                SET status = 'dnc',
                    stage_reason = ?,
                    updated_at = ?
                WHERE id = ?
            """, (reason or "Added to DNC", now, lead_id))

            if cursor.rowcount == 0:
                return False, "Lead not found"

            conn.commit()
            logger.info(f"Added lead {lead_id} to DNC")
            return True, "Lead added to DNC"

        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def remove_from_dnc(
        self,
        lead_id: str,
        new_status: str = "new"
    ) -> Tuple[bool, str]:
        """Remove lead from DNC list"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()

            cursor.execute("""
                UPDATE leads
                SET status = ?,
                    stage_reason = 'Removed from DNC',
                    updated_at = ?
                WHERE id = ? AND status = 'dnc'
            """, (new_status, now, lead_id))

            if cursor.rowcount == 0:
                return False, "Lead not found or not on DNC"

            conn.commit()
            logger.info(f"Removed lead {lead_id} from DNC")
            return True, "Lead removed from DNC"

        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    # ========================================================================
    # CONSENT MANAGEMENT
    # ========================================================================

    def update_consent(
        self,
        lead_id: str,
        consent_status: ConsentStatus
    ) -> Tuple[bool, str]:
        """Update lead consent status"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            now = datetime.utcnow().isoformat()

            cursor.execute("""
                UPDATE leads
                SET consent_status = ?,
                    updated_at = ?
                WHERE id = ?
            """, (consent_status.value, now, lead_id))

            if cursor.rowcount == 0:
                return False, "Lead not found"

            conn.commit()
            logger.info(f"Updated consent for lead {lead_id} to {consent_status.value}")
            return True, f"Consent updated to {consent_status.value}"

        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()


# Singleton
_policy_service: Optional[PolicyService] = None


def get_policy_service() -> PolicyService:
    """Get policy service singleton"""
    global _policy_service
    if _policy_service is None:
        _policy_service = PolicyService()
    return _policy_service
