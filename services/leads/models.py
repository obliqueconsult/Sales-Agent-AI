# services/leads/models.py
"""
Lead Management Module - Pydantic Models, DTOs, and Enums

Defines all data structures for the Leads module including:
- Enums for status, source, timeline, etc.
- Request/Response DTOs
- Validation schemas
"""

from enum import Enum
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, validator, EmailStr
import re


# ============================================================================
# ENUMS
# ============================================================================

class LeadStatus(str, Enum):
    """Lead lifecycle status"""
    NEW = "new"
    CONTACTED = "contacted"
    IN_PROGRESS = "in_progress"
    QUALIFIED = "qualified"
    SCHEDULED = "scheduled"
    CONVERTED = "converted"
    DEAD = "dead"
    DNC = "dnc"  # Do Not Contact


class LeadSource(str, Enum):
    """Lead acquisition source"""
    WEBSITE_FORM = "website_form"
    WHATSAPP = "whatsapp"
    CALL = "call"
    COLD_CALL = "cold_call"
    REFERRAL = "referral"
    PARTNER = "partner"
    AD = "ad"
    EVENT = "event"
    SOCIAL_MEDIA = "social_media"
    IMPORT_CRM = "import_crm"
    CSV = "csv"
    MANUAL = "manual"
    API = "api"


class LeadTimeline(str, Enum):
    """Expected purchase timeline"""
    THIS_WEEK = "this_week"
    THIS_MONTH = "this_month"
    LATER = "later"
    UNKNOWN = "unknown"


class DecisionMaker(str, Enum):
    """Is the lead a decision maker"""
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class ImportStrategy(str, Enum):
    """Strategy for handling duplicate leads during import"""
    SKIP = "skip"        # Do not import duplicates
    UPDATE = "update"    # Update existing lead fields if incoming is non-empty
    MERGE = "merge"      # Merge tags and notes; preserve existing owner/status


class ImportJobStatus(str, Enum):
    """Import job status"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class LeadActivityType(str, Enum):
    """Types of lead activities for audit log"""
    CREATED = "created"
    IMPORTED = "imported"
    STATUS_CHANGED = "status_changed"
    OWNER_CHANGED = "owner_changed"
    NOTE_ADDED = "note_added"
    FOLLOWUP_SET = "followup_set"
    MERGED = "merged"
    DNC_SET = "dnc_set"
    UPDATED = "updated"
    CONTACTED = "contacted"
    SCORE_CHANGED = "score_changed"


class ConnectorAuthType(str, Enum):
    """Connector authentication types"""
    API_KEY = "api_key"
    OAUTH = "oauth"
    CUSTOM = "custom"


# ============================================================================
# PHONE NORMALIZATION
# ============================================================================

def normalize_phone(phone: str, default_country: str = "US") -> str:
    """
    Normalize phone number to E.164 format or strict format.
    Removes spaces, dashes, parentheses.
    """
    if not phone:
        return ""

    # Remove all non-digit characters except leading +
    cleaned = re.sub(r'[^\d+]', '', phone)

    # If starts with +, keep as-is (already E.164)
    if cleaned.startswith('+'):
        return cleaned

    # Remove leading zeros
    cleaned = cleaned.lstrip('0')

    # Add country code if missing (default US +1)
    if len(cleaned) == 10 and default_country == "US":
        return f"+1{cleaned}"
    elif len(cleaned) == 10 and default_country == "SA":
        return f"+966{cleaned}"
    elif len(cleaned) > 10:
        return f"+{cleaned}"

    return cleaned


def normalize_email(email: str) -> str:
    """Normalize email to lowercase, stripped"""
    if not email:
        return ""
    return email.lower().strip()


# ============================================================================
# REQUEST DTOs
# ============================================================================

class LeadCreate(BaseModel):
    """Schema for creating a lead"""
    full_name: Optional[str] = Field(None, max_length=200)
    phone: str = Field(..., min_length=5, max_length=20)
    whatsapp_enabled: bool = False
    email: Optional[str] = Field(None, max_length=255)
    company: Optional[str] = Field(None, max_length=200)
    city: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    source: LeadSource = LeadSource.MANUAL
    campaign: Optional[str] = Field(None, max_length=100)
    tags: Optional[List[str]] = Field(default_factory=list)
    notes: Optional[str] = None
    use_case: Optional[str] = Field(None, max_length=500)
    timeline: LeadTimeline = LeadTimeline.UNKNOWN
    budget_range: Optional[str] = Field(None, max_length=100)
    decision_maker: DecisionMaker = DecisionMaker.UNKNOWN
    score: Optional[int] = Field(None, ge=0, le=10)
    owner_id: Optional[int] = None

    @validator('phone')
    def validate_phone(cls, v):
        cleaned = re.sub(r'[^\d+]', '', v)
        if len(cleaned) < 5:
            raise ValueError('Phone number too short')
        return v

    @validator('email')
    def validate_email(cls, v):
        if v and '@' not in v:
            raise ValueError('Invalid email format')
        return v

    @validator('tags', pre=True)
    def parse_tags(cls, v):
        if isinstance(v, str):
            return [t.strip() for t in v.split(',') if t.strip()]
        return v or []


class LeadUpdate(BaseModel):
    """Schema for updating a lead"""
    full_name: Optional[str] = Field(None, max_length=200)
    phone: Optional[str] = Field(None, min_length=5, max_length=20)
    whatsapp_enabled: Optional[bool] = None
    email: Optional[str] = Field(None, max_length=255)
    company: Optional[str] = Field(None, max_length=200)
    city: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    campaign: Optional[str] = Field(None, max_length=100)
    tags: Optional[List[str]] = None
    notes: Optional[str] = None
    use_case: Optional[str] = Field(None, max_length=500)
    timeline: Optional[LeadTimeline] = None
    budget_range: Optional[str] = Field(None, max_length=100)
    decision_maker: Optional[DecisionMaker] = None
    score: Optional[int] = Field(None, ge=0, le=10)


class LeadStatusUpdate(BaseModel):
    """Schema for updating lead status"""
    status: LeadStatus
    stage_reason: Optional[str] = Field(None, max_length=500)


class LeadAssign(BaseModel):
    """Schema for assigning lead owner"""
    owner_id: int


class LeadFollowup(BaseModel):
    """Schema for setting followup"""
    next_followup_at: str  # ISO datetime


class LeadNote(BaseModel):
    """Schema for adding a note"""
    note: str = Field(..., min_length=1, max_length=5000)


class LeadMerge(BaseModel):
    """Schema for merging leads"""
    target_lead_id: str
    strategy: ImportStrategy = ImportStrategy.MERGE


class LeadListParams(BaseModel):
    """Query parameters for listing leads"""
    q: Optional[str] = None  # Search query
    status: Optional[LeadStatus] = None
    source: Optional[LeadSource] = None
    owner_id: Optional[int] = None
    tags: Optional[List[str]] = None
    created_from: Optional[str] = None  # ISO date
    created_to: Optional[str] = None
    last_contacted_from: Optional[str] = None
    last_contacted_to: Optional[str] = None
    score_min: Optional[int] = Field(None, ge=0, le=10)
    score_max: Optional[int] = Field(None, ge=0, le=10)
    sort_by: str = "created_at"
    sort_order: str = "desc"
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0)


# ============================================================================
# RESPONSE DTOs
# ============================================================================

class LeadResponse(BaseModel):
    """Full lead response"""
    id: str
    full_name: Optional[str] = None
    phone: str
    phone_normalized: str
    whatsapp_enabled: bool = False
    email: Optional[str] = None
    company: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    source: LeadSource
    campaign: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    notes: Optional[str] = None
    status: LeadStatus
    stage_reason: Optional[str] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None  # Joined from users
    last_contacted_at: Optional[str] = None
    next_followup_at: Optional[str] = None
    use_case: Optional[str] = None
    timeline: LeadTimeline = LeadTimeline.UNKNOWN
    budget_range: Optional[str] = None
    decision_maker: DecisionMaker = DecisionMaker.UNKNOWN
    score: Optional[int] = None
    created_at: str
    updated_at: str
    created_by: Optional[int] = None
    activity_count: int = 0

    class Config:
        from_attributes = True


class LeadListResponse(BaseModel):
    """Paginated lead list response"""
    items: List[LeadResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class LeadActivityResponse(BaseModel):
    """Lead activity response"""
    id: int
    lead_id: str
    activity_type: LeadActivityType
    payload: Optional[Dict[str, Any]] = None
    created_at: str
    created_by: Optional[int] = None
    created_by_name: Optional[str] = None


# ============================================================================
# IMPORT DTOs
# ============================================================================

class CSVColumnMapping(BaseModel):
    """Mapping of CSV columns to lead fields"""
    full_name: Optional[str] = None
    phone: str  # Required
    email: Optional[str] = None
    company: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    source: Optional[str] = None
    campaign: Optional[str] = None
    tags: Optional[str] = None
    notes: Optional[str] = None
    use_case: Optional[str] = None


class CSVImportRequest(BaseModel):
    """CSV import request"""
    mapping: CSVColumnMapping
    strategy: ImportStrategy = ImportStrategy.SKIP
    default_source: LeadSource = LeadSource.CSV
    default_country: str = "US"
    skip_header: bool = True


class ImportJobResponse(BaseModel):
    """Import job response"""
    id: str
    source_type: str
    connector_name: Optional[str] = None
    file_name: Optional[str] = None
    strategy: ImportStrategy
    status: ImportJobStatus
    total_rows: int = 0
    imported: int = 0
    updated: int = 0
    skipped_duplicates: int = 0
    failed: int = 0
    error_message: Optional[str] = None
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    created_by: Optional[int] = None


class ImportErrorResponse(BaseModel):
    """Import error row response"""
    id: int
    job_id: str
    row_number: Optional[int] = None
    raw_data: Optional[Dict[str, Any]] = None
    error_message: str
    created_at: str


# ============================================================================
# CONNECTOR DTOs
# ============================================================================

class ConnectorInfo(BaseModel):
    """Connector information"""
    name: str
    display_name: str
    auth_type: ConnectorAuthType
    is_connected: bool = False
    last_sync_at: Optional[str] = None
    required_fields: List[str] = Field(default_factory=list)


class ConnectorConnectRequest(BaseModel):
    """Request to connect a connector"""
    config: Dict[str, Any]


class ConnectorImportRequest(BaseModel):
    """Request to import from connector"""
    params: Optional[Dict[str, Any]] = Field(default_factory=dict)
    strategy: ImportStrategy = ImportStrategy.SKIP


# ============================================================================
# REPORT DTOs
# ============================================================================

class LeadSummaryReport(BaseModel):
    """Lead summary report"""
    total_leads: int = 0
    by_status: Dict[str, int] = Field(default_factory=dict)
    by_source: Dict[str, int] = Field(default_factory=dict)
    by_owner: List[Dict[str, Any]] = Field(default_factory=list)
    unassigned: int = 0
    dnc_count: int = 0
    avg_score: Optional[float] = None


class LeadTrendData(BaseModel):
    """Single trend data point"""
    date: str
    new: int = 0
    qualified: int = 0
    converted: int = 0
    dead: int = 0


class LeadTrendReport(BaseModel):
    """Lead trends report"""
    period: str  # "daily" or "weekly"
    data: List[LeadTrendData]
