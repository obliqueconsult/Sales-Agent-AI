# services/smart_scheduling.py
"""
Intelligent Call Scheduling Service

ML-based scheduling that learns optimal calling times:
- Analyzes historical call data to find patterns
- Predicts best time to reach each customer
- Considers day of week, time of day, timezone
- Auto-schedules batches for maximum answer rates
- Learns and improves from outcomes
"""

import os
import json
import logging
import sqlite3
from typing import Optional, Dict, List, Any, Tuple
from datetime import datetime, timedelta
from pathlib import Path
from pydantic import BaseModel, Field
from collections import defaultdict
from enum import Enum

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "calls.db"


# ============================================================================
# SCHEMAS
# ============================================================================

class TimeSlot(BaseModel):
    """A time slot for scheduling"""
    day_of_week: int  # 0=Monday, 6=Sunday
    hour: int  # 0-23
    score: float = 0.0  # Predicted success score
    sample_size: int = 0  # Number of calls in this slot
    answer_rate: float = 0.0
    interest_rate: float = 0.0


class ScheduleRecommendation(BaseModel):
    """Recommended schedule for a customer or batch"""
    recommended_time: str  # ISO format
    confidence: float  # 0-1
    expected_answer_rate: float
    expected_interest_rate: float
    reasoning: str
    alternative_times: List[Dict[str, Any]] = Field(default_factory=list)


class CustomerScheduleProfile(BaseModel):
    """Customer-specific scheduling preferences learned from data"""
    customer_id: Optional[int] = None
    customer_phone: Optional[str] = None
    best_day: Optional[int] = None  # 0-6
    best_hour: Optional[int] = None  # 0-23
    worst_day: Optional[int] = None
    worst_hour: Optional[int] = None
    total_calls: int = 0
    answered_calls: int = 0
    interested_calls: int = 0
    last_updated: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


# ============================================================================
# DATABASE SETUP
# ============================================================================

def init_scheduling_tables():
    """Create scheduling tables if they don't exist"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Time slot statistics table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schedule_timeslots (
            slot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            day_of_week INTEGER NOT NULL,
            hour INTEGER NOT NULL,
            total_calls INTEGER DEFAULT 0,
            answered_calls INTEGER DEFAULT 0,
            interested_calls INTEGER DEFAULT 0,
            avg_duration REAL DEFAULT 0,
            answer_rate REAL DEFAULT 0,
            interest_rate REAL DEFAULT 0,
            score REAL DEFAULT 0,
            updated_at TEXT,
            UNIQUE(day_of_week, hour)
        )
    """)

    # Customer schedule profiles table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_schedules (
            profile_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            customer_phone TEXT,
            best_day INTEGER,
            best_hour INTEGER,
            worst_day INTEGER,
            worst_hour INTEGER,
            total_calls INTEGER DEFAULT 0,
            answered_calls INTEGER DEFAULT 0,
            interested_calls INTEGER DEFAULT 0,
            last_updated TEXT,
            UNIQUE(customer_phone)
        )
    """)

    conn.commit()
    conn.close()
    logger.info("Scheduling tables initialized")


# Initialize tables on module load
init_scheduling_tables()


# ============================================================================
# SMART SCHEDULING SERVICE
# ============================================================================

class SmartSchedulingService:
    """
    ML-based call scheduling service.

    Features:
    - Learn optimal calling times from historical data
    - Predict best times for individual customers
    - Recommend batch scheduling times
    - Continuously improve from outcomes
    """

    # Day names for display
    DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    def __init__(self):
        self.db_path = DB_PATH
        self._slot_cache = None
        self._cache_time = None
        self._cache_ttl = 300  # 5 minutes

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # =========================================================================
    # LEARNING FROM HISTORICAL DATA
    # =========================================================================

    def learn_from_history(self, days: int = 30) -> Dict[str, Any]:
        """
        Analyze historical call data to learn optimal calling patterns.

        Args:
            days: Number of days of history to analyze

        Returns:
            Learning summary with insights
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Get calls from the last N days
        start_date = (datetime.utcnow() - timedelta(days=days)).isoformat()

        cursor.execute("""
            SELECT
                call_sid, start_time, outcome, interested, duration, customer_phone
            FROM calls
            WHERE start_time >= ? AND start_time IS NOT NULL
        """, (start_date,))

        calls = cursor.fetchall()

        if not calls:
            conn.close()
            return {"message": "No calls found in the specified period", "calls_analyzed": 0}

        # Aggregate by time slot
        slot_stats = defaultdict(lambda: {
            "total": 0, "answered": 0, "interested": 0, "duration_sum": 0
        })

        customer_stats = defaultdict(lambda: defaultdict(lambda: {
            "total": 0, "answered": 0, "interested": 0
        }))

        for call in calls:
            try:
                # Parse start time
                start_time_str = call['start_time']
                if 'T' in start_time_str:
                    dt = datetime.fromisoformat(start_time_str.replace('Z', ''))
                else:
                    dt = datetime.strptime(start_time_str, '%Y-%m-%d %H:%M:%S')

                day = dt.weekday()
                hour = dt.hour
                slot_key = (day, hour)

                # Update slot stats
                slot_stats[slot_key]["total"] += 1

                outcome = call['outcome'] or ''
                if outcome in ['completed', 'interested', 'callback']:
                    slot_stats[slot_key]["answered"] += 1

                if call['interested']:
                    slot_stats[slot_key]["interested"] += 1

                if call['duration']:
                    slot_stats[slot_key]["duration_sum"] += call['duration']

                # Update customer stats
                if call['customer_phone']:
                    customer_stats[call['customer_phone']][slot_key]["total"] += 1
                    if outcome in ['completed', 'interested', 'callback']:
                        customer_stats[call['customer_phone']][slot_key]["answered"] += 1
                    if call['interested']:
                        customer_stats[call['customer_phone']][slot_key]["interested"] += 1

            except Exception as e:
                logger.debug(f"Error parsing call time: {e}")
                continue

        # Save slot statistics
        for (day, hour), stats in slot_stats.items():
            total = stats["total"]
            answered = stats["answered"]
            interested = stats["interested"]
            avg_duration = stats["duration_sum"] / total if total > 0 else 0

            answer_rate = answered / total if total > 0 else 0
            interest_rate = interested / total if total > 0 else 0

            # Calculate composite score (weighted combination)
            score = (answer_rate * 0.5 + interest_rate * 0.5) * min(1.0, total / 10)  # Weight by sample size

            cursor.execute("""
                INSERT OR REPLACE INTO schedule_timeslots
                (day_of_week, hour, total_calls, answered_calls, interested_calls,
                 avg_duration, answer_rate, interest_rate, score, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                day, hour, total, answered, interested,
                avg_duration, answer_rate, interest_rate, score,
                datetime.utcnow().isoformat()
            ))

        # Save customer profiles (for customers with multiple calls)
        for phone, slots in customer_stats.items():
            if sum(s["total"] for s in slots.values()) < 2:
                continue  # Skip customers with only 1 call

            # Find best slot
            best_slot = max(slots.items(), key=lambda x: x[1]["answered"] / max(x[1]["total"], 1))
            worst_slot = min(slots.items(), key=lambda x: x[1]["answered"] / max(x[1]["total"], 1))

            total_calls = sum(s["total"] for s in slots.values())
            answered_calls = sum(s["answered"] for s in slots.values())
            interested_calls = sum(s["interested"] for s in slots.values())

            cursor.execute("""
                INSERT OR REPLACE INTO customer_schedules
                (customer_phone, best_day, best_hour, worst_day, worst_hour,
                 total_calls, answered_calls, interested_calls, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                phone,
                best_slot[0][0], best_slot[0][1],
                worst_slot[0][0], worst_slot[0][1],
                total_calls, answered_calls, interested_calls,
                datetime.utcnow().isoformat()
            ))

        conn.commit()
        conn.close()

        # Clear cache
        self._slot_cache = None

        return {
            "message": "Learning complete",
            "calls_analyzed": len(calls),
            "time_slots_updated": len(slot_stats),
            "customer_profiles_updated": len([p for p in customer_stats.values()
                                              if sum(s["total"] for s in p.values()) >= 2])
        }

    # =========================================================================
    # SCHEDULING RECOMMENDATIONS
    # =========================================================================

    def get_best_times(self, top_n: int = 5) -> List[Dict[str, Any]]:
        """
        Get the best times to make calls based on historical data.

        Args:
            top_n: Number of top time slots to return

        Returns:
            List of best time slots with statistics
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM schedule_timeslots
            WHERE total_calls >= 5
            ORDER BY score DESC
            LIMIT ?
        """, (top_n,))

        slots = []
        for row in cursor.fetchall():
            slots.append({
                "day_of_week": row["day_of_week"],
                "day_name": self.DAY_NAMES[row["day_of_week"]],
                "hour": row["hour"],
                "time_label": f"{row['hour']:02d}:00 - {row['hour']:02d}:59",
                "score": round(row["score"], 3),
                "answer_rate": round(row["answer_rate"] * 100, 1),
                "interest_rate": round(row["interest_rate"] * 100, 1),
                "sample_size": row["total_calls"]
            })

        conn.close()
        return slots

    def get_worst_times(self, top_n: int = 5) -> List[Dict[str, Any]]:
        """Get the worst times to make calls (times to avoid)"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM schedule_timeslots
            WHERE total_calls >= 5
            ORDER BY score ASC
            LIMIT ?
        """, (top_n,))

        slots = []
        for row in cursor.fetchall():
            slots.append({
                "day_of_week": row["day_of_week"],
                "day_name": self.DAY_NAMES[row["day_of_week"]],
                "hour": row["hour"],
                "time_label": f"{row['hour']:02d}:00 - {row['hour']:02d}:59",
                "score": round(row["score"], 3),
                "answer_rate": round(row["answer_rate"] * 100, 1),
                "interest_rate": round(row["interest_rate"] * 100, 1),
                "sample_size": row["total_calls"]
            })

        conn.close()
        return slots

    def recommend_schedule_for_batch(
        self,
        customer_count: int,
        preferred_days: List[int] = None,
        min_hour: int = 9,
        max_hour: int = 18
    ) -> ScheduleRecommendation:
        """
        Recommend optimal scheduling for a batch of calls.

        Args:
            customer_count: Number of customers in the batch
            preferred_days: Preferred days of week (0=Monday)
            min_hour: Earliest hour to call (default 9 AM)
            max_hour: Latest hour to call (default 6 PM)

        Returns:
            ScheduleRecommendation with optimal time and alternatives
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Build query for filtering
        conditions = ["total_calls >= 3", f"hour >= {min_hour}", f"hour < {max_hour}"]
        if preferred_days:
            days_str = ",".join(str(d) for d in preferred_days)
            conditions.append(f"day_of_week IN ({days_str})")

        query = f"""
            SELECT * FROM schedule_timeslots
            WHERE {' AND '.join(conditions)}
            ORDER BY score DESC
            LIMIT 10
        """

        cursor.execute(query)
        slots = cursor.fetchall()
        conn.close()

        if not slots:
            # No data, recommend default business hours
            now = datetime.utcnow()
            next_slot = now.replace(hour=10, minute=0, second=0, microsecond=0)
            if now.hour >= 10:
                next_slot += timedelta(days=1)
            if next_slot.weekday() >= 5:  # Weekend
                next_slot += timedelta(days=7 - next_slot.weekday())

            return ScheduleRecommendation(
                recommended_time=next_slot.isoformat(),
                confidence=0.3,
                expected_answer_rate=0.5,
                expected_interest_rate=0.2,
                reasoning="No historical data available. Recommending standard business hours.",
                alternative_times=[]
            )

        # Best slot
        best = slots[0]
        now = datetime.utcnow()

        # Find next occurrence of this slot
        target_day = best["day_of_week"]
        current_day = now.weekday()

        days_until = (target_day - current_day) % 7
        if days_until == 0 and now.hour >= best["hour"]:
            days_until = 7

        recommended_dt = now.replace(
            hour=best["hour"], minute=0, second=0, microsecond=0
        ) + timedelta(days=days_until)

        # Build alternatives
        alternatives = []
        for slot in slots[1:5]:
            alt_day = slot["day_of_week"]
            alt_days_until = (alt_day - current_day) % 7
            if alt_days_until == 0 and now.hour >= slot["hour"]:
                alt_days_until = 7

            alt_dt = now.replace(
                hour=slot["hour"], minute=0, second=0, microsecond=0
            ) + timedelta(days=alt_days_until)

            alternatives.append({
                "time": alt_dt.isoformat(),
                "day_name": self.DAY_NAMES[slot["day_of_week"]],
                "hour": slot["hour"],
                "score": round(slot["score"], 3),
                "answer_rate": round(slot["answer_rate"] * 100, 1)
            })

        reasoning = (
            f"Based on {best['total_calls']} historical calls, "
            f"{self.DAY_NAMES[best['day_of_week']]} at {best['hour']:02d}:00 "
            f"has a {best['answer_rate']*100:.0f}% answer rate and "
            f"{best['interest_rate']*100:.0f}% interest rate."
        )

        return ScheduleRecommendation(
            recommended_time=recommended_dt.isoformat(),
            confidence=min(best["score"] + 0.3, 0.95),
            expected_answer_rate=best["answer_rate"],
            expected_interest_rate=best["interest_rate"],
            reasoning=reasoning,
            alternative_times=alternatives
        )

    def get_customer_recommendation(self, customer_phone: str) -> Optional[ScheduleRecommendation]:
        """
        Get personalized schedule recommendation for a specific customer.

        Args:
            customer_phone: Customer's phone number

        Returns:
            ScheduleRecommendation or None if no data for customer
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM customer_schedules WHERE customer_phone = ?
        """, (customer_phone,))

        profile = cursor.fetchone()
        conn.close()

        if not profile or profile["total_calls"] < 2:
            return None

        now = datetime.utcnow()
        best_day = profile["best_day"]
        best_hour = profile["best_hour"]

        # Find next occurrence
        current_day = now.weekday()
        days_until = (best_day - current_day) % 7
        if days_until == 0 and now.hour >= best_hour:
            days_until = 7

        recommended_dt = now.replace(
            hour=best_hour, minute=0, second=0, microsecond=0
        ) + timedelta(days=days_until)

        answer_rate = profile["answered_calls"] / profile["total_calls"] if profile["total_calls"] > 0 else 0
        interest_rate = profile["interested_calls"] / profile["total_calls"] if profile["total_calls"] > 0 else 0

        return ScheduleRecommendation(
            recommended_time=recommended_dt.isoformat(),
            confidence=min(0.7 + (profile["total_calls"] * 0.03), 0.95),
            expected_answer_rate=answer_rate,
            expected_interest_rate=interest_rate,
            reasoning=f"Based on {profile['total_calls']} previous calls to this customer, "
                     f"they typically answer on {self.DAY_NAMES[best_day]} around {best_hour:02d}:00.",
            alternative_times=[]
        )

    # =========================================================================
    # HEATMAP DATA
    # =========================================================================

    def get_heatmap_data(self) -> Dict[str, Any]:
        """
        Get heatmap data for visualization of calling patterns.

        Returns:
            Heatmap data with days x hours matrix
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM schedule_timeslots ORDER BY day_of_week, hour")
        rows = cursor.fetchall()
        conn.close()

        # Build matrix (7 days x 24 hours)
        matrix = [[0.0 for _ in range(24)] for _ in range(7)]
        answer_matrix = [[0.0 for _ in range(24)] for _ in range(7)]
        interest_matrix = [[0.0 for _ in range(24)] for _ in range(7)]
        count_matrix = [[0 for _ in range(24)] for _ in range(7)]

        for row in rows:
            day = row["day_of_week"]
            hour = row["hour"]
            matrix[day][hour] = row["score"]
            answer_matrix[day][hour] = row["answer_rate"]
            interest_matrix[day][hour] = row["interest_rate"]
            count_matrix[day][hour] = row["total_calls"]

        return {
            "days": self.DAY_NAMES,
            "hours": list(range(24)),
            "score_matrix": matrix,
            "answer_rate_matrix": answer_matrix,
            "interest_rate_matrix": interest_matrix,
            "call_count_matrix": count_matrix
        }

    # =========================================================================
    # STATISTICS
    # =========================================================================

    def get_scheduling_stats(self) -> Dict[str, Any]:
        """Get overall scheduling statistics and insights"""
        conn = self._get_conn()
        cursor = conn.cursor()

        # Slot coverage
        cursor.execute("SELECT COUNT(*) as cnt FROM schedule_timeslots WHERE total_calls > 0")
        slots_with_data = cursor.fetchone()["cnt"]

        cursor.execute("SELECT SUM(total_calls) as total FROM schedule_timeslots")
        total_calls_analyzed = cursor.fetchone()["total"] or 0

        cursor.execute("SELECT COUNT(*) as cnt FROM customer_schedules WHERE total_calls >= 2")
        customers_with_profiles = cursor.fetchone()["cnt"]

        # Best and worst time summary
        best_times = self.get_best_times(3)
        worst_times = self.get_worst_times(3)

        conn.close()

        return {
            "total_calls_analyzed": total_calls_analyzed,
            "time_slots_with_data": slots_with_data,
            "customer_profiles": customers_with_profiles,
            "coverage_percentage": round(slots_with_data / (7 * 24) * 100, 1),
            "best_times_summary": best_times,
            "worst_times_summary": worst_times,
            "last_learning_run": self._get_last_update()
        }

    def _get_last_update(self) -> Optional[str]:
        """Get timestamp of last data update"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT MAX(updated_at) as last FROM schedule_timeslots")
        row = cursor.fetchone()
        conn.close()

        return row["last"] if row else None


# ============================================================================
# SINGLETON
# ============================================================================

_scheduling_service: Optional[SmartSchedulingService] = None

def get_scheduling_service() -> SmartSchedulingService:
    """Get or create SmartSchedulingService singleton"""
    global _scheduling_service
    if _scheduling_service is None:
        _scheduling_service = SmartSchedulingService()
    return _scheduling_service