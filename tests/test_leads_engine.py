# tests/test_leads_engine.py
"""
Tests for Leads Engine Module

Run with: pytest tests/test_leads_engine.py -v
"""

import pytest
import sys
import os
import json

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import init_db
from services.leads.engine import (
    get_playbook_service, get_routing_service, get_asset_service,
    get_handoff_service, get_policy_service, get_leads_engine,
    PlaybookCreate, PlaybookUpdate, PlaybookStepCreate,
    RoutingRuleCreate, SLAConfigCreate,
    AssetCreate, AssetUpdate, AssetType, Channel,
    HandoffCreate, HandoffUpdate, HandoffStatus,
    QuietHoursConfig, AttemptLimitsConfig, ConsentStatus,
    ActionType, MaturityStage, RoutingActionType
)
from services.leads import get_lead_service, LeadCreate


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture(scope="module")
def setup_db():
    """Initialize database before tests"""
    init_db()
    yield


@pytest.fixture
def playbook_service():
    return get_playbook_service()


@pytest.fixture
def routing_service():
    return get_routing_service()


@pytest.fixture
def asset_service():
    return get_asset_service()


@pytest.fixture
def handoff_service():
    return get_handoff_service()


@pytest.fixture
def policy_service():
    return get_policy_service()


@pytest.fixture
def leads_engine():
    return get_leads_engine()


@pytest.fixture
def lead_service():
    return get_lead_service()


@pytest.fixture
def sample_lead(setup_db, lead_service):
    """Create a sample lead for testing"""
    lead, _ = lead_service.create_lead(
        LeadCreate(
            phone="+1999888777" + str(os.getpid())[-4:],
            full_name="Engine Test Lead",
            email="engine.test@example.com",
            company="Test Corp",
            source="website_form"
        ),
        skip_dedup=True
    )
    return lead


# ============================================================================
# PLAYBOOK TESTS
# ============================================================================

class TestPlaybookService:
    """Tests for PlaybookService"""

    def test_create_playbook(self, setup_db, playbook_service):
        """Test playbook creation"""
        data = PlaybookCreate(
            name="Test Playbook",
            description="Test description",
            trigger_type="manual",
            steps=[
                PlaybookStepCreate(
                    step_order=1,
                    action_type=ActionType.CALL,
                    channel=Channel.CALL,
                    delay_minutes=0
                ),
                PlaybookStepCreate(
                    step_order=2,
                    action_type=ActionType.SMS,
                    channel=Channel.SMS,
                    delay_minutes=60
                )
            ]
        )

        playbook, message = playbook_service.create_playbook(data)

        assert playbook is not None
        assert playbook['name'] == "Test Playbook"
        assert len(playbook['steps']) == 2

    def test_list_playbooks(self, setup_db, playbook_service):
        """Test listing playbooks"""
        result = playbook_service.list_playbooks(limit=10)

        assert 'items' in result
        assert 'total' in result
        assert isinstance(result['items'], list)

    def test_update_playbook(self, setup_db, playbook_service):
        """Test playbook update"""
        # Create a playbook first
        create_data = PlaybookCreate(
            name="Update Test Playbook",
            steps=[]
        )
        playbook, _ = playbook_service.create_playbook(create_data)

        # Update it
        update_data = PlaybookUpdate(
            name="Updated Playbook Name",
            priority=10
        )
        updated, message = playbook_service.update_playbook(playbook['id'], update_data)

        assert updated is not None
        assert updated['name'] == "Updated Playbook Name"
        assert updated['priority'] == 10

    def test_assign_playbook_to_lead(self, setup_db, playbook_service, sample_lead):
        """Test assigning playbook to lead"""
        # Create playbook
        data = PlaybookCreate(name="Assign Test", steps=[])
        playbook, _ = playbook_service.create_playbook(data)

        # Assign to lead
        success, message = playbook_service.assign_playbook_to_lead(
            sample_lead['id'],
            playbook['id']
        )

        assert success is True


# ============================================================================
# ROUTING TESTS
# ============================================================================

class TestRoutingService:
    """Tests for RoutingService"""

    def test_create_routing_rule(self, setup_db, routing_service):
        """Test routing rule creation"""
        data = RoutingRuleCreate(
            name="Test Routing Rule",
            conditions={"sources": ["website_form"]},
            action_type=RoutingActionType.ASSIGN_POOL,
            action_params={"pool": "sales_team"}
        )

        rule, message = routing_service.create_routing_rule(data)

        assert rule is not None
        assert rule['name'] == "Test Routing Rule"

    def test_create_sla_config(self, setup_db, routing_service):
        """Test SLA config creation"""
        data = SLAConfigCreate(
            name="Test SLA",
            response_time_minutes=60,
            escalation_time_minutes=120,
            auto_reassign=True
        )

        config, message = routing_service.create_sla_config(data)

        assert config is not None
        assert config['response_time_minutes'] == 60

    def test_list_routing_rules(self, setup_db, routing_service):
        """Test listing routing rules"""
        result = routing_service.list_routing_rules(limit=10)

        assert 'items' in result
        assert 'total' in result

    def test_list_sla_configs(self, setup_db, routing_service):
        """Test listing SLA configs"""
        result = routing_service.list_sla_configs(limit=10)

        assert 'items' in result
        assert 'total' in result


# ============================================================================
# ASSET TESTS
# ============================================================================

class TestAssetService:
    """Tests for AssetService"""

    def test_create_template(self, setup_db, asset_service):
        """Test template creation"""
        data = AssetCreate(
            asset_type=AssetType.TEMPLATE,
            name="Test Template",
            content="Hello {{name}}, welcome to {{company}}!",
            language="en",
            channel=Channel.SMS,
            variables=["name", "company"]
        )

        asset, message = asset_service.create_asset(data)

        assert asset is not None
        assert asset['name'] == "Test Template"
        assert asset['asset_type'] == "template"

    def test_create_objection(self, setup_db, asset_service):
        """Test objection creation"""
        data = AssetCreate(
            asset_type=AssetType.OBJECTION,
            name="Price Objection",
            content="I understand budget is a concern. Let me show you the ROI...",
            language="en",
            tags=["price", "budget", "cost"]
        )

        asset, message = asset_service.create_asset(data)

        assert asset is not None
        assert asset['asset_type'] == "objection"

    def test_render_template(self, setup_db, asset_service):
        """Test template rendering"""
        # Create template
        data = AssetCreate(
            asset_type=AssetType.TEMPLATE,
            name="Render Test",
            content="Hi {{first_name}}, call from {{company}}",
            language="en"
        )
        asset, _ = asset_service.create_asset(data)

        # Render it
        rendered, error = asset_service.render_template(
            asset['id'],
            {"first_name": "John", "company": "Acme"}
        )

        assert rendered == "Hi John, call from Acme"

    def test_list_assets(self, setup_db, asset_service):
        """Test listing assets"""
        result = asset_service.list_assets(limit=10)

        assert 'items' in result
        assert 'total' in result

    def test_asset_stats(self, setup_db, asset_service):
        """Test asset statistics"""
        stats = asset_service.get_asset_stats()

        assert 'total' in stats
        assert 'by_type' in stats
        assert 'most_used' in stats


# ============================================================================
# HANDOFF TESTS
# ============================================================================

class TestHandoffService:
    """Tests for HandoffService"""

    def test_create_handoff(self, setup_db, handoff_service, sample_lead):
        """Test handoff creation"""
        data = HandoffCreate(
            lead_id=sample_lead['id'],
            priority="high",
            reason="Hot lead ready for sales"
        )

        handoff, message = handoff_service.create_handoff(data)

        assert handoff is not None
        assert handoff['priority'] == "high"
        assert handoff['status'] == "pending"

    def test_get_inbox(self, setup_db, handoff_service):
        """Test getting sales inbox"""
        result = handoff_service.get_inbox(limit=10)

        assert 'items' in result
        assert 'total' in result

    def test_inbox_stats(self, setup_db, handoff_service):
        """Test inbox statistics"""
        stats = handoff_service.get_inbox_stats()

        assert 'pending' in stats
        assert 'by_priority' in stats

    def test_accept_handoff(self, setup_db, handoff_service, sample_lead):
        """Test accepting a handoff"""
        # Create handoff
        data = HandoffCreate(lead_id=sample_lead['id'], priority="medium")
        handoff, _ = handoff_service.create_handoff(data)

        # Accept it
        updated, message = handoff_service.accept_handoff(handoff['id'], user_id=1)

        assert updated is not None
        assert updated['status'] == "accepted"

    def test_reject_handoff(self, setup_db, handoff_service, sample_lead):
        """Test rejecting a handoff"""
        # Create handoff
        data = HandoffCreate(lead_id=sample_lead['id'], priority="low")
        handoff, _ = handoff_service.create_handoff(data)

        # Reject it
        updated, message = handoff_service.reject_handoff(
            handoff['id'],
            user_id=1,
            reason="Not qualified"
        )

        assert updated is not None
        assert updated['status'] == "rejected"
        assert updated['rejection_reason'] == "Not qualified"


# ============================================================================
# POLICY TESTS
# ============================================================================

class TestPolicyService:
    """Tests for PolicyService"""

    def test_check_dnc(self, setup_db, policy_service, sample_lead):
        """Test DNC check"""
        result = policy_service.check_dnc(sample_lead)

        assert result.policy_name == "dnc"
        assert result.passed is True  # Not on DNC

    def test_check_consent(self, setup_db, policy_service, sample_lead):
        """Test consent check"""
        # For call, pending consent should pass
        result = policy_service.check_consent(sample_lead, Channel.CALL)
        assert result.passed is True

        # For SMS, pending consent should fail
        result = policy_service.check_consent(sample_lead, Channel.SMS)
        assert result.passed is False

    def test_add_to_dnc(self, setup_db, policy_service, lead_service):
        """Test adding lead to DNC"""
        # Create a lead
        lead, _ = lead_service.create_lead(
            LeadCreate(
                phone="+1777666555" + str(os.getpid())[-4:],
                full_name="DNC Test"
            ),
            skip_dedup=True
        )

        # Add to DNC
        success, message = policy_service.add_to_dnc(lead['id'], "Requested")

        assert success is True

        # Verify DNC check fails
        updated_lead = lead_service.get_lead(lead['id'])
        result = policy_service.check_dnc(updated_lead)
        assert result.passed is False

    def test_update_consent(self, setup_db, policy_service, sample_lead):
        """Test updating consent status"""
        success, message = policy_service.update_consent(
            sample_lead['id'],
            ConsentStatus.OPTED_IN
        )

        assert success is True

    def test_create_quiet_hours_config(self, setup_db, policy_service):
        """Test creating quiet hours config"""
        data = QuietHoursConfig(
            name="Test Quiet Hours",
            timezone="UTC",
            start_time="22:00",
            end_time="08:00"
        )

        config, message = policy_service.create_quiet_hours_config(data)

        assert config is not None
        assert config['start_time'] == "22:00"

    def test_set_attempt_limits(self, setup_db, policy_service):
        """Test setting attempt limits"""
        data = AttemptLimitsConfig(
            channel=Channel.CALL,
            max_attempts_per_day=3,
            max_attempts_total=10,
            cooldown_minutes=30
        )

        config, message = policy_service.set_attempt_limits(data)

        assert config is not None
        assert config['max_attempts_per_day'] == 3


# ============================================================================
# ENGINE ORCHESTRATOR TESTS
# ============================================================================

class TestLeadsEngine:
    """Tests for LeadsEngine orchestrator"""

    def test_process_lead(self, setup_db, leads_engine, sample_lead):
        """Test processing a lead"""
        decision = leads_engine.process_lead(sample_lead['id'], trigger="test")

        assert decision is not None
        assert decision.lead_id == sample_lead['id']
        assert decision.decision_type is not None

    def test_process_lead_with_policies(self, setup_db, leads_engine, lead_service, policy_service):
        """Test that policies are enforced"""
        # Create a lead
        lead, _ = lead_service.create_lead(
            LeadCreate(
                phone="+1888777666" + str(os.getpid())[-4:],
                full_name="Policy Test"
            ),
            skip_dedup=True
        )

        # Add to DNC
        policy_service.add_to_dnc(lead['id'], "Test")

        # Process - should be blocked
        decision = leads_engine.process_lead(lead['id'], trigger="test")

        assert decision.blocked is True
        assert "dnc" in decision.blocked_reason.lower()

    def test_update_lead_scores(self, setup_db, leads_engine, sample_lead):
        """Test updating lead scores"""
        success, message = leads_engine.update_lead_scores(
            sample_lead['id'],
            {
                "maturity_score": 75,
                "fit_score": 80,
                "intent_score": 60
            }
        )

        assert success is True

    def test_engine_stats(self, setup_db, leads_engine):
        """Test getting engine statistics"""
        stats = leads_engine.get_engine_stats(days=7)

        assert 'total_runs' in stats
        assert 'by_decision' in stats
        assert 'leads_by_stage' in stats


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestEngineIntegration:
    """Integration tests for engine workflow"""

    def test_full_workflow(self, setup_db, lead_service, playbook_service, leads_engine):
        """Test a full lead maturation workflow"""
        # 1. Create lead
        lead, _ = lead_service.create_lead(
            LeadCreate(
                phone="+1555444333" + str(os.getpid())[-4:],
                full_name="Workflow Test",
                source="website_form"
            ),
            skip_dedup=True
        )
        assert lead is not None

        # 2. Create and assign playbook
        playbook, _ = playbook_service.create_playbook(
            PlaybookCreate(
                name="Workflow Playbook",
                steps=[
                    PlaybookStepCreate(
                        step_order=1,
                        action_type=ActionType.CALL,
                        channel=Channel.CALL,
                        delay_minutes=0
                    )
                ]
            )
        )

        playbook_service.assign_playbook_to_lead(lead['id'], playbook['id'])

        # 3. Update scores
        leads_engine.update_lead_scores(lead['id'], {
            "maturity_score": 50,
            "fit_score": 60
        })

        # 4. Process lead
        decision = leads_engine.process_lead(lead['id'], trigger="test")

        # Should get a decision
        assert decision is not None
        assert decision.lead_id == lead['id']


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
