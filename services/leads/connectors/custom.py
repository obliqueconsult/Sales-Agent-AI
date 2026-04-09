# services/leads/connectors/custom.py
"""
Custom Webhook Connector

Generic connector for custom CRM integrations via webhooks or REST APIs.
Allows users to configure any external system with custom field mappings.
"""

import logging
import json
from typing import Optional, Dict, Any, Generator, List

from .base import BaseConnector, LeadUpsertDTO
from ..models import ConnectorAuthType

logger = logging.getLogger(__name__)


class CustomWebhookConnector(BaseConnector):
    """
    Custom webhook/API connector.

    Supports:
    - Custom API endpoints
    - Custom field mappings
    - Basic auth, API key, or Bearer token
    - JSON response parsing with JSONPath
    """

    connector_name = "custom"
    display_name = "Custom API/Webhook"
    auth_type = ConnectorAuthType.CUSTOM
    required_fields = ["endpoint_url", "field_mapping"]

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.endpoint_url = config.get("endpoint_url") if config else None
        self.auth_header = config.get("auth_header") if config else None
        self.field_mapping = config.get("field_mapping", {}) if config else {}
        self.response_path = config.get("response_path", "data") if config else "data"

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Configure custom connector.

        Config schema:
        {
            "endpoint_url": "https://api.example.com/leads",
            "auth_type": "bearer" | "api_key" | "basic",
            "auth_header": "Bearer xxx" | "X-API-Key: xxx" | "Basic xxx",
            "field_mapping": {
                "full_name": "contact_name",
                "phone": "phone_number",
                "email": "email_address",
                "company": "organization",
                ...
            },
            "response_path": "data.leads"  // JSONPath to leads array
        }
        """
        endpoint_url = config.get("endpoint_url")
        field_mapping = config.get("field_mapping", {})

        if not endpoint_url:
            raise ValueError("endpoint_url is required")

        if not endpoint_url.startswith(("http://", "https://")):
            raise ValueError("endpoint_url must be a valid HTTP/HTTPS URL")

        if not field_mapping.get("phone"):
            raise ValueError("field_mapping must include 'phone' field")

        logger.info(f"Custom Connector: Configuring endpoint {endpoint_url}")

        self.endpoint_url = endpoint_url
        self.auth_header = config.get("auth_header")
        self.field_mapping = field_mapping
        self.response_path = config.get("response_path", "data")
        self._is_connected = True

        return {
            "endpoint_url": endpoint_url,
            "field_mapping": field_mapping,
            "configured": True
        }

    def disconnect(self) -> bool:
        """Clear custom connector configuration"""
        self.endpoint_url = None
        self.auth_header = None
        self.field_mapping = {}
        self._is_connected = False
        logger.info("Custom Connector: Disconnected")
        return True

    def fetch_leads(
        self,
        params: Optional[Dict[str, Any]] = None
    ) -> Generator[LeadUpsertDTO, None, None]:
        """
        Fetch leads from custom endpoint.

        In real implementation:
        - Make HTTP request to endpoint_url
        - Parse JSON response using response_path
        - Handle pagination if needed
        """
        if not self._is_connected:
            raise ConnectionError("Custom connector not configured")

        params = params or {}
        limit = params.get("limit", 100)

        # Mock data - in real implementation, make HTTP request
        mock_response = {
            "data": [
                {
                    "contact_name": "Custom Lead 1",
                    "phone_number": "+1234567890",
                    "email_address": "lead1@custom.com",
                    "organization": "Custom Org 1",
                    "location_city": "London",
                    "location_country": "UK",
                    "record_id": "custom_001"
                },
                {
                    "contact_name": "Custom Lead 2",
                    "phone_number": "+9876543210",
                    "email_address": "lead2@custom.com",
                    "organization": "Custom Org 2",
                    "location_city": "Dubai",
                    "location_country": "UAE",
                    "record_id": "custom_002"
                }
            ]
        }

        logger.info(f"Custom Connector: Fetching from {self.endpoint_url} (limit={limit})")

        # Navigate to response_path
        data = mock_response
        for key in self.response_path.split("."):
            if key and isinstance(data, dict):
                data = data.get(key, [])

        if not isinstance(data, list):
            data = [data]

        for record in data[:limit]:
            yield self.map_fields(record)

    def map_fields(self, external_data: Dict[str, Any]) -> LeadUpsertDTO:
        """Map custom fields using configured field_mapping"""
        # Default mapping
        mapping = self.field_mapping or {}

        def get_field(field_name: str) -> Optional[str]:
            """Get field value using mapping or direct name"""
            mapped_key = mapping.get(field_name, field_name)
            # Support nested keys with dots
            if "." in mapped_key:
                value = external_data
                for key in mapped_key.split("."):
                    if isinstance(value, dict):
                        value = value.get(key)
                    else:
                        return None
                return value
            return external_data.get(mapped_key)

        # Get external_id from mapping or common fields
        external_id = (
            get_field("external_id") or
            external_data.get("id") or
            external_data.get("record_id") or
            external_data.get("_id")
        )

        return LeadUpsertDTO(
            full_name=get_field("full_name"),
            phone=get_field("phone") or "",
            email=get_field("email"),
            company=get_field("company"),
            city=get_field("city"),
            country=get_field("country"),
            source="import_crm",
            campaign=get_field("campaign"),
            tags=self._parse_tags(get_field("tags")),
            notes=get_field("notes"),
            external_id=str(external_id) if external_id else None,
            external_source="custom",
            raw_data=external_data
        )

    def _parse_tags(self, tags_value: Any) -> Optional[List[str]]:
        """Parse tags from various formats"""
        if not tags_value:
            return None
        if isinstance(tags_value, list):
            return tags_value
        if isinstance(tags_value, str):
            return [t.strip() for t in tags_value.split(",") if t.strip()]
        return None

    def health_check(self) -> Dict[str, Any]:
        """Check custom connector configuration"""
        if not self.endpoint_url:
            return {
                "healthy": False,
                "message": "Not configured - no endpoint URL"
            }

        # In real implementation, make test request
        return {
            "healthy": self._is_connected,
            "message": f"Configured for {self.endpoint_url}" if self._is_connected else "Not connected"
        }
