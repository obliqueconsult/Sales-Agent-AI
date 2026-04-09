# tests/test_action_hub.py
"""
Tests for Action Hub functionality.

Run with: pytest tests/test_action_hub.py -v
"""

import pytest
import asyncio
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import init_db, ActionDB, CallDB
from services.action_hub import (
    ActionExtractor, ActionMerger, ActionService, ExecutionService,
    ActionCreate, ActionUpdate, ActionListParams, ExecuteActionRequest,
    ActionType, ActionPriority, ActionStatus, Evidence,
    MockEmailProvider, MockDocumentProvider, MockCallSchedulerProvider
)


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
def action_service():
    """Get action service instance"""
    return ActionService()


@pytest.fixture
def execution_service():
    """Get execution service with mock providers"""
    return ExecutionService(
        email_provider=MockEmailProvider(),
        document_provider=MockDocumentProvider(),
        call_scheduler=MockCallSchedulerProvider()
    )


@pytest.fixture
def sample_transcript():
    """Sample call transcript for testing"""
    return [
        {"speaker": "bot", "text": "Hi, is this John? I'm calling from Acme Corp."},
        {"speaker": "customer", "text": "Yes, this is John."},
        {"speaker": "bot", "text": "Great! I wanted to follow up about our services."},
        {"speaker": "customer", "text": "Sure, can you send me an email with more details?"},
        {"speaker": "bot", "text": "Absolutely! I'll send that right over."},
        {"speaker": "customer", "text": "Also, can you call me back tomorrow morning?"},
        {"speaker": "bot", "text": "Of course! I'll schedule a callback for tomorrow."},
    ]


@pytest.fixture
def sample_call_metadata():
    """Sample call metadata"""
    return {
        "customer_phone": "+1234567890",
        "customer_name": "John Doe",
        "outcome": "interested",
        "interested": True
    }


# ============================================================================
# ACTION EXTRACTOR TESTS
# ============================================================================

class TestActionExtractor:
    """Tests for ActionExtractor"""

    def test_extract_email_action(self, sample_transcript, sample_call_metadata):
        """Test extracting email action from transcript"""
        extractor = ActionExtractor()
        actions = extractor.extract_from_call(
            call_sid="test-call-001",
            transcript=sample_transcript,
            call_metadata=sample_call_metadata
        )

        # Should find email action
        email_actions = [a for a in actions if a.action_type == ActionType.SEND_EMAIL]
        assert len(email_actions) >= 1

        action = email_actions[0]
        assert action.customer_phone == "+1234567890"
        assert action.customer_name == "John Doe"
        assert action.confidence > 0

    def test_extract_followup_action(self, sample_transcript, sample_call_metadata):
        """Test extracting follow-up call action"""
        extractor = ActionExtractor()
        actions = extractor.extract_from_call(
            call_sid="test-call-002",
            transcript=sample_transcript,
            call_metadata=sample_call_metadata
        )

        # Should find followup action
        followup_actions = [a for a in actions if a.action_type == ActionType.FOLLOWUP_CALL]
        assert len(followup_actions) >= 1

    def test_high_priority_for_interested(self, sample_call_metadata):
        """Test that interested customers get high priority"""
        extractor = ActionExtractor()

        transcript = [
            {"speaker": "customer", "text": "I'm very interested, please call me back!"}
        ]

        actions = extractor.extract_from_call(
            call_sid="test-call-003",
            transcript=transcript,
            call_metadata=sample_call_metadata
        )

        # Should have high priority actions
        high_priority = [a for a in actions if a.priority == ActionPriority.HIGH]
        assert len(high_priority) >= 1

    def test_no_actions_for_simple_conversation(self):
        """Test that simple conversations don't create spurious actions"""
        extractor = ActionExtractor()

        transcript = [
            {"speaker": "bot", "text": "Hello, how are you?"},
            {"speaker": "customer", "text": "I'm fine, thanks."},
            {"speaker": "bot", "text": "Great, have a nice day!"},
        ]

        actions = extractor.extract_from_call(
            call_sid="test-call-004",
            transcript=transcript,
            call_metadata={"customer_phone": "+1111111111"}
        )

        # Should have minimal or no actions
        assert len(actions) <= 1  # Might create a generic followup


# ============================================================================
# ACTION DATABASE TESTS
# ============================================================================

class TestActionDB:
    """Tests for ActionDB operations"""

    def test_create_action(self, setup_db):
        """Test creating an action"""
        action = ActionDB.create_action(
            action_type="SEND_EMAIL",
            title="Test Email Action",
            description="Test description",
            priority="HIGH",
            customer_phone="+9999999999",
            customer_name="Test User",
            confidence=0.95
        )

        assert action is not None
        assert action["id"] > 0
        assert action["action_type"] == "SEND_EMAIL"
        assert action["title"] == "Test Email Action"
        assert action["priority"] == "HIGH"
        assert action["status"] == "OPEN"

    def test_get_action(self, setup_db):
        """Test retrieving an action"""
        # Create first
        created = ActionDB.create_action(
            action_type="FOLLOWUP_CALL",
            title="Test Followup",
            customer_phone="+8888888888"
        )

        # Retrieve
        action = ActionDB.get_action(created["id"])
        assert action is not None
        assert action["id"] == created["id"]
        assert action["action_type"] == "FOLLOWUP_CALL"

    def test_update_action(self, setup_db):
        """Test updating an action"""
        # Create
        created = ActionDB.create_action(
            action_type="SEND_DOCUMENT",
            title="Test Document",
            priority="LOW"
        )

        # Update
        updated = ActionDB.update_action(
            created["id"],
            status="IN_PROGRESS",
            priority="HIGH",
            notes="Urgent update"
        )

        assert updated["status"] == "IN_PROGRESS"
        assert updated["priority"] == "HIGH"
        assert updated["notes"] == "Urgent update"

    def test_list_actions_with_filters(self, setup_db):
        """Test listing actions with filters"""
        # Create actions with different statuses
        ActionDB.create_action(
            action_type="SEND_EMAIL",
            title="Open Action",
            customer_phone="+1111111111"
        )

        created = ActionDB.create_action(
            action_type="SEND_EMAIL",
            title="Done Action",
            customer_phone="+2222222222"
        )
        ActionDB.update_action(created["id"], status="DONE")

        # List open actions
        result = ActionDB.list_actions(status="OPEN")
        assert result["total"] >= 1
        assert all(a["status"] == "OPEN" for a in result["items"])

    def test_action_call_linking(self, setup_db):
        """Test linking actions to calls"""
        # Create action
        action = ActionDB.create_action(
            action_type="FOLLOWUP_CALL",
            title="Test Link",
            call_sids=["test-call-link-001", "test-call-link-002"]
        )

        # Verify links
        assert "test-call-link-001" in action["call_sids"]
        assert "test-call-link-002" in action["call_sids"]

        # Add another link
        ActionDB.link_call_to_action(action["id"], "test-call-link-003")

        updated = ActionDB.get_action(action["id"])
        assert "test-call-link-003" in updated["call_sids"]


# ============================================================================
# ACTION MERGER TESTS
# ============================================================================

class TestActionMerger:
    """Tests for ActionMerger"""

    def test_merge_similar_actions(self, setup_db):
        """Test merging similar actions for same customer"""
        merger = ActionMerger()

        # Create first action
        action1 = ActionCreate(
            action_type=ActionType.SEND_EMAIL,
            title="Send info to customer",
            customer_phone="+5555555555",
            customer_name="Merge Test",
            call_sids=["merge-call-001"]
        )
        action_id1 = merger.find_and_merge(action1)

        # Create similar action (same customer, same type)
        action2 = ActionCreate(
            action_type=ActionType.SEND_EMAIL,
            title="Send more info",
            customer_phone="+5555555555",
            customer_name="Merge Test",
            call_sids=["merge-call-002"]
        )
        action_id2 = merger.find_and_merge(action2)

        # Should be same action (merged)
        assert action_id1 == action_id2

        # Verify both calls are linked
        action = ActionDB.get_action(action_id1)
        assert "merge-call-001" in action["call_sids"]
        assert "merge-call-002" in action["call_sids"]

    def test_no_merge_different_types(self, setup_db):
        """Test that different action types are not merged"""
        merger = ActionMerger()

        action1 = ActionCreate(
            action_type=ActionType.SEND_EMAIL,
            title="Email action",
            customer_phone="+6666666666"
        )
        action_id1 = merger.find_and_merge(action1)

        action2 = ActionCreate(
            action_type=ActionType.FOLLOWUP_CALL,
            title="Call action",
            customer_phone="+6666666666"
        )
        action_id2 = merger.find_and_merge(action2)

        # Should be different actions
        assert action_id1 != action_id2


# ============================================================================
# EXECUTION SERVICE TESTS
# ============================================================================

class TestExecutionService:
    """Tests for ExecutionService"""

    @pytest.mark.asyncio
    async def test_execute_email_action(self, setup_db, execution_service):
        """Test executing an email action"""
        # Create action
        action = ActionDB.create_action(
            action_type="SEND_EMAIL",
            title="Execute Test Email",
            customer_phone="+7777777777"
        )

        # Execute
        request = ExecuteActionRequest(
            idempotency_key="test-exec-001",
            payload={
                "to": "test@example.com",
                "subject": "Test Subject",
                "body": "Test body content"
            }
        )

        result = await execution_service.execute(action["id"], request)

        assert result.execution.status.value == "SUCCESS"
        assert result.action_status.value == "DONE"
        assert result.execution.is_duplicate == False

    @pytest.mark.asyncio
    async def test_idempotency(self, setup_db, execution_service):
        """Test that duplicate executions are prevented"""
        # Create action
        action = ActionDB.create_action(
            action_type="SEND_EMAIL",
            title="Idempotency Test",
            customer_phone="+8888888888"
        )

        request = ExecuteActionRequest(
            idempotency_key="idempotent-key-001",
            payload={
                "to": "test@example.com",
                "subject": "Test",
                "body": "Test"
            }
        )

        # First execution
        result1 = await execution_service.execute(action["id"], request)
        assert result1.execution.is_duplicate == False

        # Second execution with same idempotency key
        result2 = await execution_service.execute(action["id"], request)
        assert result2.execution.is_duplicate == True
        assert result2.execution.execution_id == result1.execution.execution_id

    @pytest.mark.asyncio
    async def test_execute_followup_call(self, setup_db, execution_service):
        """Test executing a follow-up call action"""
        action = ActionDB.create_action(
            action_type="FOLLOWUP_CALL",
            title="Schedule Followup",
            customer_phone="+9999999999"
        )

        request = ExecuteActionRequest(
            idempotency_key="test-followup-001",
            payload={
                "phone_number": "+9999999999",
                "scheduled_time": "2024-01-15T10:00:00Z",
                "script_id": "sales",
                "notes": "Customer interested"
            }
        )

        result = await execution_service.execute(action["id"], request)
        assert result.execution.status.value == "SUCCESS"


# ============================================================================
# ACTION SERVICE INTEGRATION TESTS
# ============================================================================

class TestActionService:
    """Integration tests for ActionService"""

    def test_process_call(self, setup_db, action_service):
        """Test processing a call to extract actions"""
        # Create a test call
        call_sid = "test-process-call-001"
        CallDB.create_call(
            call_sid=call_sid,
            call_type="outbound",
            customer_phone="+1234567890",
            customer_name="Process Test"
        )

        # Add messages
        CallDB.save_message(call_sid, "bot", "Hello, can I help you?")
        CallDB.save_message(call_sid, "customer", "Yes, please send me an email with details")
        CallDB.save_message(call_sid, "bot", "Sure, I'll send that right away")

        # End call
        CallDB.end_call(
            call_sid,
            outcome="interested",
            interested=True
        )

        # Process call
        action_ids = action_service.process_call(call_sid)

        assert len(action_ids) >= 1

        # Verify actions were created
        for action_id in action_ids:
            action = action_service.get_action(action_id)
            assert action is not None
            assert call_sid in action.call_sids

    def test_list_actions_today(self, setup_db, action_service):
        """Test listing today's actions"""
        # Create action today
        ActionDB.create_action(
            action_type="SEND_EMAIL",
            title="Today's Action",
            customer_phone="+1111111111"
        )

        # List today's actions
        params = ActionListParams(date="today")
        result = action_service.list_actions(params)

        assert result.total >= 1
        assert len(result.items) >= 1

    def test_get_action_stats(self, setup_db, action_service):
        """Test getting action statistics"""
        stats = action_service.get_stats()

        assert "total" in stats
        assert "by_status" in stats
        assert "by_type" in stats
        assert "by_priority" in stats
        assert "overdue" in stats


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
