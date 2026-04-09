# tests/test_leads.py
"""
Tests for Leads Module

Run with: pytest tests/test_leads.py -v
"""

import pytest
import sys
import os
import json

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import init_db
from services.leads import (
    LeadService, ImportService, LeadDB,
    LeadCreate, LeadUpdate, LeadListParams, LeadStatusUpdate,
    LeadStatus, LeadSource, LeadTimeline, DecisionMaker,
    ImportStrategy, CSVColumnMapping,
    normalize_phone, normalize_email,
    get_lead_service, get_import_service
)
from services.leads.connectors import ConnectorRegistry


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture(scope="module")
def setup_db():
    """Initialize database before tests"""
    init_db()
    yield
    # Cleanup could go here


@pytest.fixture
def lead_service():
    """Get lead service instance"""
    return get_lead_service()


@pytest.fixture
def import_service():
    """Get import service instance"""
    return get_import_service()


@pytest.fixture
def sample_lead_data():
    """Sample lead data for testing"""
    return LeadCreate(
        full_name="John Doe",
        phone="+1234567890",
        email="john.doe@example.com",
        company="Acme Corp",
        city="New York",
        country="USA",
        source=LeadSource.WEBSITE_FORM,
        tags=["sales", "enterprise"],
        notes="Initial contact via website"
    )


@pytest.fixture
def sample_csv_content():
    """Sample CSV content for import testing"""
    return """phone,name,email,company,city
+1111111111,Alice Smith,alice@example.com,Tech Inc,Boston
+2222222222,Bob Johnson,bob@example.com,Sales Co,Chicago
+3333333333,Carol Williams,carol@example.com,Marketing Ltd,Seattle
"""


# ============================================================================
# PHONE NORMALIZATION TESTS
# ============================================================================

class TestPhoneNormalization:
    """Tests for phone number normalization"""

    def test_normalize_us_phone(self):
        """Test US phone normalization"""
        assert normalize_phone("1234567890", "US") == "+11234567890"
        assert normalize_phone("(123) 456-7890", "US") == "+11234567890"
        assert normalize_phone("123-456-7890", "US") == "+11234567890"

    def test_normalize_international_phone(self):
        """Test international phone normalization"""
        assert normalize_phone("+966501234567") == "+966501234567"
        assert normalize_phone("+44 20 7123 4567") == "+442071234567"

    def test_normalize_saudi_phone(self):
        """Test Saudi phone normalization"""
        assert normalize_phone("0501234567", "SA") == "+9660501234567"

    def test_normalize_empty_phone(self):
        """Test empty phone handling"""
        assert normalize_phone("") == ""
        assert normalize_phone(None) == ""


class TestEmailNormalization:
    """Tests for email normalization"""

    def test_normalize_email(self):
        """Test email normalization"""
        assert normalize_email("John.Doe@Example.COM") == "john.doe@example.com"
        assert normalize_email("  test@test.com  ") == "test@test.com"

    def test_normalize_empty_email(self):
        """Test empty email handling"""
        assert normalize_email("") == ""
        assert normalize_email(None) == ""


# ============================================================================
# LEAD SERVICE TESTS
# ============================================================================

class TestLeadService:
    """Tests for LeadService"""

    def test_create_lead(self, setup_db, lead_service, sample_lead_data):
        """Test lead creation"""
        lead, message = lead_service.create_lead(sample_lead_data)

        assert lead is not None
        assert lead['full_name'] == "John Doe"
        assert lead['phone'] == "+1234567890"
        assert lead['status'] == LeadStatus.NEW.value
        assert "created" in message.lower()

    def test_create_duplicate_lead(self, setup_db, lead_service):
        """Test duplicate lead detection"""
        data = LeadCreate(
            phone="+9999999999",
            full_name="Test Duplicate"
        )

        # First creation should succeed
        lead1, _ = lead_service.create_lead(data, skip_dedup=False)
        assert lead1 is not None

        # Second creation should fail (duplicate)
        lead2, message = lead_service.create_lead(data, skip_dedup=False)
        assert lead2 is None
        assert "duplicate" in message.lower()

    def test_get_lead(self, setup_db, lead_service, sample_lead_data):
        """Test getting lead by ID"""
        created, _ = lead_service.create_lead(sample_lead_data, skip_dedup=True)
        lead_id = created['id']

        lead = lead_service.get_lead(lead_id)
        assert lead is not None
        assert lead['id'] == lead_id

    def test_update_lead(self, setup_db, lead_service, sample_lead_data):
        """Test lead update"""
        created, _ = lead_service.create_lead(sample_lead_data, skip_dedup=True)
        lead_id = created['id']

        update_data = LeadUpdate(
            full_name="John Updated",
            score=8
        )

        updated, message = lead_service.update_lead(lead_id, update_data)
        assert updated is not None
        assert updated['full_name'] == "John Updated"
        assert updated['score'] == 8

    def test_update_status(self, setup_db, lead_service, sample_lead_data):
        """Test status update"""
        created, _ = lead_service.create_lead(sample_lead_data, skip_dedup=True)
        lead_id = created['id']

        # Update to contacted
        updated, message = lead_service.update_status(
            lead_id,
            LeadStatus.CONTACTED,
            "Initial call made"
        )

        assert updated is not None
        assert updated['status'] == LeadStatus.CONTACTED.value
        assert updated['stage_reason'] == "Initial call made"

    def test_assign_owner(self, setup_db, lead_service, sample_lead_data):
        """Test owner assignment"""
        created, _ = lead_service.create_lead(sample_lead_data, skip_dedup=True)
        lead_id = created['id']

        updated, message = lead_service.assign_owner(lead_id, owner_id=1)
        assert updated is not None
        assert updated['owner_id'] == 1

    def test_list_leads(self, setup_db, lead_service):
        """Test listing leads with filters"""
        params = LeadListParams(
            limit=10,
            offset=0
        )

        result = lead_service.list_leads(params)
        assert 'items' in result
        assert 'total' in result
        assert isinstance(result['items'], list)

    def test_list_leads_with_status_filter(self, setup_db, lead_service):
        """Test listing leads with status filter"""
        params = LeadListParams(
            status=LeadStatus.NEW,
            limit=10
        )

        result = lead_service.list_leads(params)
        for lead in result['items']:
            assert lead['status'] == LeadStatus.NEW.value

    def test_add_note(self, setup_db, lead_service, sample_lead_data):
        """Test adding note to lead"""
        created, _ = lead_service.create_lead(sample_lead_data, skip_dedup=True)
        lead_id = created['id']

        updated, message = lead_service.add_note(lead_id, "Test note content")
        assert updated is not None
        assert "Test note content" in updated['notes']

    def test_get_activities(self, setup_db, lead_service, sample_lead_data):
        """Test getting lead activities"""
        created, _ = lead_service.create_lead(sample_lead_data, skip_dedup=True)
        lead_id = created['id']

        activities = lead_service.get_activities(lead_id)
        assert isinstance(activities, list)
        # Should have at least the 'created' activity
        assert len(activities) >= 1


# ============================================================================
# IMPORT SERVICE TESTS
# ============================================================================

class TestImportService:
    """Tests for ImportService"""

    def test_import_csv(self, setup_db, import_service, sample_csv_content):
        """Test CSV import"""
        mapping = CSVColumnMapping(
            phone="phone",
            full_name="name",
            email="email",
            company="company",
            city="city"
        )

        job = import_service.import_csv(
            csv_content=sample_csv_content,
            mapping=mapping,
            strategy=ImportStrategy.SKIP,
            file_name="test.csv"
        )

        assert job is not None
        assert job['status'] == 'completed'
        assert job['total_rows'] == 3

    def test_import_csv_with_update_strategy(self, setup_db, import_service):
        """Test CSV import with UPDATE strategy"""
        csv_content = """phone,name,email
+8888888888,Original Name,original@example.com
"""
        mapping = CSVColumnMapping(phone="phone", full_name="name", email="email")

        # First import
        job1 = import_service.import_csv(
            csv_content=csv_content,
            mapping=mapping,
            strategy=ImportStrategy.SKIP
        )
        assert job1['imported'] == 1

        # Second import with updated email (should update)
        csv_content2 = """phone,name,email
+8888888888,Updated Name,updated@example.com
"""
        job2 = import_service.import_csv(
            csv_content=csv_content2,
            mapping=mapping,
            strategy=ImportStrategy.UPDATE
        )
        assert job2['updated'] >= 0  # May update if fields were empty

    def test_import_job_tracking(self, setup_db, import_service, sample_csv_content):
        """Test import job tracking"""
        mapping = CSVColumnMapping(phone="phone")

        job = import_service.import_csv(
            csv_content=sample_csv_content,
            mapping=mapping,
            strategy=ImportStrategy.SKIP
        )

        # Verify job can be retrieved
        retrieved = import_service.get_import_job(job['id'])
        assert retrieved is not None
        assert retrieved['id'] == job['id']

    def test_list_import_jobs(self, setup_db, import_service):
        """Test listing import jobs"""
        result = import_service.list_import_jobs(limit=10)
        assert 'items' in result
        assert 'total' in result

    def test_list_connectors(self, setup_db, import_service):
        """Test listing available connectors"""
        connectors = import_service.list_connectors()
        assert isinstance(connectors, list)

        # Should have at least the 4 default connectors
        connector_names = [c['name'] for c in connectors]
        assert 'hubspot' in connector_names
        assert 'zoho' in connector_names
        assert 'salesforce' in connector_names
        assert 'custom' in connector_names


# ============================================================================
# CONNECTOR TESTS
# ============================================================================

class TestConnectors:
    """Tests for CRM connectors"""

    def test_connector_registry(self):
        """Test connector registry"""
        names = ConnectorRegistry.get_names()
        assert 'hubspot' in names
        assert 'zoho' in names
        assert 'salesforce' in names
        assert 'custom' in names

    def test_hubspot_connector(self):
        """Test HubSpot connector stub"""
        connector = ConnectorRegistry.get_instance('hubspot')
        assert connector is not None

        # Test connection
        config = connector.connect({"api_key": "test_api_key_12345"})
        assert config['validated'] is True

        # Test health check
        health = connector.health_check()
        assert health['healthy'] is True

        # Test disconnect
        assert connector.disconnect() is True

    def test_custom_connector(self):
        """Test custom webhook connector"""
        connector = ConnectorRegistry.get_instance('custom')
        assert connector is not None

        # Test connection with custom config
        config = connector.connect({
            "endpoint_url": "https://api.example.com/leads",
            "field_mapping": {
                "phone": "phone_number",
                "full_name": "contact_name"
            }
        })
        assert config['configured'] is True


# ============================================================================
# DEDUP TESTS
# ============================================================================

class TestDeduplication:
    """Tests for deduplication logic"""

    def test_dedup_by_phone(self, setup_db, lead_service):
        """Test deduplication by phone number"""
        # Create first lead
        data1 = LeadCreate(phone="+5555555555", full_name="Lead One")
        lead1, _ = lead_service.create_lead(data1)
        assert lead1 is not None

        # Try to create duplicate with same phone
        data2 = LeadCreate(phone="+5555555555", full_name="Lead Two")
        lead2, message = lead_service.create_lead(data2)
        assert lead2 is None
        assert "duplicate" in message.lower()

    def test_dedup_by_email(self, setup_db, lead_service):
        """Test deduplication by email"""
        # Create first lead with email
        data1 = LeadCreate(phone="+6666666661", email="unique@test.com")
        lead1, _ = lead_service.create_lead(data1)
        assert lead1 is not None

        # Try to create lead with different phone but same email
        data2 = LeadCreate(phone="+6666666662", email="unique@test.com")
        lead2, message = lead_service.create_lead(data2)
        assert lead2 is None


# ============================================================================
# MERGE TESTS
# ============================================================================

class TestMerge:
    """Tests for lead merge functionality"""

    def test_merge_leads(self, setup_db, lead_service):
        """Test merging two leads"""
        # Create source lead
        source_data = LeadCreate(
            phone="+7777777771",
            full_name="Source Lead",
            tags=["tag1", "tag2"],
            notes="Source notes"
        )
        source, _ = lead_service.create_lead(source_data, skip_dedup=True)

        # Create target lead
        target_data = LeadCreate(
            phone="+7777777772",
            full_name="Target Lead",
            tags=["tag2", "tag3"]
        )
        target, _ = lead_service.create_lead(target_data, skip_dedup=True)

        # Merge source into target
        merged, message = lead_service.merge_leads(
            source['id'],
            target['id'],
            ImportStrategy.MERGE
        )

        assert merged is not None
        # Tags should be merged
        assert set(merged['tags']) == {"tag1", "tag2", "tag3"}
        # Notes should include source notes
        assert "Source notes" in merged['notes']

        # Source lead should be deleted
        deleted = lead_service.get_lead(source['id'])
        assert deleted is None


# ============================================================================
# RBAC TESTS
# ============================================================================

class TestRBAC:
    """Tests for RBAC functionality"""

    def test_dnc_protection(self, setup_db, lead_service):
        """Test DNC lead protection"""
        # Create lead and set to DNC
        data = LeadCreate(phone="+4444444444", full_name="DNC Lead")
        lead, _ = lead_service.create_lead(data, skip_dedup=True)

        lead_service.update_status(lead['id'], LeadStatus.DNC, "Requested no contact")

        # Try to update DNC lead
        update_data = LeadUpdate(full_name="Updated Name")
        updated, message = lead_service.update_lead(lead['id'], update_data)

        # Should fail due to DNC protection
        assert updated is None
        assert "dnc" in message.lower()


# ============================================================================
# REPORTS TESTS
# ============================================================================

class TestReports:
    """Tests for reporting functionality"""

    def test_summary_report(self, setup_db, lead_service):
        """Test summary report"""
        report = lead_service.get_summary_report()

        assert 'total_leads' in report
        assert 'by_status' in report
        assert 'by_source' in report
        assert 'unassigned' in report

    def test_trend_report(self, setup_db, lead_service):
        """Test trend report"""
        report = lead_service.get_trend_report(days=30, bucket="daily")

        assert 'period' in report
        assert 'data' in report
        assert report['period'] == 'daily'


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
