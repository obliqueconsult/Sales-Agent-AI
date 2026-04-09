# services/action_hub.py
"""
Action Hub - Extracts, manages, and executes actions from AI call analysis.

Components:
- Pydantic schemas (DTOs)
- ActionExtractor: Extracts actions from call transcripts
- ActionMerger: Deduplicates/merges similar actions
- ActionService: CRUD operations
- ExecutionService: Executes actions via pluggable providers
- Integration Providers: Email, Document, CallScheduler, Task
"""

import os
import re
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, validator
import asyncio
from openai import OpenAI

# Import database operations
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.db.db import ActionDB, CallDB

logger = logging.getLogger(__name__)

# LLM-based action extraction
ACTIONS_LLM_MODEL = os.getenv("ACTIONS_LLM_MODEL", "gpt-4o-mini")
ACTIONS_LLM_ENABLED = os.getenv("ACTIONS_LLM_ENABLED", "true").lower() in ("1", "true", "yes", "y")
_actions_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None


# ============================================================================
# ENUMS
# ============================================================================

class ActionType(str, Enum):
    SEND_EMAIL = "SEND_EMAIL"
    SEND_DOCUMENT = "SEND_DOCUMENT"
    FOLLOWUP_CALL = "FOLLOWUP_CALL"
    ESCALATE = "ESCALATE"
    CREATE_TASK = "CREATE_TASK"
    OTHER = "OTHER"


class ActionPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class ActionStatus(str, Enum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    CANCELED = "CANCELED"


class ExecutionStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


# ============================================================================
# PYDANTIC SCHEMAS (DTOs)
# ============================================================================

class Evidence(BaseModel):
    """Evidence from call transcript supporting an action"""
    transcript_quotes: List[str] = Field(default_factory=list)
    timestamps: List[str] = Field(default_factory=list)
    call_ids: List[str] = Field(default_factory=list)


class ActionBase(BaseModel):
    """Base action schema"""
    action_type: ActionType
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    priority: ActionPriority = ActionPriority.MEDIUM
    due_at: Optional[str] = None
    owner_id: Optional[str] = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    customer_phone: Optional[str] = None
    customer_name: Optional[str] = None


class ActionCreate(ActionBase):
    """Schema for creating an action"""
    evidence: Optional[Evidence] = None
    call_sids: Optional[List[str]] = None


class ActionUpdate(BaseModel):
    """Schema for updating an action"""
    status: Optional[ActionStatus] = None
    owner_id: Optional[str] = None
    due_at: Optional[str] = None
    priority: Optional[ActionPriority] = None
    notes: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None


class ActionResponse(BaseModel):
    """Schema for action response - UI-friendly format"""
    id: int
    type: ActionType = Field(..., description="Action type (aliased from action_type)")
    title: str
    description: Optional[str] = None
    priority: ActionPriority
    status: ActionStatus
    due_at: Optional[str] = None
    owner_id: Optional[str] = None
    confidence: float = Field(default=1.0)
    customer_phone: Optional[str] = None
    customer_name: Optional[str] = None
    evidence_quotes: List[str] = Field(default_factory=list, description="Flat list of transcript quotes")
    notes: Optional[str] = None
    call_sids: List[str] = Field(default_factory=list)
    call_count: int = 0
    created_at: str
    updated_at: Optional[str] = None

    class Config:
        from_attributes = True
        populate_by_name = True


class ActionListResponse(BaseModel):
    """Schema for paginated action list"""
    items: List[ActionResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class ActionListParams(BaseModel):
    """Query parameters for listing actions"""
    date: Optional[str] = None  # "today" or ISO date
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    status: Optional[ActionStatus] = None
    owner_id: Optional[str] = None
    action_type: Optional[ActionType] = None
    priority: Optional[ActionPriority] = None
    customer_phone: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
    sort_by: str = Field(default="created_at")
    sort_order: str = Field(default="DESC")


# Execution schemas
class EmailPayload(BaseModel):
    """Payload for sending email"""
    to: str
    subject: str
    body: str
    attachments: Optional[List[str]] = None
    cc: Optional[List[str]] = None
    bcc: Optional[List[str]] = None


class DocumentPayload(BaseModel):
    """Payload for sending document"""
    doc_id: str
    channel: str = "email"  # email, sms, link
    recipient: str
    message: Optional[str] = None


class FollowupCallPayload(BaseModel):
    """Payload for scheduling follow-up call"""
    phone_number: str
    scheduled_time: str
    script_id: Optional[str] = None
    notes: Optional[str] = None


class EscalatePayload(BaseModel):
    """Payload for escalating to team"""
    team_id: str
    urgency: str = "normal"  # normal, urgent, critical
    message: str
    context: Optional[Dict[str, Any]] = None


class TaskPayload(BaseModel):
    """Payload for creating external task"""
    title: str
    description: Optional[str] = None
    assignee_id: Optional[str] = None
    due_date: Optional[str] = None
    project_id: Optional[str] = None


class ExecuteActionRequest(BaseModel):
    """Request to execute an action"""
    idempotency_key: str = Field(..., min_length=1, max_length=100)
    executor_id: Optional[str] = None
    payload: Dict[str, Any]


class ExecutionResult(BaseModel):
    """Result of action execution"""
    execution_id: int
    action_id: int
    status: ExecutionStatus
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    is_duplicate: bool = False
    executed_at: str
    completed_at: Optional[str] = None


class ExecuteActionResponse(BaseModel):
    """Response from executing an action"""
    execution: ExecutionResult
    action_status: ActionStatus
    message: str


# ============================================================================
# INTEGRATION PROVIDERS (PLUGGABLE)
# ============================================================================

class EmailProvider(ABC):
    """Abstract base for email providers"""

    @abstractmethod
    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        attachments: List[str] = None,
        cc: List[str] = None,
        bcc: List[str] = None
    ) -> Dict[str, Any]:
        """Send email and return result"""
        pass


class DocumentProvider(ABC):
    """Abstract base for document providers"""

    @abstractmethod
    async def resolve(self, doc_id: str) -> Dict[str, Any]:
        """Resolve document ID to link/blob"""
        pass

    @abstractmethod
    async def share(
        self,
        doc_id: str,
        channel: str,
        recipient: str,
        message: str = None
    ) -> Dict[str, Any]:
        """Share document via channel"""
        pass


class CallSchedulerProvider(ABC):
    """Abstract base for call scheduling"""

    @abstractmethod
    async def schedule_followup(
        self,
        phone_number: str,
        scheduled_time: str,
        script_id: str = None,
        notes: str = None
    ) -> Dict[str, Any]:
        """Schedule a follow-up call"""
        pass


class TaskProvider(ABC):
    """Abstract base for external task creation"""

    @abstractmethod
    async def create_task(
        self,
        title: str,
        description: str = None,
        assignee_id: str = None,
        due_date: str = None,
        project_id: str = None
    ) -> Dict[str, Any]:
        """Create task in external system"""
        pass


class EscalationProvider(ABC):
    """Abstract base for escalation handling"""

    @abstractmethod
    async def escalate(
        self,
        team_id: str,
        urgency: str,
        message: str,
        context: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """Escalate to team"""
        pass


# ============================================================================
# MOCK PROVIDERS (FOR TESTING)
# ============================================================================

class MockEmailProvider(EmailProvider):
    """Mock email provider for testing"""

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        attachments: List[str] = None,
        cc: List[str] = None,
        bcc: List[str] = None
    ) -> Dict[str, Any]:
        logger.info(f"[MOCK EMAIL] To: {to}, Subject: {subject}")
        return {
            "success": True,
            "message_id": f"mock-{datetime.utcnow().timestamp()}",
            "provider": "mock",
            "to": to,
            "subject": subject
        }


class MockDocumentProvider(DocumentProvider):
    """Mock document provider for testing"""

    async def resolve(self, doc_id: str) -> Dict[str, Any]:
        return {
            "doc_id": doc_id,
            "url": f"https://docs.example.com/{doc_id}",
            "name": f"Document {doc_id}",
            "mime_type": "application/pdf"
        }

    async def share(
        self,
        doc_id: str,
        channel: str,
        recipient: str,
        message: str = None
    ) -> Dict[str, Any]:
        logger.info(f"[MOCK DOC] Sharing {doc_id} via {channel} to {recipient}")
        return {
            "success": True,
            "doc_id": doc_id,
            "channel": channel,
            "recipient": recipient,
            "share_link": f"https://docs.example.com/share/{doc_id}"
        }


class MockCallSchedulerProvider(CallSchedulerProvider):
    """Mock call scheduler for testing"""

    async def schedule_followup(
        self,
        phone_number: str,
        scheduled_time: str,
        script_id: str = None,
        notes: str = None
    ) -> Dict[str, Any]:
        logger.info(f"[MOCK CALL] Scheduling call to {phone_number} at {scheduled_time}")
        return {
            "success": True,
            "scheduled_call_id": f"call-{datetime.utcnow().timestamp()}",
            "phone_number": phone_number,
            "scheduled_time": scheduled_time,
            "script_id": script_id
        }


class MockTaskProvider(TaskProvider):
    """Mock task provider for testing"""

    async def create_task(
        self,
        title: str,
        description: str = None,
        assignee_id: str = None,
        due_date: str = None,
        project_id: str = None
    ) -> Dict[str, Any]:
        logger.info(f"[MOCK TASK] Creating task: {title}")
        return {
            "success": True,
            "task_id": f"task-{datetime.utcnow().timestamp()}",
            "title": title,
            "url": f"https://tasks.example.com/task-123"
        }


class MockEscalationProvider(EscalationProvider):
    """Mock escalation provider for testing"""

    async def escalate(
        self,
        team_id: str,
        urgency: str,
        message: str,
        context: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        logger.info(f"[MOCK ESCALATE] To team {team_id} ({urgency}): {message}")
        return {
            "success": True,
            "ticket_id": f"ticket-{datetime.utcnow().timestamp()}",
            "team_id": team_id,
            "urgency": urgency
        }


# ============================================================================
# ACTION EXTRACTOR
# ============================================================================

class ActionExtractor:
    """Extracts actionable items from call transcripts"""

    # Keywords that indicate different action types
    ACTION_KEYWORDS = {
        ActionType.SEND_EMAIL: [
            "send email", "email me", "send information", "email the details",
            "send the offer", "email proposal", "send quote", "mail me",
            "send me the details", "send me details", "send me info",
            "send me information", "email the info", "email me the details"
        ],
        ActionType.SEND_DOCUMENT: [
            "send document", "send brochure", "send contract", "send agreement",
            "send pricing", "send materials", "send information packet"
        ],
        ActionType.FOLLOWUP_CALL: [
            "call back", "callback", "call me back", "call tomorrow",
            "call next week", "call later", "follow up call", "reschedule",
            "call at", "call in the morning", "call in the afternoon"
        ],
        ActionType.ESCALATE: [
            "speak to manager", "talk to supervisor", "escalate", "complaint",
            "not satisfied", "very upset", "speak to someone else"
        ],
        ActionType.CREATE_TASK: [
            "remind me", "set reminder", "note that", "add to list",
            "schedule meeting", "book appointment"
        ]
    }

    # Priority indicators
    PRIORITY_INDICATORS = {
        ActionPriority.HIGH: [
            "urgent", "asap", "immediately", "right away", "critical",
            "very interested", "ready to buy", "want to proceed"
        ],
        ActionPriority.LOW: [
            "not urgent", "whenever", "no rush", "maybe later",
            "just curious", "not sure yet"
        ]
    }

    def __init__(self, use_llm: Optional[bool] = None):
        """
        Initialize extractor

        Args:
            use_llm: Whether to use LLM for advanced extraction (default from env)
        """
        if use_llm is None:
            self.use_llm = ACTIONS_LLM_ENABLED
        else:
            self.use_llm = use_llm
        if self.use_llm and not _actions_client:
            logger.warning("ACTIONS_LLM_ENABLED is true but OPENAI_API_KEY is not set. Falling back to patterns.")
            self.use_llm = False

    def _normalize_action_type(self, value: str) -> Optional[ActionType]:
        if not value:
            return None
        normalized = re.sub(r"[^A-Z_]", "_", str(value).upper()).strip("_")
        aliases = {
            "EMAIL": "SEND_EMAIL",
            "SEND_EMAIL": "SEND_EMAIL",
            "SEND_EMAILS": "SEND_EMAIL",
            "SEND_DOCUMENT": "SEND_DOCUMENT",
            "DOCUMENT": "SEND_DOCUMENT",
            "FOLLOW_UP_CALL": "FOLLOWUP_CALL",
            "FOLLOWUP_CALL": "FOLLOWUP_CALL",
            "CALL_BACK": "FOLLOWUP_CALL",
            "CALLBACK": "FOLLOWUP_CALL",
            "ESCALATE": "ESCALATE",
            "ESCALATION": "ESCALATE",
            "TASK": "CREATE_TASK",
            "CREATE_TASK": "CREATE_TASK",
            "OTHER": "OTHER",
        }
        mapped = aliases.get(normalized)
        if not mapped:
            return None
        return ActionType(mapped)

    def _normalize_priority(self, value: str) -> ActionPriority:
        if not value:
            return ActionPriority.MEDIUM
        normalized = str(value).upper()
        if normalized in ("HIGH", "URGENT"):
            return ActionPriority.HIGH
        if normalized in ("LOW", "MINOR"):
            return ActionPriority.LOW
        return ActionPriority.MEDIUM

    def _extract_with_llm(self, transcript: List[Dict], call_metadata: Dict) -> List[ActionCreate]:
        if not _actions_client:
            return []

        customer_name = call_metadata.get("customer_name") if call_metadata else None
        customer_phone = call_metadata.get("customer_phone") if call_metadata else None
        outcome = call_metadata.get("outcome") if call_metadata else None
        interested = call_metadata.get("interested") if call_metadata else None
        sentiment = call_metadata.get("sentiment") if call_metadata else None

        formatted = []
        for msg in transcript:
            speaker = "AGENT" if msg.get("speaker") != "customer" else "CUSTOMER"
            formatted.append(f"{speaker}: {msg.get('text', '')}")
        transcript_text = "\n".join(formatted)

        prompt = f"""You are an expert sales call analyst. Extract ONLY concrete follow-up actions.

Call context:
- customer_name: {customer_name}
- customer_phone: {customer_phone}
- outcome: {outcome}
- interested: {interested}
- sentiment: {sentiment}

Transcript:
{transcript_text}

Return JSON only with this exact schema:
{{
  "actions": [
    {{
      "action_type": "SEND_EMAIL|SEND_DOCUMENT|FOLLOWUP_CALL|ESCALATE|CREATE_TASK|OTHER",
      "title": "short actionable title",
      "description": "why this action is needed",
      "priority": "LOW|MEDIUM|HIGH",
      "confidence": 0.0-1.0,
      "evidence_quotes": ["exact quote 1", "exact quote 2"],
      "due_at": "YYYY-MM-DD or null"
    }}
  ]
}}

Rules:
- Only include actions that are clearly requested or implied.
- If customer asked for an email or provided an email address, include SEND_EMAIL.
- Do NOT invent actions.
- If no actions, return {{ "actions": [] }}.
"""

        try:
            response = _actions_client.chat.completions.create(
                model=ACTIONS_LLM_MODEL,
                messages=[
                    {"role": "system", "content": "Return valid JSON only."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=700,
            )
            content = (response.choices[0].message.content or "").strip()
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]
            data = json.loads(content.strip())
        except Exception as e:
            logger.warning(f"LLM action extraction failed: {e}")
            return []

        actions = []
        for item in data.get("actions", []) if isinstance(data, dict) else []:
            action_type = self._normalize_action_type(item.get("action_type"))
            if not action_type:
                continue
            priority = self._normalize_priority(item.get("priority"))
            confidence = item.get("confidence", 0.8)
            try:
                confidence = float(confidence)
            except (TypeError, ValueError):
                confidence = 0.8
            confidence = max(0.0, min(confidence, 1.0))

            evidence_quotes = item.get("evidence_quotes") or []
            if not isinstance(evidence_quotes, list):
                evidence_quotes = []

            actions.append(
                ActionCreate(
                    action_type=action_type,
                    title=item.get("title") or self._generate_title(action_type, customer_name, "follow-up"),
                    description=item.get("description") or "Action extracted from call",
                    priority=priority,
                    confidence=confidence,
                    due_at=item.get("due_at"),
                    evidence=Evidence(
                        transcript_quotes=evidence_quotes[:3],
                        call_ids=[call_metadata.get("call_sid")] if call_metadata else []
                    ),
                    customer_phone=customer_phone,
                    customer_name=customer_name,
                    call_sids=[call_metadata.get("call_sid")] if call_metadata else None
                )
            )

        return actions

    def extract_from_call(
        self,
        call_sid: str,
        transcript: List[Dict],
        call_metadata: Dict = None
    ) -> List[ActionCreate]:
        """
        Extract actions from a call transcript with enhanced analysis

        Args:
            call_sid: The call SID
            transcript: List of messages [{"speaker": "bot/customer", "text": "..."}]
            call_metadata: Optional call metadata (outcome, interested, sentiment, etc.)

        Returns:
            List of ActionCreate objects
        """
        actions = []
        full_text = " ".join([m.get("text", "") for m in transcript]).lower()

        # Get customer info from metadata
        customer_phone = call_metadata.get("customer_phone") if call_metadata else None
        customer_name = call_metadata.get("customer_name") if call_metadata else None
        outcome = call_metadata.get("outcome") if call_metadata else None
        interested = call_metadata.get("interested") if call_metadata else None

        # Get enhanced analysis data from metadata
        metadata = call_metadata.get("metadata", {}) if call_metadata else {}
        analysis = metadata.get("analysis", {}) if isinstance(metadata, dict) else {}
        sentiment = call_metadata.get("sentiment") if call_metadata else None
        sentiment_score = call_metadata.get("sentiment_score") if call_metadata else None
        sentiment_trend = analysis.get("sentiment_trend", "stable")
        final_stage = metadata.get("final_stage") if isinstance(metadata, dict) else None

        # Build context for priority determination
        priority_context = {
            "interested": interested,
            "sentiment": sentiment,
            "sentiment_score": sentiment_score,
            "sentiment_trend": sentiment_trend,
            "final_stage": final_stage,
            "outcome": outcome
        }

        # LLM extraction (preferred if enabled)
        if self.use_llm:
            llm_actions = self._extract_with_llm(transcript, {
                **(call_metadata or {}),
                "call_sid": call_sid
            })
            if llm_actions:
                actions.extend(llm_actions)

        # Extract based on keywords (fallback or supplement)
        for action_type, keywords in self.ACTION_KEYWORDS.items():
            for keyword in keywords:
                if keyword in full_text:
                    # Find the quote containing the keyword
                    quote = self._extract_quote(transcript, keyword)

                    # Determine priority using enhanced context
                    priority = self._determine_priority(full_text, priority_context)

                    # Generate title
                    title = self._generate_title(action_type, customer_name, keyword)

                    # Calculate confidence based on context
                    confidence = self._calculate_confidence(action_type, priority_context)

                    action = ActionCreate(
                        action_type=action_type,
                        title=title,
                        description=f"Customer requested: {keyword}",
                        priority=priority,
                        confidence=confidence,
                        evidence=Evidence(
                            transcript_quotes=[quote] if quote else [],
                            call_ids=[call_sid]
                        ),
                        customer_phone=customer_phone,
                        customer_name=customer_name,
                        call_sids=[call_sid]
                    )
                    # Avoid duplicates when LLM already returned same type
                    if not any(a.action_type == action.action_type for a in actions):
                        actions.append(action)
                    break  # Only one action per type

        # Explicit email request detection (email address or common phrasing)
        if not any(a.action_type == ActionType.SEND_EMAIL for a in actions):
            import re

            email_match = re.search(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", full_text, re.IGNORECASE)
            email_keywords = [
                "email", "mail me", "send me the details", "send me details",
                "send me info", "send me information"
            ]
            if email_match or any(k in full_text for k in email_keywords):
                quote = None
                for key in ["mail me", "email", "send me the details", "send me details", "send me information"]:
                    quote = self._extract_quote(transcript, key)
                    if quote:
                        break

                priority = self._determine_priority(full_text, priority_context)
                title = self._generate_title(ActionType.SEND_EMAIL, customer_name, "email request")
                confidence = self._calculate_confidence(ActionType.SEND_EMAIL, priority_context)

                action = ActionCreate(
                    action_type=ActionType.SEND_EMAIL,
                    title=title,
                    description="Customer requested details via email",
                    priority=priority,
                    confidence=confidence,
                    evidence=Evidence(
                        transcript_quotes=[quote] if quote else [],
                        call_ids=[call_sid]
                    ),
                    customer_phone=customer_phone,
                    customer_name=customer_name,
                    call_sids=[call_sid]
                )
                actions.append(action)

        # Auto-generate follow-up action for interested customers
        if interested and not any(a.action_type == ActionType.FOLLOWUP_CALL for a in actions):
            # Higher confidence if sentiment is positive and improving
            confidence = 0.9
            if sentiment == "positive" and sentiment_trend == "improving":
                confidence = 0.95

            action = ActionCreate(
                action_type=ActionType.FOLLOWUP_CALL,
                title=f"Follow up with {customer_name or customer_phone or 'customer'}",
                description=f"Customer expressed interest during call. Sentiment: {sentiment or 'neutral'}, Trend: {sentiment_trend}",
                priority=ActionPriority.HIGH,
                confidence=confidence,
                evidence=Evidence(
                    transcript_quotes=["Customer expressed interest"],
                    call_ids=[call_sid]
                ),
                customer_phone=customer_phone,
                customer_name=customer_name,
                call_sids=[call_sid]
            )
            actions.append(action)

        # Auto-generate escalation for negative outcomes or frustrated sentiment
        needs_escalation = (
            outcome in ["complaint", "escalate", "angry", "frustrated"] or
            (sentiment == "frustrated" and sentiment_score and sentiment_score < 0.3) or
            (sentiment == "negative" and sentiment_trend == "declining")
        )

        if needs_escalation and not any(a.action_type == ActionType.ESCALATE for a in actions):
            reason = f"Outcome: {outcome}" if outcome else f"Sentiment: {sentiment} ({sentiment_trend})"
            action = ActionCreate(
                action_type=ActionType.ESCALATE,
                title=f"Escalate: {customer_name or customer_phone or 'customer'}",
                description=f"Customer needs attention. {reason}",
                priority=ActionPriority.HIGH,
                confidence=0.95,
                evidence=Evidence(
                    transcript_quotes=[reason],
                    call_ids=[call_sid]
                ),
                customer_phone=customer_phone,
                customer_name=customer_name,
                call_sids=[call_sid]
            )
            actions.append(action)

        # Auto-generate callback action for specific outcomes
        if outcome in ["callback_requested", "voicemail", "no_answer"]:
            action = ActionCreate(
                action_type=ActionType.FOLLOWUP_CALL,
                title=f"Callback: {customer_name or customer_phone or 'customer'}",
                description=f"Call ended with: {outcome}. Retry needed.",
                priority=ActionPriority.MEDIUM,
                confidence=0.85,
                evidence=Evidence(
                    transcript_quotes=[f"Call outcome: {outcome}"],
                    call_ids=[call_sid]
                ),
                customer_phone=customer_phone,
                customer_name=customer_name,
                call_sids=[call_sid]
            )
            actions.append(action)

        return actions

    def _calculate_confidence(self, action_type: ActionType, context: Dict) -> float:
        """Calculate confidence score based on context"""
        base_confidence = 0.8

        # Boost confidence for positive sentiment
        if context.get("sentiment") == "positive":
            base_confidence += 0.05
        elif context.get("sentiment") == "negative":
            base_confidence -= 0.1

        # Boost for interested customers
        if context.get("interested"):
            base_confidence += 0.05

        # Boost for improving trend
        if context.get("sentiment_trend") == "improving":
            base_confidence += 0.05
        elif context.get("sentiment_trend") == "declining":
            base_confidence -= 0.05

        # Ensure bounds
        return max(0.5, min(0.99, base_confidence))

    def _extract_quote(self, transcript: List[Dict], keyword: str) -> str:
        """Extract quote containing keyword from transcript"""
        for msg in transcript:
            text = msg.get("text", "")
            if keyword.lower() in text.lower():
                # Return truncated quote
                return text[:200] + "..." if len(text) > 200 else text
        return None

    def _determine_priority(self, text: str, context: Dict = None) -> ActionPriority:
        """Determine action priority based on text analysis and call context"""
        text_lower = text.lower()
        context = context or {}

        # Check high priority indicators in text
        for indicator in self.PRIORITY_INDICATORS[ActionPriority.HIGH]:
            if indicator in text_lower:
                return ActionPriority.HIGH

        # Check low priority indicators in text
        for indicator in self.PRIORITY_INDICATORS[ActionPriority.LOW]:
            if indicator in text_lower:
                return ActionPriority.LOW

        # Use context for priority determination
        interested = context.get("interested")
        sentiment = context.get("sentiment")
        sentiment_score = context.get("sentiment_score")
        sentiment_trend = context.get("sentiment_trend")
        final_stage = context.get("final_stage")

        # Interested customers are high priority
        if interested:
            return ActionPriority.HIGH

        # Positive sentiment with improving trend = high priority
        if sentiment == "positive" and sentiment_trend == "improving":
            return ActionPriority.HIGH

        # Frustrated or declining sentiment = high priority (needs attention)
        if sentiment == "frustrated" or sentiment_trend == "declining":
            return ActionPriority.HIGH

        # High sentiment score = medium-high priority
        if sentiment_score and sentiment_score > 0.7:
            return ActionPriority.HIGH

        # Low sentiment score = potential issue
        if sentiment_score and sentiment_score < 0.3:
            return ActionPriority.HIGH

        # Later stage conversations are more important
        if final_stage in ["conversion", "closing", "service_presentation"]:
            return ActionPriority.HIGH
        elif final_stage in ["qualification", "needs_discovery"]:
            return ActionPriority.MEDIUM

        return ActionPriority.MEDIUM

    def _generate_title(
        self,
        action_type: ActionType,
        customer_name: str = None,
        keyword: str = None
    ) -> str:
        """Generate action title"""
        name = customer_name or "Customer"

        titles = {
            ActionType.SEND_EMAIL: f"Send email to {name}",
            ActionType.SEND_DOCUMENT: f"Send document to {name}",
            ActionType.FOLLOWUP_CALL: f"Follow up call with {name}",
            ActionType.ESCALATE: f"Escalate case for {name}",
            ActionType.CREATE_TASK: f"Task for {name}",
            ActionType.OTHER: f"Action for {name}"
        }

        return titles.get(action_type, f"Action for {name}")


# ============================================================================
# ACTION MERGER
# ============================================================================

class ActionMerger:
    """Handles deduplication and merging of similar actions"""

    def __init__(self):
        pass

    def find_and_merge(self, new_action: ActionCreate) -> int:
        """
        Find similar existing action and merge, or create new

        Args:
            new_action: The new action to potentially merge

        Returns:
            action_id: ID of merged or newly created action
        """
        if not new_action.customer_phone:
            # Can't merge without customer identifier
            return self._create_action(new_action)

        # Look for similar open action
        existing = ActionDB.find_similar_action(
            customer_phone=new_action.customer_phone,
            action_type=new_action.action_type.value,
            status='OPEN'
        )

        if existing:
            # Merge: add call links and update evidence
            action_id = existing['id']

            # Link new calls
            if new_action.call_sids:
                for call_sid in new_action.call_sids:
                    ActionDB.link_call_to_action(action_id, call_sid)

            # Update evidence (append quotes)
            if new_action.evidence:
                current_evidence = existing.get('evidence') or {}
                if isinstance(current_evidence, str):
                    try:
                        current_evidence = json.loads(current_evidence)
                    except:
                        current_evidence = {}

                new_quotes = new_action.evidence.transcript_quotes or []
                existing_quotes = current_evidence.get('transcript_quotes', [])
                merged_quotes = list(set(existing_quotes + new_quotes))[:10]  # Keep max 10

                # Note: We'd need to add an update_evidence method to ActionDB
                # For now, just link the calls

            # Upgrade priority if new action is higher
            if self._priority_value(new_action.priority) > self._priority_value(existing.get('priority')):
                ActionDB.update_action(action_id, priority=new_action.priority.value)

            logger.info(f"Merged action into existing action {action_id}")
            return action_id
        else:
            return self._create_action(new_action)

    def _create_action(self, action: ActionCreate) -> int:
        """Create new action from ActionCreate schema"""
        result = ActionDB.create_action(
            action_type=action.action_type.value,
            title=action.title,
            description=action.description,
            priority=action.priority.value,
            due_at=action.due_at,
            owner_id=action.owner_id,
            confidence=action.confidence,
            evidence=action.evidence.dict() if action.evidence else None,
            customer_phone=action.customer_phone,
            customer_name=action.customer_name,
            call_sids=action.call_sids
        )
        logger.info(f"Created new action {result['id']}")
        return result['id']

    def _priority_value(self, priority) -> int:
        """Convert priority to numeric value for comparison"""
        if isinstance(priority, ActionPriority):
            priority = priority.value
        mapping = {'LOW': 1, 'MEDIUM': 2, 'HIGH': 3}
        return mapping.get(priority, 2)


# ============================================================================
# ACTION SERVICE
# ============================================================================

class ActionService:
    """Main service for action CRUD operations"""

    def __init__(self):
        self.extractor = ActionExtractor()
        self.merger = ActionMerger()

    def process_call(self, call_sid: str) -> List[int]:
        """
        Process a call to extract and create actions

        Args:
            call_sid: The call to process

        Returns:
            List of action IDs created/merged
        """
        # Get call data
        call = CallDB.get_call(call_sid)
        if not call:
            logger.warning(f"Call not found: {call_sid}")
            return []

        # Get transcript
        messages = CallDB.get_messages(call_sid)
        transcript = [
            {"speaker": m['speaker'], "text": m['message_text']}
            for m in messages
        ]

        if not transcript:
            logger.info(f"No transcript for call: {call_sid}")
            return []

        # Extract actions
        metadata = {
            "customer_phone": call.get('customer_phone'),
            "customer_name": call.get('customer_name'),
            "outcome": call.get('outcome'),
            "interested": call.get('interested'),
            "sentiment": call.get('sentiment'),
            "sentiment_score": call.get('sentiment_score'),
            "metadata": call.get('metadata'),
            "call_sid": call_sid
        }

        actions = self.extractor.extract_from_call(call_sid, transcript, metadata)

        # Merge or create actions
        action_ids = []
        for action in actions:
            action_id = self.merger.find_and_merge(action)
            action_ids.append(action_id)

        logger.info(f"Processed call {call_sid}: {len(action_ids)} actions")
        return action_ids

    def list_actions(self, params: ActionListParams) -> ActionListResponse:
        """List actions with filters"""
        result = ActionDB.list_actions(
            date=params.date,
            start_date=params.start_date,
            end_date=params.end_date,
            status=params.status.value if params.status else None,
            owner_id=params.owner_id,
            action_type=params.action_type.value if params.action_type else None,
            priority=params.priority.value if params.priority else None,
            customer_phone=params.customer_phone,
            limit=params.limit,
            offset=params.offset,
            sort_by=params.sort_by,
            sort_order=params.sort_order
        )

        # Convert to response objects with UI-friendly format
        items = []
        for item in result['items']:
            # Extract evidence_quotes from nested evidence structure
            evidence = item.get('evidence')
            evidence_quotes = []
            if evidence:
                if isinstance(evidence, str):
                    try:
                        evidence = json.loads(evidence)
                    except:
                        evidence = {}
                if isinstance(evidence, dict):
                    evidence_quotes = evidence.get('transcript_quotes', [])

            items.append(ActionResponse(
                id=item['id'],
                type=ActionType(item['action_type']),
                title=item['title'],
                description=item.get('description'),
                priority=ActionPriority(item['priority']),
                status=ActionStatus(item['status']),
                due_at=item.get('due_at'),
                owner_id=item.get('owner_id'),
                confidence=item.get('confidence', 1.0),
                evidence_quotes=evidence_quotes,
                notes=item.get('notes'),
                customer_phone=item.get('customer_phone'),
                customer_name=item.get('customer_name'),
                call_sids=item.get('call_sids', []),
                call_count=item.get('call_count', 0) or 0,
                created_at=item['created_at'],
                updated_at=item.get('updated_at')
            ))

        return ActionListResponse(
            items=items,
            total=result['total'],
            limit=result['limit'],
            offset=result['offset'],
            has_more=result['has_more']
        )

    def get_action(self, action_id: int) -> Optional[ActionResponse]:
        """Get action by ID"""
        item = ActionDB.get_action(action_id)
        if not item:
            return None

        # Extract evidence_quotes from nested evidence structure
        evidence = item.get('evidence')
        evidence_quotes = []
        if evidence:
            if isinstance(evidence, str):
                try:
                    evidence = json.loads(evidence)
                except:
                    evidence = {}
            if isinstance(evidence, dict):
                evidence_quotes = evidence.get('transcript_quotes', [])

        return ActionResponse(
            id=item['id'],
            type=ActionType(item['action_type']),
            title=item['title'],
            description=item.get('description'),
            priority=ActionPriority(item['priority']),
            status=ActionStatus(item['status']),
            due_at=item.get('due_at'),
            owner_id=item.get('owner_id'),
            confidence=item.get('confidence', 1.0),
            evidence_quotes=evidence_quotes,
            notes=item.get('notes'),
            customer_phone=item.get('customer_phone'),
            customer_name=item.get('customer_name'),
            call_sids=item.get('call_sids', []),
            call_count=len(item.get('call_sids', [])),
            created_at=item['created_at'],
            updated_at=item.get('updated_at')
        )

    def update_action(self, action_id: int, update: ActionUpdate) -> Optional[ActionResponse]:
        """Update action"""
        update_data = update.dict(exclude_unset=True)

        # Convert enums to values
        if 'status' in update_data and update_data['status']:
            update_data['status'] = update_data['status'].value
        if 'priority' in update_data and update_data['priority']:
            update_data['priority'] = update_data['priority'].value

        ActionDB.update_action(action_id, **update_data)
        return self.get_action(action_id)

    def get_calls_for_action(self, action_id: int) -> List[Dict]:
        """Get calls linked to an action"""
        return ActionDB.get_calls_for_action(action_id)

    def get_stats(self, date: str = None) -> Dict:
        """Get action statistics"""
        return ActionDB.get_action_stats(date)


# ============================================================================
# EXECUTION SERVICE
# ============================================================================

class ExecutionService:
    """Handles action execution via pluggable providers"""

    def __init__(
        self,
        email_provider: EmailProvider = None,
        document_provider: DocumentProvider = None,
        call_scheduler: CallSchedulerProvider = None,
        task_provider: TaskProvider = None,
        escalation_provider: EscalationProvider = None
    ):
        # Use mock providers if none specified
        self.email_provider = email_provider or MockEmailProvider()
        self.document_provider = document_provider or MockDocumentProvider()
        self.call_scheduler = call_scheduler or MockCallSchedulerProvider()
        self.task_provider = task_provider or MockTaskProvider()
        self.escalation_provider = escalation_provider or MockEscalationProvider()

    async def execute(
        self,
        action_id: int,
        request: ExecuteActionRequest
    ) -> ExecuteActionResponse:
        """
        Execute an action

        Args:
            action_id: The action to execute
            request: Execution request with idempotency key and payload

        Returns:
            ExecuteActionResponse with execution result
        """
        # Get action
        action = ActionDB.get_action(action_id)
        if not action:
            raise ValueError(f"Action not found: {action_id}")

        # Create execution record (handles idempotency)
        execution = ActionDB.create_execution(
            action_id=action_id,
            idempotency_key=request.idempotency_key,
            executor_id=request.executor_id,
            payload=request.payload
        )

        # If duplicate, return existing execution
        if execution.get('is_duplicate'):
            return ExecuteActionResponse(
                execution=ExecutionResult(
                    execution_id=execution['id'],
                    action_id=action_id,
                    status=ExecutionStatus(execution['status']),
                    result=execution.get('result'),
                    error=execution.get('error'),
                    is_duplicate=True,
                    executed_at=execution['executed_at'],
                    completed_at=execution.get('completed_at')
                ),
                action_status=ActionStatus(action['status']),
                message="Duplicate request - returning existing execution"
            )

        execution_id = execution['id']

        # Update action status to IN_PROGRESS
        ActionDB.update_action(action_id, status='IN_PROGRESS')

        # Execute based on action type
        try:
            result = await self._execute_action(
                action_type=action['action_type'],
                payload=request.payload
            )

            # Update execution as success
            ActionDB.update_execution(execution_id, status='SUCCESS', result=result)

            # Update action as done
            ActionDB.update_action(action_id, status='DONE')

            updated_execution = ActionDB.get_execution(execution_id)

            return ExecuteActionResponse(
                execution=ExecutionResult(
                    execution_id=execution_id,
                    action_id=action_id,
                    status=ExecutionStatus.SUCCESS,
                    result=result,
                    is_duplicate=False,
                    executed_at=updated_execution['executed_at'],
                    completed_at=updated_execution.get('completed_at')
                ),
                action_status=ActionStatus.DONE,
                message="Action executed successfully"
            )

        except Exception as e:
            error_msg = str(e)
            logger.error(f"Execution failed for action {action_id}: {error_msg}")

            # Update execution as failed
            ActionDB.update_execution(execution_id, status='FAILED', error=error_msg)

            # Keep action as IN_PROGRESS (can retry)

            updated_execution = ActionDB.get_execution(execution_id)

            return ExecuteActionResponse(
                execution=ExecutionResult(
                    execution_id=execution_id,
                    action_id=action_id,
                    status=ExecutionStatus.FAILED,
                    error=error_msg,
                    is_duplicate=False,
                    executed_at=updated_execution['executed_at'],
                    completed_at=updated_execution.get('completed_at')
                ),
                action_status=ActionStatus.IN_PROGRESS,
                message=f"Execution failed: {error_msg}"
            )

    async def _execute_action(
        self,
        action_type: str,
        payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Execute action based on type"""

        if action_type == ActionType.SEND_EMAIL.value:
            validated = EmailPayload(**payload)
            return await self.email_provider.send(
                to=validated.to,
                subject=validated.subject,
                body=validated.body,
                attachments=validated.attachments,
                cc=validated.cc,
                bcc=validated.bcc
            )

        elif action_type == ActionType.SEND_DOCUMENT.value:
            validated = DocumentPayload(**payload)
            return await self.document_provider.share(
                doc_id=validated.doc_id,
                channel=validated.channel,
                recipient=validated.recipient,
                message=validated.message
            )

        elif action_type == ActionType.FOLLOWUP_CALL.value:
            validated = FollowupCallPayload(**payload)
            return await self.call_scheduler.schedule_followup(
                phone_number=validated.phone_number,
                scheduled_time=validated.scheduled_time,
                script_id=validated.script_id,
                notes=validated.notes
            )

        elif action_type == ActionType.ESCALATE.value:
            validated = EscalatePayload(**payload)
            return await self.escalation_provider.escalate(
                team_id=validated.team_id,
                urgency=validated.urgency,
                message=validated.message,
                context=validated.context
            )

        elif action_type == ActionType.CREATE_TASK.value:
            validated = TaskPayload(**payload)
            return await self.task_provider.create_task(
                title=validated.title,
                description=validated.description,
                assignee_id=validated.assignee_id,
                due_date=validated.due_date,
                project_id=validated.project_id
            )

        else:
            # OTHER type - just log
            logger.info(f"Executing OTHER action with payload: {payload}")
            return {"success": True, "message": "Action marked as executed", "payload": payload}


# ============================================================================
# SINGLETON INSTANCES
# ============================================================================

# Create singleton service instances
_action_service: ActionService = None
_execution_service: ExecutionService = None


def get_action_service() -> ActionService:
    """Get or create ActionService singleton"""
    global _action_service
    if _action_service is None:
        _action_service = ActionService()
    return _action_service


def get_execution_service() -> ExecutionService:
    """Get or create ExecutionService singleton"""
    global _execution_service
    if _execution_service is None:
        _execution_service = ExecutionService()
    return _execution_service
