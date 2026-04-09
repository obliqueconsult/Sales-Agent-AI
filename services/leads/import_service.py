# services/leads/import_service.py
"""
Lead Import Service

Handles CSV imports, CRM connector imports, and deduplication logic.
"""

import csv
import json
import logging
from datetime import datetime
from io import StringIO
from typing import Optional, List, Dict, Any, Tuple

from .models import (
    ImportStrategy, ImportJobStatus, LeadSource, LeadActivityType,
    CSVColumnMapping, CSVImportRequest,
    normalize_phone, normalize_email
)
from .repository import LeadDB
from .connectors.base import ConnectorRegistry, LeadUpsertDTO

logger = logging.getLogger(__name__)


class ImportService:
    """Service for importing leads from various sources"""

    def __init__(self):
        self.db = LeadDB

    # ========================================================================
    # CSV IMPORT
    # ========================================================================

    def import_csv(
        self,
        csv_content: str,
        mapping: CSVColumnMapping,
        strategy: ImportStrategy = ImportStrategy.SKIP,
        default_source: LeadSource = LeadSource.CSV,
        default_country: str = "US",
        skip_header: bool = True,
        file_name: Optional[str] = None,
        created_by: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Import leads from CSV content.

        Args:
            csv_content: Raw CSV string
            mapping: Column mapping configuration
            strategy: Dedup strategy (skip, update, merge)
            default_source: Default lead source
            default_country: Default country for phone normalization
            skip_header: Whether to skip first row
            file_name: Original file name
            created_by: User ID who initiated import

        Returns:
            Import job result with statistics
        """
        # Create import job
        job = self.db.create_import_job(
            source_type="csv",
            file_name=file_name,
            strategy=strategy.value,
            created_by=created_by
        )
        job_id = job['id']

        # Update job to processing
        self.db.update_import_job(
            job_id,
            status=ImportJobStatus.PROCESSING.value,
            started_at=datetime.utcnow().isoformat()
        )

        stats = {
            "total_rows": 0,
            "imported": 0,
            "updated": 0,
            "skipped_duplicates": 0,
            "failed": 0
        }

        try:
            # Parse CSV
            reader = csv.DictReader(StringIO(csv_content))
            rows = list(reader)
            stats["total_rows"] = len(rows)

            for row_num, row in enumerate(rows, start=2 if skip_header else 1):
                try:
                    # Map fields
                    lead_data = self._map_csv_row(row, mapping, default_source, default_country)

                    if not lead_data.phone:
                        raise ValueError("Phone number is required")

                    # Process with dedup
                    result = self._process_lead_upsert(
                        lead_data,
                        strategy,
                        default_country,
                        created_by
                    )

                    if result == "imported":
                        stats["imported"] += 1
                    elif result == "updated":
                        stats["updated"] += 1
                    elif result == "skipped":
                        stats["skipped_duplicates"] += 1

                except Exception as e:
                    stats["failed"] += 1
                    self.db.add_import_error(
                        job_id=job_id,
                        row_number=row_num,
                        raw_data=dict(row),
                        error_message=str(e)
                    )
                    logger.warning(f"Import row {row_num} failed: {e}")

            # Update job as completed
            self.db.update_import_job(
                job_id,
                status=ImportJobStatus.COMPLETED.value,
                completed_at=datetime.utcnow().isoformat(),
                **stats
            )

            logger.info(f"CSV import completed: {stats}")

        except Exception as e:
            # Update job as failed
            self.db.update_import_job(
                job_id,
                status=ImportJobStatus.FAILED.value,
                completed_at=datetime.utcnow().isoformat(),
                error_message=str(e),
                **stats
            )
            logger.error(f"CSV import failed: {e}")

        return self.db.get_import_job(job_id)

    def _map_csv_row(
        self,
        row: Dict[str, str],
        mapping: CSVColumnMapping,
        default_source: LeadSource,
        default_country: str
    ) -> LeadUpsertDTO:
        """Map CSV row to LeadUpsertDTO using column mapping"""

        def get_value(field_name: str) -> Optional[str]:
            """Get value from row using mapped column name"""
            column = getattr(mapping, field_name, None)
            if column and column in row:
                return row[column].strip() if row[column] else None
            return None

        # Parse tags if provided
        tags = None
        tags_value = get_value("tags")
        if tags_value:
            tags = [t.strip() for t in tags_value.split(",") if t.strip()]

        # Determine source
        source_value = get_value("source")
        if source_value:
            try:
                source = LeadSource(source_value.lower())
            except ValueError:
                source = default_source
        else:
            source = default_source

        return LeadUpsertDTO(
            full_name=get_value("full_name"),
            phone=get_value("phone") or "",
            email=get_value("email"),
            company=get_value("company"),
            city=get_value("city"),
            country=get_value("country") or default_country,
            source=source.value,
            campaign=get_value("campaign"),
            tags=tags,
            notes=get_value("notes"),
            use_case=get_value("use_case"),
            raw_data=dict(row)
        )

    # ========================================================================
    # CONNECTOR IMPORT
    # ========================================================================

    def import_from_connector(
        self,
        connector_name: str,
        params: Optional[Dict[str, Any]] = None,
        strategy: ImportStrategy = ImportStrategy.SKIP,
        default_country: str = "US",
        created_by: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Import leads from a CRM connector.

        Args:
            connector_name: Name of the connector (hubspot, zoho, etc.)
            params: Connector-specific fetch parameters
            strategy: Dedup strategy
            default_country: Default country for phone normalization
            created_by: User ID who initiated import

        Returns:
            Import job result with statistics
        """
        # Get connector config
        config_record = self.db.get_connector_config(connector_name)
        if not config_record or not config_record.get('is_connected'):
            raise ValueError(f"Connector '{connector_name}' is not connected")

        # Get connector instance
        connector = ConnectorRegistry.get_instance(connector_name)
        if not connector:
            raise ValueError(f"Connector '{connector_name}' not found")

        # Decrypt and load config
        config = {}
        if config_record.get('config_encrypted'):
            try:
                # In production, decrypt the config
                config = json.loads(config_record['config_encrypted'])
            except:
                pass

        # Connect
        connector.connect(config)

        # Create import job
        job = self.db.create_import_job(
            source_type="crm",
            connector_name=connector_name,
            strategy=strategy.value,
            created_by=created_by
        )
        job_id = job['id']

        # Update job to processing
        self.db.update_import_job(
            job_id,
            status=ImportJobStatus.PROCESSING.value,
            started_at=datetime.utcnow().isoformat()
        )

        stats = {
            "total_rows": 0,
            "imported": 0,
            "updated": 0,
            "skipped_duplicates": 0,
            "failed": 0
        }

        try:
            # Fetch and process leads
            for lead_data in connector.fetch_leads(params):
                stats["total_rows"] += 1

                try:
                    if not lead_data.phone:
                        raise ValueError("Phone number is required")

                    result = self._process_lead_upsert(
                        lead_data,
                        strategy,
                        default_country,
                        created_by
                    )

                    if result == "imported":
                        stats["imported"] += 1
                    elif result == "updated":
                        stats["updated"] += 1
                    elif result == "skipped":
                        stats["skipped_duplicates"] += 1

                except Exception as e:
                    stats["failed"] += 1
                    self.db.add_import_error(
                        job_id=job_id,
                        row_number=stats["total_rows"],
                        raw_data=lead_data.raw_data,
                        error_message=str(e)
                    )
                    logger.warning(f"Connector import row {stats['total_rows']} failed: {e}")

            # Update connector last sync
            self.db.update_connector_sync(connector_name)

            # Update job as completed
            self.db.update_import_job(
                job_id,
                status=ImportJobStatus.COMPLETED.value,
                completed_at=datetime.utcnow().isoformat(),
                **stats
            )

            logger.info(f"Connector import completed from {connector_name}: {stats}")

        except Exception as e:
            self.db.update_import_job(
                job_id,
                status=ImportJobStatus.FAILED.value,
                completed_at=datetime.utcnow().isoformat(),
                error_message=str(e),
                **stats
            )
            logger.error(f"Connector import failed: {e}")

        return self.db.get_import_job(job_id)

    # ========================================================================
    # DEDUP AND UPSERT LOGIC
    # ========================================================================

    def _process_lead_upsert(
        self,
        lead_data: LeadUpsertDTO,
        strategy: ImportStrategy,
        default_country: str,
        created_by: Optional[int] = None
    ) -> str:
        """
        Process lead with deduplication.

        Returns: "imported", "updated", or "skipped"
        """
        phone_normalized = normalize_phone(lead_data.phone, default_country)
        email_normalized = normalize_email(lead_data.email) if lead_data.email else None

        # Check for existing lead by phone (primary dedup key)
        existing = self.db.get_lead_by_phone(phone_normalized)

        # If not found by phone, check by email (secondary dedup key)
        if not existing and email_normalized:
            existing = self.db.get_lead_by_email(email_normalized)

        if existing:
            # Duplicate found
            if strategy == ImportStrategy.SKIP:
                # Log activity
                self.db.add_activity(
                    lead_id=existing['id'],
                    activity_type=LeadActivityType.IMPORTED.value,
                    payload={
                        "action": "skipped_duplicate",
                        "source": lead_data.source
                    },
                    created_by=created_by
                )
                return "skipped"

            elif strategy == ImportStrategy.UPDATE:
                # Update existing with non-empty incoming fields
                updates = self._get_update_fields(lead_data, existing)
                if updates:
                    self.db.update_lead(existing['id'], **updates)
                    self.db.add_activity(
                        lead_id=existing['id'],
                        activity_type=LeadActivityType.IMPORTED.value,
                        payload={
                            "action": "updated",
                            "fields": list(updates.keys()),
                            "source": lead_data.source
                        },
                        created_by=created_by
                    )
                return "updated"

            elif strategy == ImportStrategy.MERGE:
                # Merge tags, notes, take higher score
                updates = self._get_merge_fields(lead_data, existing)
                if updates:
                    self.db.update_lead(existing['id'], **updates)
                    self.db.add_activity(
                        lead_id=existing['id'],
                        activity_type=LeadActivityType.IMPORTED.value,
                        payload={
                            "action": "merged",
                            "fields": list(updates.keys()),
                            "source": lead_data.source
                        },
                        created_by=created_by
                    )
                return "updated"

        else:
            # No duplicate - create new lead
            lead = self.db.create_lead(
                phone=lead_data.phone,
                full_name=lead_data.full_name,
                email=lead_data.email,
                company=lead_data.company,
                city=lead_data.city,
                country=lead_data.country,
                source=lead_data.source,
                campaign=lead_data.campaign,
                tags=lead_data.tags,
                notes=lead_data.notes,
                use_case=lead_data.use_case,
                external_id=lead_data.external_id,
                external_source=lead_data.external_source,
                created_by=created_by,
                default_country=default_country
            )

            self.db.add_activity(
                lead_id=lead['id'],
                activity_type=LeadActivityType.IMPORTED.value,
                payload={
                    "action": "created",
                    "source": lead_data.source,
                    "external_id": lead_data.external_id
                },
                created_by=created_by
            )

            return "imported"

    def _get_update_fields(
        self,
        lead_data: LeadUpsertDTO,
        existing: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Get fields to update (non-empty incoming overwrites empty existing)"""
        updates = {}

        field_mapping = {
            'full_name': 'full_name',
            'email': 'email',
            'company': 'company',
            'city': 'city',
            'country': 'country',
            'campaign': 'campaign',
            'use_case': 'use_case'
        }

        for dto_field, db_field in field_mapping.items():
            incoming_value = getattr(lead_data, dto_field, None)
            existing_value = existing.get(db_field)

            # Update if incoming is non-empty and existing is empty
            if incoming_value and not existing_value:
                updates[db_field] = incoming_value

        return updates

    def _get_merge_fields(
        self,
        lead_data: LeadUpsertDTO,
        existing: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Get fields to merge"""
        updates = {}

        # Merge tags (union)
        incoming_tags = lead_data.tags or []
        existing_tags = existing.get('tags', []) or []
        if incoming_tags:
            merged_tags = list(set(existing_tags + incoming_tags))
            if merged_tags != existing_tags:
                updates['tags'] = merged_tags

        # Merge notes (append)
        if lead_data.notes:
            existing_notes = existing.get('notes') or ""
            timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
            source = lead_data.external_source or "import"
            merged_notes = f"{existing_notes}\n\n[{timestamp} - {source}]\n{lead_data.notes}".strip()
            updates['notes'] = merged_notes

        # Also do update-style merging for empty fields
        updates.update(self._get_update_fields(lead_data, existing))

        return updates

    # ========================================================================
    # IMPORT JOB MANAGEMENT
    # ========================================================================

    def get_import_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get import job by ID"""
        return self.db.get_import_job(job_id)

    def list_import_jobs(
        self,
        status: Optional[str] = None,
        limit: int = 20,
        offset: int = 0
    ) -> Dict[str, Any]:
        """List import jobs"""
        return self.db.list_import_jobs(status, limit, offset)

    def get_import_errors(self, job_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Get errors for an import job"""
        return self.db.get_import_errors(job_id, limit)

    # ========================================================================
    # CONNECTOR MANAGEMENT
    # ========================================================================

    def list_connectors(self) -> List[Dict[str, Any]]:
        """List all available connectors with their status"""
        connectors = ConnectorRegistry.list_all()

        # Enrich with connection status from DB
        for connector in connectors:
            config = self.db.get_connector_config(connector['name'])
            if config:
                connector['is_connected'] = bool(config.get('is_connected'))
                connector['last_sync_at'] = config.get('last_sync_at')
            else:
                connector['is_connected'] = False
                connector['last_sync_at'] = None

        return connectors

    def connect_connector(
        self,
        connector_name: str,
        config: Dict[str, Any],
        created_by: Optional[int] = None
    ) -> Dict[str, Any]:
        """Connect a CRM connector"""
        connector = ConnectorRegistry.get_instance(connector_name)
        if not connector:
            raise ValueError(f"Connector '{connector_name}' not found")

        # Validate and connect
        validated_config = connector.connect(config)

        # Store config (in production, encrypt sensitive fields)
        config_encrypted = json.dumps(config)

        self.db.save_connector_config(
            connector_name=connector_name,
            auth_type=connector.auth_type.value,
            config_encrypted=config_encrypted,
            created_by=created_by
        )

        return {
            "connector": connector_name,
            "connected": True,
            "config": validated_config
        }

    def disconnect_connector(self, connector_name: str) -> bool:
        """Disconnect a CRM connector"""
        return self.db.disconnect_connector(connector_name)


# Singleton instance
_import_service: Optional[ImportService] = None


def get_import_service() -> ImportService:
    """Get import service singleton"""
    global _import_service
    if _import_service is None:
        _import_service = ImportService()
    return _import_service
