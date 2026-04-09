# services/leads/connectors/base.py
"""
Base Connector Interface

Defines the abstract interface for all CRM connectors.
"""

from abc import ABC, abstractmethod
from typing import Optional, List, Dict, Any, Generator
from dataclasses import dataclass
import logging

from ..models import ConnectorAuthType, LeadSource

logger = logging.getLogger(__name__)


@dataclass
class LeadUpsertDTO:
    """Normalized lead data for upsert operations"""
    full_name: Optional[str] = None
    phone: str = ""
    email: Optional[str] = None
    company: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    source: str = "import_crm"
    campaign: Optional[str] = None
    tags: Optional[List[str]] = None
    notes: Optional[str] = None
    use_case: Optional[str] = None
    external_id: Optional[str] = None
    external_source: Optional[str] = None
    raw_data: Optional[Dict[str, Any]] = None


class BaseConnector(ABC):
    """
    Abstract base class for CRM connectors.

    All connectors must implement:
    - connector_name: Unique identifier
    - display_name: Human-readable name
    - auth_type: Type of authentication required
    - required_fields: List of required config fields
    - connect(): Validate and store config
    - fetch_leads(): Fetch leads from CRM
    - map_fields(): Map external data to LeadUpsertDTO
    - health_check(): Check connector health
    """

    connector_name: str = ""
    display_name: str = ""
    auth_type: ConnectorAuthType = ConnectorAuthType.API_KEY
    required_fields: List[str] = []

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self._is_connected = False

    @abstractmethod
    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and connect with provided config.

        Args:
            config: Configuration dict (API keys, OAuth tokens, etc.)

        Returns:
            Validated config (may be modified/enriched)

        Raises:
            ValueError: If config is invalid
            ConnectionError: If connection fails
        """
        pass

    @abstractmethod
    def disconnect(self) -> bool:
        """
        Disconnect and clear credentials.

        Returns:
            True if disconnected successfully
        """
        pass

    @abstractmethod
    def fetch_leads(
        self,
        params: Optional[Dict[str, Any]] = None
    ) -> Generator[LeadUpsertDTO, None, None]:
        """
        Fetch leads from the CRM.

        Args:
            params: Optional filter parameters (date range, status, etc.)

        Yields:
            LeadUpsertDTO objects one at a time (streaming)
        """
        pass

    @abstractmethod
    def map_fields(self, external_data: Dict[str, Any]) -> LeadUpsertDTO:
        """
        Map external CRM data to normalized LeadUpsertDTO.

        Args:
            external_data: Raw data from CRM

        Returns:
            Normalized LeadUpsertDTO
        """
        pass

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """
        Check connector health and connectivity.

        Returns:
            Dict with 'healthy' (bool) and 'message' (str)
        """
        pass

    def get_info(self) -> Dict[str, Any]:
        """Get connector info"""
        return {
            "name": self.connector_name,
            "display_name": self.display_name,
            "auth_type": self.auth_type.value,
            "required_fields": self.required_fields,
            "is_connected": self._is_connected
        }


class ConnectorRegistry:
    """Registry for available connectors"""

    _connectors: Dict[str, type] = {}

    @classmethod
    def register(cls, connector_class: type) -> None:
        """Register a connector class"""
        if hasattr(connector_class, 'connector_name'):
            name = connector_class.connector_name
            cls._connectors[name] = connector_class
            logger.info(f"Registered connector: {name}")

    @classmethod
    def get(cls, name: str) -> Optional[type]:
        """Get connector class by name"""
        return cls._connectors.get(name)

    @classmethod
    def get_instance(cls, name: str, config: Optional[Dict[str, Any]] = None) -> Optional[BaseConnector]:
        """Get connector instance by name"""
        connector_class = cls.get(name)
        if connector_class:
            return connector_class(config)
        return None

    @classmethod
    def list_all(cls) -> List[Dict[str, Any]]:
        """List all registered connectors"""
        return [
            connector_class().get_info()
            for connector_class in cls._connectors.values()
        ]

    @classmethod
    def get_names(cls) -> List[str]:
        """Get all connector names"""
        return list(cls._connectors.keys())
