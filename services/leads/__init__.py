# services/leads/__init__.py
"""
Leads Management Module

A pluggable module for managing leads, including:
- Lead CRUD operations
- CSV import
- CRM connector imports (HubSpot, Zoho, Salesforce, Custom)
- Deduplication with configurable strategies
- Activity tracking and audit log
- Reports and analytics

Enable/disable via LEADS_ENABLED environment variable.
"""

import os

# Feature flag
LEADS_ENABLED = os.environ.get("LEADS_ENABLED", "true").lower() == "true"

# Export main components
from .models import (
    # Enums
    LeadStatus,
    LeadSource,
    LeadTimeline,
    DecisionMaker,
    ImportStrategy,
    ImportJobStatus,
    LeadActivityType,
    ConnectorAuthType,

    # Request DTOs
    LeadCreate,
    LeadUpdate,
    LeadStatusUpdate,
    LeadAssign,
    LeadFollowup,
    LeadNote,
    LeadMerge,
    LeadListParams,
    CSVColumnMapping,
    CSVImportRequest,
    ConnectorConnectRequest,
    ConnectorImportRequest,

    # Response DTOs
    LeadResponse,
    LeadListResponse,
    LeadActivityResponse,
    ImportJobResponse,
    ImportErrorResponse,
    ConnectorInfo,
    LeadSummaryReport,
    LeadTrendReport,

    # Utilities
    normalize_phone,
    normalize_email,
)

from .service import LeadService, get_lead_service
from .import_service import ImportService, get_import_service
from .repository import LeadDB

__all__ = [
    # Feature flag
    'LEADS_ENABLED',

    # Enums
    'LeadStatus',
    'LeadSource',
    'LeadTimeline',
    'DecisionMaker',
    'ImportStrategy',
    'ImportJobStatus',
    'LeadActivityType',
    'ConnectorAuthType',

    # Request DTOs
    'LeadCreate',
    'LeadUpdate',
    'LeadStatusUpdate',
    'LeadAssign',
    'LeadFollowup',
    'LeadNote',
    'LeadMerge',
    'LeadListParams',
    'CSVColumnMapping',
    'CSVImportRequest',
    'ConnectorConnectRequest',
    'ConnectorImportRequest',

    # Response DTOs
    'LeadResponse',
    'LeadListResponse',
    'LeadActivityResponse',
    'ImportJobResponse',
    'ImportErrorResponse',
    'ConnectorInfo',
    'LeadSummaryReport',
    'LeadTrendReport',

    # Services
    'LeadService',
    'ImportService',
    'get_lead_service',
    'get_import_service',

    # Repository
    'LeadDB',

    # Utilities
    'normalize_phone',
    'normalize_email',
]
