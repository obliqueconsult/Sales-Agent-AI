# services/leads/connectors/__init__.py
"""
Lead Connectors Package

Provides pluggable CRM connectors for importing leads.
"""

from .base import BaseConnector, ConnectorRegistry
from .hubspot import HubSpotConnector
from .zoho import ZohoConnector
from .salesforce import SalesforceConnector
from .custom import CustomWebhookConnector

# Register all connectors
ConnectorRegistry.register(HubSpotConnector)
ConnectorRegistry.register(ZohoConnector)
ConnectorRegistry.register(SalesforceConnector)
ConnectorRegistry.register(CustomWebhookConnector)

__all__ = [
    'BaseConnector',
    'ConnectorRegistry',
    'HubSpotConnector',
    'ZohoConnector',
    'SalesforceConnector',
    'CustomWebhookConnector',
]
