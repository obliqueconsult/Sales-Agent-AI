# services/webhooks.py
"""
Webhook Event System

Enables external integrations through webhook notifications:
- Register webhooks for various events
- Automatic HTTP POST notifications when events occur
- Retry logic for failed deliveries
- Delivery tracking and logging
"""

import os
import json
import hmac
import hashlib
import logging
import sqlite3
import asyncio
import aiohttp
from typing import Optional, Dict, List, Any
from datetime import datetime, timedelta
from pathlib import Path
from pydantic import BaseModel, Field
from enum import Enum

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "calls.db"


# ============================================================================
# SCHEMAS
# ============================================================================

class WebhookEvent(str, Enum):
    """Supported webhook event types"""
    CALL_STARTED = "call.started"
    CALL_ENDED = "call.ended"
    CALL_ANSWERED = "call.answered"
    CALL_INTERESTED = "call.interested"
    CALL_NOT_INTERESTED = "call.not_interested"
    TRANSCRIPT_MESSAGE = "transcript.message"
    SENTIMENT_CHANGE = "sentiment.change"
    ACTION_CREATED = "action.created"
    ACTION_COMPLETED = "action.completed"
    BATCH_STARTED = "batch.started"
    BATCH_COMPLETED = "batch.completed"
    SUMMARY_GENERATED = "summary.generated"


class DeliveryStatus(str, Enum):
    """Webhook delivery status"""
    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"
    RETRYING = "retrying"


class Webhook(BaseModel):
    """A registered webhook"""
    webhook_id: str
    name: str
    url: str
    events: List[str]  # List of WebhookEvent values
    secret: Optional[str] = None  # For HMAC signature
    is_active: bool = True
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    headers: Dict[str, str] = Field(default_factory=dict)  # Custom headers


class WebhookDelivery(BaseModel):
    """A webhook delivery attempt"""
    delivery_id: str
    webhook_id: str
    event: str
    payload: Dict[str, Any]
    status: DeliveryStatus = DeliveryStatus.PENDING
    attempts: int = 0
    last_attempt: Optional[str] = None
    response_code: Optional[int] = None
    response_body: Optional[str] = None
    error_message: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


# ============================================================================
# DATABASE SETUP
# ============================================================================

def init_webhook_tables():
    """Create webhook tables if they don't exist"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Webhooks table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS webhooks (
            webhook_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            events TEXT NOT NULL,
            secret TEXT,
            is_active INTEGER DEFAULT 1,
            headers TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)

    # Webhook deliveries table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS webhook_deliveries (
            delivery_id TEXT PRIMARY KEY,
            webhook_id TEXT NOT NULL,
            event TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            attempts INTEGER DEFAULT 0,
            last_attempt TEXT,
            response_code INTEGER,
            response_body TEXT,
            error_message TEXT,
            created_at TEXT,
            FOREIGN KEY (webhook_id) REFERENCES webhooks(webhook_id)
        )
    """)

    # Index for faster queries
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_deliveries_status
        ON webhook_deliveries(status)
    """)

    conn.commit()
    conn.close()
    logger.info("Webhook tables initialized")


# Initialize tables on module load
init_webhook_tables()


# ============================================================================
# WEBHOOK SERVICE
# ============================================================================

class WebhookService:
    """
    Service for managing webhooks and sending notifications.

    Features:
    - Register/manage webhooks
    - Send events with HMAC signatures
    - Automatic retry for failed deliveries
    - Delivery tracking
    """

    MAX_RETRIES = 3
    RETRY_DELAYS = [60, 300, 900]  # 1 min, 5 min, 15 min

    def __init__(self):
        self.db_path = DB_PATH
        self._retry_task = None

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # =========================================================================
    # WEBHOOK MANAGEMENT
    # =========================================================================

    def create_webhook(
        self,
        name: str,
        url: str,
        events: List[str],
        secret: str = None,
        headers: Dict[str, str] = None
    ) -> Webhook:
        """
        Register a new webhook.

        Args:
            name: Friendly name for the webhook
            url: URL to POST events to
            events: List of event types to subscribe to
            secret: Secret for HMAC signature (optional)
            headers: Custom headers to include (optional)

        Returns:
            Created Webhook
        """
        import uuid

        webhook_id = f"wh_{uuid.uuid4().hex[:12]}"

        webhook = Webhook(
            webhook_id=webhook_id,
            name=name,
            url=url,
            events=events,
            secret=secret,
            headers=headers or {}
        )

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO webhooks (
                webhook_id, name, url, events, secret, is_active, headers, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            webhook.webhook_id,
            webhook.name,
            webhook.url,
            json.dumps(webhook.events),
            webhook.secret,
            1 if webhook.is_active else 0,
            json.dumps(webhook.headers),
            webhook.created_at
        ))

        conn.commit()
        conn.close()

        logger.info(f"Created webhook: {webhook_id} -> {url}")
        return webhook

    def update_webhook(
        self,
        webhook_id: str,
        name: str = None,
        url: str = None,
        events: List[str] = None,
        secret: str = None,
        is_active: bool = None,
        headers: Dict[str, str] = None
    ) -> bool:
        """Update an existing webhook"""
        conn = self._get_conn()
        cursor = conn.cursor()

        updates = []
        params = []

        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if url is not None:
            updates.append("url = ?")
            params.append(url)
        if events is not None:
            updates.append("events = ?")
            params.append(json.dumps(events))
        if secret is not None:
            updates.append("secret = ?")
            params.append(secret)
        if is_active is not None:
            updates.append("is_active = ?")
            params.append(1 if is_active else 0)
        if headers is not None:
            updates.append("headers = ?")
            params.append(json.dumps(headers))

        if not updates:
            conn.close()
            return False

        updates.append("updated_at = ?")
        params.append(datetime.utcnow().isoformat())
        params.append(webhook_id)

        cursor.execute(f"""
            UPDATE webhooks SET {', '.join(updates)}
            WHERE webhook_id = ?
        """, params)

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return success

    def delete_webhook(self, webhook_id: str) -> bool:
        """Delete a webhook"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("DELETE FROM webhooks WHERE webhook_id = ?", (webhook_id,))
        success = cursor.rowcount > 0

        conn.commit()
        conn.close()

        return success

    def get_webhook(self, webhook_id: str) -> Optional[Dict[str, Any]]:
        """Get a webhook by ID"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM webhooks WHERE webhook_id = ?", (webhook_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        return self._row_to_webhook(row)

    def list_webhooks(self, active_only: bool = False) -> List[Dict[str, Any]]:
        """List all webhooks"""
        conn = self._get_conn()
        cursor = conn.cursor()

        if active_only:
            cursor.execute("SELECT * FROM webhooks WHERE is_active = 1 ORDER BY created_at DESC")
        else:
            cursor.execute("SELECT * FROM webhooks ORDER BY created_at DESC")

        webhooks = [self._row_to_webhook(row) for row in cursor.fetchall()]
        conn.close()

        return webhooks

    def _row_to_webhook(self, row) -> Dict[str, Any]:
        """Convert database row to webhook dict"""
        row_dict = dict(row)
        return {
            "webhook_id": row_dict.get("webhook_id"),
            "name": row_dict.get("name"),
            "url": row_dict.get("url"),
            "events": json.loads(row_dict["events"]) if row_dict.get("events") else [],
            "secret": row_dict.get("secret"),
            "is_active": bool(row_dict.get("is_active", True)),
            "headers": json.loads(row_dict["headers"]) if row_dict.get("headers") else {},
            "created_at": row_dict.get("created_at"),
            "updated_at": row_dict.get("updated_at")
        }

    # =========================================================================
    # EVENT DISPATCH
    # =========================================================================

    async def dispatch_event(
        self,
        event: str,
        data: Dict[str, Any],
        call_sid: str = None
    ):
        """
        Dispatch an event to all subscribed webhooks.

        Args:
            event: Event type (e.g., "call.started")
            data: Event payload data
            call_sid: Associated call SID (optional)
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Find webhooks subscribed to this event
        cursor.execute("""
            SELECT * FROM webhooks
            WHERE is_active = 1
        """)

        webhooks = cursor.fetchall()
        conn.close()

        # Build payload
        payload = {
            "event": event,
            "timestamp": datetime.utcnow().isoformat(),
            "data": data
        }
        if call_sid:
            payload["call_sid"] = call_sid

        # Dispatch to each subscribed webhook
        tasks = []
        for wh in webhooks:
            events = json.loads(wh["events"]) if wh["events"] else []
            if event in events or "*" in events:
                tasks.append(self._send_webhook(
                    webhook_id=wh["webhook_id"],
                    url=wh["url"],
                    payload=payload,
                    secret=wh["secret"],
                    headers=json.loads(wh["headers"]) if wh["headers"] else {}
                ))

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _send_webhook(
        self,
        webhook_id: str,
        url: str,
        payload: Dict[str, Any],
        secret: str = None,
        headers: Dict[str, str] = None
    ) -> bool:
        """Send a webhook request"""
        import uuid

        delivery_id = f"del_{uuid.uuid4().hex[:12]}"

        # Prepare headers
        req_headers = {
            "Content-Type": "application/json",
            "User-Agent": "CallAgent-Webhook/1.0",
            "X-Webhook-ID": webhook_id,
            "X-Delivery-ID": delivery_id
        }

        # Add custom headers
        if headers:
            req_headers.update(headers)

        # Add HMAC signature if secret is configured
        payload_bytes = json.dumps(payload).encode('utf-8')
        if secret:
            signature = hmac.new(
                secret.encode('utf-8'),
                payload_bytes,
                hashlib.sha256
            ).hexdigest()
            req_headers["X-Webhook-Signature"] = f"sha256={signature}"

        # Record delivery attempt
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO webhook_deliveries (
                delivery_id, webhook_id, event, payload, status, attempts, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            delivery_id,
            webhook_id,
            payload.get("event"),
            json.dumps(payload),
            DeliveryStatus.PENDING.value,
            1,
            datetime.utcnow().isoformat()
        ))
        conn.commit()
        conn.close()

        # Send request
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    data=payload_bytes,
                    headers=req_headers,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    response_body = await response.text()

                    # Update delivery status
                    self._update_delivery(
                        delivery_id,
                        status=DeliveryStatus.DELIVERED if response.status < 400 else DeliveryStatus.FAILED,
                        response_code=response.status,
                        response_body=response_body[:500]
                    )

                    if response.status < 400:
                        logger.debug(f"Webhook delivered: {delivery_id} -> {url}")
                        return True
                    else:
                        logger.warning(f"Webhook failed: {delivery_id} -> {response.status}")
                        return False

        except Exception as e:
            self._update_delivery(
                delivery_id,
                status=DeliveryStatus.FAILED,
                error_message=str(e)[:500]
            )
            logger.error(f"Webhook error: {delivery_id} -> {e}")
            return False

    def _update_delivery(
        self,
        delivery_id: str,
        status: DeliveryStatus,
        response_code: int = None,
        response_body: str = None,
        error_message: str = None
    ):
        """Update delivery status"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE webhook_deliveries
            SET status = ?, response_code = ?, response_body = ?,
                error_message = ?, last_attempt = ?
            WHERE delivery_id = ?
        """, (
            status.value,
            response_code,
            response_body,
            error_message,
            datetime.utcnow().isoformat(),
            delivery_id
        ))

        conn.commit()
        conn.close()

    # =========================================================================
    # RETRY LOGIC
    # =========================================================================

    async def retry_failed_deliveries(self):
        """Retry failed webhook deliveries"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT d.*, w.url, w.secret, w.headers
            FROM webhook_deliveries d
            JOIN webhooks w ON d.webhook_id = w.webhook_id
            WHERE d.status = 'failed' AND d.attempts < ?
            ORDER BY d.created_at
            LIMIT 50
        """, (self.MAX_RETRIES,))

        deliveries = cursor.fetchall()
        conn.close()

        retried = 0
        for delivery in deliveries:
            # Check if enough time has passed for retry
            last_attempt = delivery["last_attempt"]
            if last_attempt:
                try:
                    last_dt = datetime.fromisoformat(last_attempt)
                    delay = self.RETRY_DELAYS[min(delivery["attempts"] - 1, len(self.RETRY_DELAYS) - 1)]
                    if datetime.utcnow() < last_dt + timedelta(seconds=delay):
                        continue
                except:
                    pass

            # Retry
            payload = json.loads(delivery["payload"])
            headers = json.loads(delivery["headers"]) if delivery["headers"] else {}

            success = await self._retry_delivery(
                delivery_id=delivery["delivery_id"],
                url=delivery["url"],
                payload=payload,
                secret=delivery["secret"],
                headers=headers,
                attempt=delivery["attempts"] + 1
            )

            if success:
                retried += 1

        return retried

    async def _retry_delivery(
        self,
        delivery_id: str,
        url: str,
        payload: Dict[str, Any],
        secret: str,
        headers: Dict[str, str],
        attempt: int
    ) -> bool:
        """Retry a specific delivery"""
        # Update attempt count
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE webhook_deliveries
            SET status = 'retrying', attempts = ?
            WHERE delivery_id = ?
        """, (attempt, delivery_id))
        conn.commit()
        conn.close()

        # Prepare headers
        req_headers = {
            "Content-Type": "application/json",
            "User-Agent": "CallAgent-Webhook/1.0",
            "X-Delivery-ID": delivery_id,
            "X-Retry-Attempt": str(attempt)
        }
        if headers:
            req_headers.update(headers)

        payload_bytes = json.dumps(payload).encode('utf-8')
        if secret:
            signature = hmac.new(
                secret.encode('utf-8'),
                payload_bytes,
                hashlib.sha256
            ).hexdigest()
            req_headers["X-Webhook-Signature"] = f"sha256={signature}"

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    data=payload_bytes,
                    headers=req_headers,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    response_body = await response.text()

                    self._update_delivery(
                        delivery_id,
                        status=DeliveryStatus.DELIVERED if response.status < 400 else DeliveryStatus.FAILED,
                        response_code=response.status,
                        response_body=response_body[:500]
                    )

                    return response.status < 400

        except Exception as e:
            self._update_delivery(
                delivery_id,
                status=DeliveryStatus.FAILED,
                error_message=str(e)[:500]
            )
            return False

    # =========================================================================
    # DELIVERY HISTORY
    # =========================================================================

    def get_deliveries(
        self,
        webhook_id: str = None,
        status: str = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get webhook deliveries with optional filters"""
        conn = self._get_conn()
        cursor = conn.cursor()

        conditions = []
        params = []

        if webhook_id:
            conditions.append("webhook_id = ?")
            params.append(webhook_id)
        if status:
            conditions.append("status = ?")
            params.append(status)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        cursor.execute(f"""
            SELECT * FROM webhook_deliveries
            {where_clause}
            ORDER BY created_at DESC
            LIMIT ?
        """, params + [limit])

        deliveries = []
        for row in cursor.fetchall():
            deliveries.append({
                "delivery_id": row["delivery_id"],
                "webhook_id": row["webhook_id"],
                "event": row["event"],
                "status": row["status"],
                "attempts": row["attempts"],
                "response_code": row["response_code"],
                "error_message": row["error_message"],
                "created_at": row["created_at"],
                "last_attempt": row["last_attempt"]
            })

        conn.close()
        return deliveries

    def get_delivery_stats(self) -> Dict[str, Any]:
        """Get delivery statistics"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN status = 'delivered' THEN 1 ELSE 0 END) as delivered,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending,
                SUM(CASE WHEN status = 'retrying' THEN 1 ELSE 0 END) as retrying
            FROM webhook_deliveries
        """)

        row = cursor.fetchone()
        conn.close()

        total = row["total"] or 0
        delivered = row["delivered"] or 0

        return {
            "total_deliveries": total,
            "delivered": delivered,
            "failed": row["failed"] or 0,
            "pending": row["pending"] or 0,
            "retrying": row["retrying"] or 0,
            "success_rate": round(delivered / total * 100, 1) if total > 0 else 0
        }


# ============================================================================
# HELPER FUNCTIONS FOR EVENT DISPATCH
# ============================================================================

async def emit_webhook_event(event: str, data: Dict[str, Any], call_sid: str = None):
    """
    Convenience function to dispatch webhook events from anywhere.

    Usage:
        await emit_webhook_event("call.started", {"customer_name": "John"}, call_sid="CA123")
    """
    service = get_webhook_service()
    await service.dispatch_event(event, data, call_sid)


# ============================================================================
# SINGLETON
# ============================================================================

_webhook_service: Optional[WebhookService] = None

def get_webhook_service() -> WebhookService:
    """Get or create WebhookService singleton"""
    global _webhook_service
    if _webhook_service is None:
        _webhook_service = WebhookService()
    return _webhook_service