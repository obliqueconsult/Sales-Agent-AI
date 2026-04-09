# services/leads/engine/models.py
"""
Leads Engine Models

DTOs and Enums for the engine orchestration system.
"""

from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


# ============================================================================
# ENUMS
# ============================================================================

class ActionType(str, Enum):
    """Types of actions the engine can take"""
    CALL = "call"
    SMS = "sms"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    WAIT = "wait"
    HANDOFF = "handoff"
    ASSIGN = "assign"
    UPDATE_SCORE = "update_score"
    TAG = "tag"
    NOTIFY = "notify"


class Channel(str, Enum):
    """Communication channels"""
    CALL = "call"
    SMS = "sms"
    WHATSAPP = "whatsapp"
    EMAIL = "email"


class MaturityStage(str, Enum):
    """Lead maturity stages"""
    COLD = "cold"
    WARMING = "warming"
    WARM = "warm"
    HOT = "hot"
    CONVERTED = "converted"
    LOST = "lost"


class ConsentStatus(str, Enum):
    """Lead consent status"""
    PENDING = "pending"
    OPTED_IN = "opted_in"
    OPTED_OUT = "opted_out"


class HandoffStatus(str, Enum):
    """Handoff status"""
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EXPIRED = "expired"


class PlaybookTrigger(str, Enum):
    """Playbook trigger types"""
    ON_CREATE = "on_create"
    ON_STAGE_CHANGE = "on_stage_change"
    ON_SCORE_THRESHOLD = "on_score_threshold"
    ON_TAG = "on_tag"
    ON_SOURCE = "on_source"
    MANUAL = "manual"
    SCHEDULED = "scheduled"


class AssetType(str, Enum):
    """Asset types"""
    TEMPLATE = "template"
    OBJECTION = "objection"
    SCRIPT = "script"
    SNIPPET = "snippet"


class RoutingActionType(str, Enum):
    """Routing action types"""
    ASSIGN_USER = "assign_user"
    ASSIGN_POOL = "assign_pool"
    ROUND_ROBIN = "round_robin"
    LEAST_LOADED = "least_loaded"
    SKILL_BASED = "skill_based"


# ============================================================================
# PLAYBOOK DTOs
# ============================================================================

class PlaybookStepCreate(BaseModel):
    """Create a playbook step"""
    step_order: int = Field(..., ge=1, description="Step order in sequence")
    action_type: ActionType
    channel: Optional[Channel] = None
    template_id: Optional[str] = None
    delay_minutes: int = Field(0, ge=0, description="Delay before executing")
    delay_type: str = Field("fixed", description="fixed or business_hours")
    conditions: Optional[Dict[str, Any]] = None
    fallback_action: Optional[str] = None


class PlaybookCreate(BaseModel):
    """Create a playbook"""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    trigger_type: PlaybookTrigger = PlaybookTrigger.MANUAL
    trigger_conditions: Optional[Dict[str, Any]] = None
    priority: int = Field(0, ge=0, description="Higher priority = evaluated first")
    steps: List[PlaybookStepCreate] = Field(default_factory=list)


class PlaybookUpdate(BaseModel):
    """Update a playbook"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    trigger_type: Optional[PlaybookTrigger] = None
    trigger_conditions: Optional[Dict[str, Any]] = None
    priority: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None


class PlaybookResponse(BaseModel):
    """Playbook response"""
    id: str
    name: str
    description: Optional[str]
    trigger_conditions: Optional[Dict[str, Any]]
    is_active: bool
    priority: int
    steps: List[Dict[str, Any]]
    created_at: str
    updated_at: str


# ============================================================================
# ROUTING & SLA DTOs
# ============================================================================

class RoutingRuleCreate(BaseModel):
    """Create a routing rule"""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    priority: int = Field(0, ge=0)
    conditions: Dict[str, Any] = Field(..., description="Matching conditions")
    action_type: RoutingActionType
    action_params: Optional[Dict[str, Any]] = None


class RoutingRuleUpdate(BaseModel):
    """Update a routing rule"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    priority: Optional[int] = Field(None, ge=0)
    conditions: Optional[Dict[str, Any]] = None
    action_type: Optional[RoutingActionType] = None
    action_params: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class SLAConfigCreate(BaseModel):
    """Create an SLA configuration"""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    conditions: Optional[Dict[str, Any]] = None
    response_time_minutes: int = Field(..., ge=1)
    escalation_time_minutes: Optional[int] = Field(None, ge=1)
    escalation_to: Optional[str] = None
    auto_reassign: bool = False


class SLAConfigUpdate(BaseModel):
    """Update an SLA configuration"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    conditions: Optional[Dict[str, Any]] = None
    response_time_minutes: Optional[int] = Field(None, ge=1)
    escalation_time_minutes: Optional[int] = Field(None, ge=1)
    escalation_to: Optional[str] = None
    auto_reassign: Optional[bool] = None
    is_active: Optional[bool] = None


# ============================================================================
# ASSET DTOs
# ============================================================================

class AssetCreate(BaseModel):
    """Create an asset"""
    asset_type: AssetType
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    content: str = Field(..., min_length=1)
    language: str = Field("en", max_length=10)
    channel: Optional[Channel] = None
    tags: Optional[List[str]] = None
    variables: Optional[List[str]] = None


class AssetUpdate(BaseModel):
    """Update an asset"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    content: Optional[str] = None
    language: Optional[str] = Field(None, max_length=10)
    channel: Optional[Channel] = None
    tags: Optional[List[str]] = None
    variables: Optional[List[str]] = None
    is_active: Optional[bool] = None


class AssetResponse(BaseModel):
    """Asset response"""
    id: str
    asset_type: str
    name: str
    description: Optional[str]
    content: str
    language: str
    channel: Optional[str]
    tags: Optional[List[str]]
    variables: Optional[List[str]]
    is_active: bool
    usage_count: int
    created_at: str
    updated_at: str


# ============================================================================
# HANDOFF DTOs
# ============================================================================

class HandoffCreate(BaseModel):
    """Create a handoff"""
    lead_id: str
    to_user_id: Optional[int] = None
    priority: str = Field("medium", pattern="^(low|medium|high|urgent)$")
    reason: Optional[str] = None
    context: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None


class HandoffUpdate(BaseModel):
    """Update a handoff"""
    status: Optional[HandoffStatus] = None
    notes: Optional[str] = None
    rejection_reason: Optional[str] = None


class HandoffResponse(BaseModel):
    """Handoff response"""
    id: int
    lead_id: str
    from_user_id: Optional[int]
    to_user_id: Optional[int]
    status: str
    priority: str
    reason: Optional[str]
    context: Optional[Dict[str, Any]]
    notes: Optional[str]
    accepted_at: Optional[str]
    rejected_at: Optional[str]
    rejection_reason: Optional[str]
    sla_deadline_at: Optional[str]
    created_at: str
    updated_at: str
    lead: Optional[Dict[str, Any]] = None


# ============================================================================
# ENGINE DECISION DTOs
# ============================================================================

class PolicyCheckResult(BaseModel):
    """Result of a policy check"""
    policy_name: str
    passed: bool
    reason: Optional[str] = None
    blocked_until: Optional[str] = None


class EngineDecision(BaseModel):
    """Engine decision output"""
    lead_id: str
    decision_type: str
    action: Optional[ActionType] = None
    channel: Optional[Channel] = None
    template_id: Optional[str] = None
    scheduled_at: Optional[str] = None
    reason: str
    confidence: float = Field(1.0, ge=0.0, le=1.0)
    policy_checks: List[PolicyCheckResult] = Field(default_factory=list)
    blocked: bool = False
    blocked_reason: Optional[str] = None
    llm_reasoning: Optional[str] = None
    execution_ms: Optional[int] = None


class EngineRunLog(BaseModel):
    """Engine run audit log"""
    id: int
    lead_id: str
    run_type: str
    input_state: Optional[Dict[str, Any]]
    decision: Optional[str]
    output_action: Optional[str]
    policy_checks: Optional[List[Dict[str, Any]]]
    execution_ms: Optional[int]
    error: Optional[str]
    created_at: str


# ============================================================================
# POLICY CONFIG DTOs
# ============================================================================

class QuietHoursConfig(BaseModel):
    """Quiet hours configuration"""
    name: str
    country: Optional[str] = None
    timezone: str
    start_time: str = Field(..., pattern="^([01]?[0-9]|2[0-3]):[0-5][0-9]$")
    end_time: str = Field(..., pattern="^([01]?[0-9]|2[0-3]):[0-5][0-9]$")
    days_of_week: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])


class AttemptLimitsConfig(BaseModel):
    """Attempt limits configuration"""
    channel: Channel
    max_attempts_per_day: int = Field(3, ge=1)
    max_attempts_total: int = Field(10, ge=1)
    cooldown_minutes: int = Field(60, ge=0)


# ============================================================================
# LEAD STATE DTO
# ============================================================================

class LeadState(BaseModel):
    """Current state of a lead for engine processing"""
    id: str
    phone: str
    email: Optional[str]
    full_name: Optional[str]
    company: Optional[str]
    status: str
    consent_status: str
    maturity_stage: str
    maturity_score: float
    fit_score: float
    intent_score: float
    timing_score: float
    reachability_score: float
    authority_score: float
    msg_attempts: int
    call_attempts: int
    last_msg_at: Optional[str]
    last_call_at: Optional[str]
    last_contacted_at: Optional[str]
    next_action_type: Optional[str]
    next_action_at: Optional[str]
    assigned_playbook_id: Optional[str]
    playbook_step: int
    owner_id: Optional[int]
    tags: Optional[List[str]]
    source: Optional[str]
    timezone: str
    quiet_hours_start: Optional[str]
    quiet_hours_end: Optional[str]
    sla_deadline_at: Optional[str]
    sla_breached: bool
    handoff_status: Optional[str]
    created_at: str
    updated_at: str


# ============================================================================
# FUNNEL & REPORTING DTOs
# ============================================================================

class FunnelStage(BaseModel):
    """Funnel stage stats"""
    stage: str
    count: int
    percentage: float
    conversion_rate: Optional[float] = None


class FunnelReport(BaseModel):
    """Full funnel report"""
    period_start: str
    period_end: str
    total_leads: int
    stages: List[FunnelStage]
    conversions: int
    conversion_rate: float


class SLAReport(BaseModel):
    """SLA compliance report"""
    period_start: str
    period_end: str
    total_leads: int
    within_sla: int
    breached: int
    compliance_rate: float
    avg_response_time_minutes: float
    by_owner: Dict[str, Dict[str, Any]]
