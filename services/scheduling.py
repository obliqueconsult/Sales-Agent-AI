# services/scheduling.py
"""
Schedule Management Service

Handles scheduling of batch calls with support for:
- One-time scheduled calls
- Recurring schedules (daily, weekly, monthly)
- Schedule execution and tracking
"""

import sqlite3
import json
import uuid
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from pathlib import Path
from pydantic import BaseModel, Field
from enum import Enum

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "calls.db"


# ============================================================================
# SCHEMAS
# ============================================================================

class ScheduleStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class RecurrenceType(str, Enum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class Recurrence(BaseModel):
    type: RecurrenceType = RecurrenceType.NONE
    days: List[int] = Field(default_factory=list)  # 0=Sunday, 1=Monday, etc.
    time: str = "09:00"  # HH:MM format


class Schedule(BaseModel):
    id: int
    name: str
    list_id: int
    list_name: Optional[str] = None
    script_id: str
    script_name: Optional[str] = None
    scheduled_time: str
    status: ScheduleStatus = ScheduleStatus.SCHEDULED
    recurrence: Optional[Recurrence] = None
    customer_count: int = 0
    progress: float = 0.0
    completed: int = 0
    failed: int = 0
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    updated_at: Optional[str] = None


class ScheduleCreate(BaseModel):
    name: str
    list_id: int
    script_id: str
    scheduled_time: str
    recurrence: Optional[Dict[str, Any]] = None


# ============================================================================
# DATABASE SETUP
# ============================================================================

def init_schedule_tables():
    """Create schedule tables if they don't exist"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            list_id INTEGER NOT NULL,
            script_id TEXT NOT NULL,
            scheduled_time TEXT NOT NULL,
            status TEXT DEFAULT 'SCHEDULED',
            recurrence TEXT,
            batch_id TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (list_id) REFERENCES customer_lists(id)
        )
    """)

    # Create index for faster queries
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_schedules_status
        ON schedules(status)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_schedules_time
        ON schedules(scheduled_time)
    """)

    conn.commit()
    conn.close()
    logger.info("Schedule tables initialized")


# Initialize tables on module load
init_schedule_tables()


# ============================================================================
# SCHEDULE SERVICE
# ============================================================================

class ScheduleService:
    """
    Service for managing call schedules.
    """

    def __init__(self):
        self.db_path = DB_PATH

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _get_list_info(self, list_id: int) -> Dict[str, Any]:
        """Get customer list info"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, name, customer_count, script_id
            FROM customer_lists WHERE id = ?
        """, (list_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            return dict(row)
        return {"name": "Unknown", "customer_count": 0}

    def _get_script_name(self, script_id: str) -> str:
        """Get friendly script name"""
        # Map script IDs to friendly names
        script_names = {
            "english": "English Sales",
            "spanish": "Spanish Sales",
            "french": "French Sales",
            "support": "Customer Support",
            "survey": "Survey Script"
        }
        return script_names.get(script_id, script_id.replace("_", " ").title())

    def _get_batch_progress(self, batch_id: str) -> Dict[str, Any]:
        """Get batch progress info"""
        if not batch_id:
            return {"progress": 0, "completed": 0, "failed": 0}

        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT total_calls, completed_calls, successful_calls, failed_calls
            FROM call_batches WHERE batch_id = ?
        """, (batch_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            total = row['total_calls'] or 1
            completed = row['completed_calls'] or 0
            return {
                "progress": round(completed / total * 100, 1),
                "completed": row['successful_calls'] or 0,
                "failed": row['failed_calls'] or 0
            }
        return {"progress": 0, "completed": 0, "failed": 0}

    def list_schedules(
        self,
        start: Optional[str] = None,
        end: Optional[str] = None,
        status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """List all schedules with optional date filtering"""
        conn = self._get_conn()
        cursor = conn.cursor()

        query = "SELECT * FROM schedules WHERE 1=1"
        params = []

        if start:
            query += " AND scheduled_time >= ?"
            params.append(start)
        if end:
            query += " AND scheduled_time <= ?"
            params.append(end)
        if status:
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY scheduled_time ASC"

        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()

        schedules = []
        for row in rows:
            row_dict = dict(row)

            # Get list info
            list_info = self._get_list_info(row_dict['list_id'])

            # Get batch progress if running
            batch_id = row_dict.get('batch_id')
            progress_info = self._get_batch_progress(batch_id) if batch_id else {"progress": 0, "completed": 0, "failed": 0}

            # Parse recurrence
            recurrence = None
            if row_dict.get('recurrence'):
                try:
                    recurrence = json.loads(row_dict['recurrence'])
                except:
                    pass

            schedules.append({
                "id": row_dict['id'],
                "name": row_dict['name'],
                "list_id": row_dict['list_id'],
                "list_name": list_info.get('name', 'Unknown'),
                "script_id": row_dict['script_id'],
                "script_name": self._get_script_name(row_dict['script_id']),
                "scheduled_time": row_dict['scheduled_time'],
                "status": row_dict['status'],
                "recurrence": recurrence,
                "customer_count": list_info.get('customer_count', 0),
                "progress": progress_info['progress'],
                "completed": progress_info['completed'],
                "failed": progress_info['failed'],
                "created_at": row_dict.get('created_at'),
                "updated_at": row_dict.get('updated_at')
            })

        return schedules

    def get_schedule(self, schedule_id: int) -> Optional[Dict[str, Any]]:
        """Get a single schedule by ID"""
        schedules = self.list_schedules()
        for s in schedules:
            if s['id'] == schedule_id:
                return s
        return None

    def get_stats(self) -> Dict[str, Any]:
        """Get schedule statistics"""
        conn = self._get_conn()
        cursor = conn.cursor()

        now = datetime.utcnow()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        today_end = now.replace(hour=23, minute=59, second=59).isoformat()
        week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        week_end = (now + timedelta(days=6-now.weekday())).replace(hour=23, minute=59, second=59).isoformat()

        # Total schedules
        cursor.execute("SELECT COUNT(*) FROM schedules")
        total = cursor.fetchone()[0]

        # Today's schedules
        cursor.execute("""
            SELECT COUNT(*) FROM schedules
            WHERE scheduled_time BETWEEN ? AND ?
        """, (today_start, today_end))
        today = cursor.fetchone()[0]

        # This week's schedules
        cursor.execute("""
            SELECT COUNT(*) FROM schedules
            WHERE scheduled_time BETWEEN ? AND ?
        """, (week_start, week_end))
        this_week = cursor.fetchone()[0]

        # Completion rate
        cursor.execute("""
            SELECT COUNT(*) FROM schedules WHERE status = 'COMPLETED'
        """)
        completed = cursor.fetchone()[0]

        cursor.execute("""
            SELECT COUNT(*) FROM schedules WHERE status IN ('COMPLETED', 'FAILED', 'CANCELLED')
        """)
        finished = cursor.fetchone()[0]

        conn.close()

        completion_rate = round(completed / finished, 2) if finished > 0 else 0

        return {
            "total": total,
            "today": today,
            "this_week": this_week,
            "completion_rate": completion_rate
        }

    def create_schedule(self, data: ScheduleCreate) -> Dict[str, Any]:
        """Create a new schedule"""
        conn = self._get_conn()
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()
        recurrence_json = json.dumps(data.recurrence) if data.recurrence else None

        cursor.execute("""
            INSERT INTO schedules (name, list_id, script_id, scheduled_time, status, recurrence, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'SCHEDULED', ?, ?, ?)
        """, (data.name, data.list_id, data.script_id, data.scheduled_time, recurrence_json, now, now))

        schedule_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return self.get_schedule(schedule_id)

    def update_schedule(self, schedule_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Update a schedule"""
        conn = self._get_conn()
        cursor = conn.cursor()

        set_clauses = []
        params = []

        for key, value in updates.items():
            if key in ['name', 'list_id', 'script_id', 'scheduled_time', 'status', 'batch_id']:
                set_clauses.append(f"{key} = ?")
                params.append(value)
            elif key == 'recurrence':
                set_clauses.append("recurrence = ?")
                params.append(json.dumps(value) if value else None)

        if not set_clauses:
            conn.close()
            return None

        set_clauses.append("updated_at = ?")
        params.append(datetime.utcnow().isoformat())
        params.append(schedule_id)

        cursor.execute(f"""
            UPDATE schedules SET {', '.join(set_clauses)}
            WHERE id = ?
        """, params)

        conn.commit()
        conn.close()

        return self.get_schedule(schedule_id)

    def delete_schedule(self, schedule_id: int) -> bool:
        """Delete a schedule"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
        deleted = cursor.rowcount > 0

        conn.commit()
        conn.close()

        return deleted

    def cancel_schedule(self, schedule_id: int) -> Optional[Dict[str, Any]]:
        """Cancel a scheduled batch"""
        return self.update_schedule(schedule_id, {"status": "CANCELLED"})

    def run_now(self, schedule_id: int) -> Optional[Dict[str, Any]]:
        """
        Execute a schedule immediately.

        This creates a batch and starts execution.
        Returns the updated schedule with batch_id.
        """
        schedule = self.get_schedule(schedule_id)
        if not schedule:
            return None

        # Import batch execution functionality
        from db import CustomerListDB, BatchDB

        # Get customers from the list
        list_id = schedule['list_id']
        customers = CustomerListDB.get_list_customers(list_id)

        if not customers:
            return {"error": "No customers in list"}

        # Create a new batch
        batch_id = f"sch_{schedule_id}_{uuid.uuid4().hex[:8]}"

        BatchDB.create_batch(
            batch_id=batch_id,
            name=f"Schedule: {schedule['name']}",
            script_id=schedule['script_id'],
            total_calls=len(customers),
            is_immediate=True
        )

        # Schedule individual calls
        for customer in customers:
            BatchDB.add_scheduled_call(
                batch_id=batch_id,
                customer_id=customer['id'],
                customer_name=customer['name'],
                customer_phone=customer['phone'],
                script_id=schedule['script_id'],
                scheduled_time=datetime.utcnow().isoformat()
            )

        # Update schedule with batch_id and status
        self.update_schedule(schedule_id, {
            "status": "RUNNING",
            "batch_id": batch_id
        })

        # Start batch execution asynchronously
        BatchDB.update_batch_status(batch_id, "running")

        return {
            **self.get_schedule(schedule_id),
            "batch_id": batch_id,
            "customers_queued": len(customers)
        }


# ============================================================================
# SINGLETON
# ============================================================================

_schedule_service: Optional[ScheduleService] = None


def get_schedule_service() -> ScheduleService:
    """Get or create ScheduleService singleton"""
    global _schedule_service
    if _schedule_service is None:
        _schedule_service = ScheduleService()
    return _schedule_service
