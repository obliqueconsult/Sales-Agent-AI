# services/leads/engine/__init__.py
"""
Leads Engine Module

Orchestrates lead maturation with:
- Playbooks for automated sequences
- Routing & SLA management
- Assets/Templates storage
- Handoff to sales inbox
- Policy enforcement (DNC, quiet hours, attempt limits)
"""

from .models import (
    # Enums
    ActionType,
    Channel,
    MaturityStage,
    ConsentStatus,
    HandoffStatus,
    PlaybookTrigger,
    AssetType,
    RoutingActionType,

    # DTOs
    PlaybookCreate,
    PlaybookUpdate,
    PlaybookStepCreate,
    RoutingRuleCreate,
    RoutingRuleUpdate,
    SLAConfigCreate,
    SLAConfigUpdate,
    AssetCreate,
    AssetUpdate,
    HandoffCreate,
    HandoffUpdate,
    EngineDecision,
    PolicyCheckResult,
    QuietHoursConfig,
    AttemptLimitsConfig,
)

from .playbooks import PlaybookService, get_playbook_service
from .routing import RoutingService, get_routing_service
from .assets import AssetService, get_asset_service
from .handoffs import HandoffService, get_handoff_service
from .policies import PolicyService, get_policy_service
from .orchestrator import LeadsEngine, get_leads_engine

__all__ = [
    # Enums
    'ActionType',
    'Channel',
    'MaturityStage',
    'ConsentStatus',
    'HandoffStatus',
    'PlaybookTrigger',
    'AssetType',
    'RoutingActionType',

    # DTOs
    'PlaybookCreate',
    'PlaybookUpdate',
    'PlaybookStepCreate',
    'RoutingRuleCreate',
    'RoutingRuleUpdate',
    'SLAConfigCreate',
    'SLAConfigUpdate',
    'AssetCreate',
    'AssetUpdate',
    'HandoffCreate',
    'HandoffUpdate',
    'EngineDecision',
    'PolicyCheckResult',
    'QuietHoursConfig',
    'AttemptLimitsConfig',

    # Services
    'PlaybookService',
    'get_playbook_service',
    'RoutingService',
    'get_routing_service',
    'AssetService',
    'get_asset_service',
    'HandoffService',
    'get_handoff_service',
    'PolicyService',
    'get_policy_service',
    'LeadsEngine',
    'get_leads_engine',
]
