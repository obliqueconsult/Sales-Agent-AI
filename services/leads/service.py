# services/leads/service.py
"""
Lead Management Module - Business Logic Service Layer

Handles all business logic for lead operations including:
- CRUD operations with validation
- Status transitions
- Owner assignment
- Merge operations
- Activity tracking
"""

import logging
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple

from .models import (
    LeadCreate, LeadUpdate, LeadListParams, LeadResponse, LeadListResponse,
    LeadStatus, LeadSource, LeadActivityType, ImportStrategy,
    normalize_phone, normalize_email
)
from .repository import LeadDB

logger = logging.getLogger(__name__)


class LeadService:
    """Business logic service for lead operations"""

    def __init__(self):
        self.db = LeadDB

    # ========================================================================
    # LEAD CRUD
    # ========================================================================

    def create_lead(
        self,
        data: LeadCreate,
        created_by: Optional[int] = None,
        skip_dedup: bool = False,
        default_country: str = "US"
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """
        Create a new lead with dedup check.
        Returns (lead, message) tuple.
        """
        # Check for duplicate
        if not skip_dedup:
            existing = self.db.find_duplicate(
                phone=data.phone,
                email=data.email,
                default_country=default_country
            )
            if existing:
                return None, f"Duplicate lead found with ID {existing['id']}"

        # Create lead
        lead = self.db.create_lead(
            phone=data.phone,
            full_name=data.full_name,
            whatsapp_enabled=data.whatsapp_enabled,
            email=data.email,
            company=data.company,
            city=data.city,
            country=data.country,
            source=data.source.value if isinstance(data.source, LeadSource) else data.source,
            campaign=data.campaign,
            tags=data.tags,
            notes=data.notes,
            use_case=data.use_case,
            timeline=data.timeline.value if hasattr(data.timeline, 'value') else data.timeline,
            budget_range=data.budget_range,
            decision_maker=data.decision_maker.value if hasattr(data.decision_maker, 'value') else data.decision_maker,
            score=data.score,
            owner_id=data.owner_id,
            created_by=created_by,
            default_country=default_country
        )

        if lead:
            # Log activity
            self.db.add_activity(
                lead_id=lead['id'],
                activity_type=LeadActivityType.CREATED.value,
                payload={"source": data.source.value if isinstance(data.source, LeadSource) else data.source},
                created_by=created_by
            )
            return lead, "Lead created successfully"

        return None, "Failed to create lead"

    def get_lead(self, lead_id: str) -> Optional[Dict[str, Any]]:
        """Get lead by ID"""
        return self.db.get_lead(lead_id)

    def update_lead(
        self,
        lead_id: str,
        data: LeadUpdate,
        updated_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update lead fields"""
        lead = self.db.get_lead(lead_id)
        if not lead:
            return None, "Lead not found"

        # Check DNC protection
        if lead['status'] == LeadStatus.DNC.value:
            return None, "Cannot update DNC lead"

        updates = {}
        for field, value in data.dict(exclude_unset=True).items():
            if value is not None:
                if hasattr(value, 'value'):
                    updates[field] = value.value
                else:
                    updates[field] = value

        if not updates:
            return lead, "No changes to apply"

        updated_lead = self.db.update_lead(lead_id, updated_by=updated_by, **updates)

        if updated_lead:
            # Log activity
            self.db.add_activity(
                lead_id=lead_id,
                activity_type=LeadActivityType.UPDATED.value,
                payload={"fields": list(updates.keys())},
                created_by=updated_by
            )
            return updated_lead, "Lead updated successfully"

        return None, "Failed to update lead"

    def delete_lead(self, lead_id: str) -> Tuple[bool, str]:
        """Delete a lead"""
        lead = self.db.get_lead(lead_id)
        if not lead:
            return False, "Lead not found"

        if self.db.delete_lead(lead_id):
            return True, "Lead deleted successfully"
        return False, "Failed to delete lead"

    def list_leads(self, params: LeadListParams) -> Dict[str, Any]:
        """List leads with filters"""
        return self.db.list_leads(
            q=params.q,
            status=params.status.value if params.status else None,
            source=params.source.value if params.source else None,
            owner_id=params.owner_id,
            tags=params.tags,
            created_from=params.created_from,
            created_to=params.created_to,
            last_contacted_from=params.last_contacted_from,
            last_contacted_to=params.last_contacted_to,
            score_min=params.score_min,
            score_max=params.score_max,
            sort_by=params.sort_by,
            sort_order=params.sort_order,
            limit=params.limit,
            offset=params.offset
        )

    # ========================================================================
    # STATUS MANAGEMENT
    # ========================================================================

    def update_status(
        self,
        lead_id: str,
        status: LeadStatus,
        stage_reason: Optional[str] = None,
        updated_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Update lead status with validation"""
        lead = self.db.get_lead(lead_id)
        if not lead:
            return None, "Lead not found"

        old_status = lead['status']

        # Validate status transition
        if old_status == LeadStatus.DNC.value and status != LeadStatus.DNC:
            return None, "Cannot change status of DNC lead without admin override"

        # Update
        updates = {"status": status.value}
        if stage_reason:
            updates["stage_reason"] = stage_reason

        # Set last_contacted_at for certain statuses
        if status in [LeadStatus.CONTACTED, LeadStatus.IN_PROGRESS]:
            updates["last_contacted_at"] = datetime.utcnow().isoformat()

        updated_lead = self.db.update_lead(lead_id, **updates)

        if updated_lead:
            # Log activity
            self.db.add_activity(
                lead_id=lead_id,
                activity_type=LeadActivityType.STATUS_CHANGED.value,
                payload={
                    "old_status": old_status,
                    "new_status": status.value,
                    "reason": stage_reason
                },
                created_by=updated_by
            )

            # Special handling for DNC
            if status == LeadStatus.DNC:
                self.db.add_activity(
                    lead_id=lead_id,
                    activity_type=LeadActivityType.DNC_SET.value,
                    payload={"reason": stage_reason},
                    created_by=updated_by
                )

            return updated_lead, f"Status changed from {old_status} to {status.value}"

        return None, "Failed to update status"

    # ========================================================================
    # OWNER MANAGEMENT
    # ========================================================================

    def assign_owner(
        self,
        lead_id: str,
        owner_id: int,
        assigned_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Assign lead to an owner"""
        lead = self.db.get_lead(lead_id)
        if not lead:
            return None, "Lead not found"

        old_owner = lead.get('owner_id')
        updated_lead = self.db.update_lead(lead_id, owner_id=owner_id)

        if updated_lead:
            self.db.add_activity(
                lead_id=lead_id,
                activity_type=LeadActivityType.OWNER_CHANGED.value,
                payload={
                    "old_owner_id": old_owner,
                    "new_owner_id": owner_id
                },
                created_by=assigned_by
            )
            return updated_lead, "Owner assigned successfully"

        return None, "Failed to assign owner"

    # ========================================================================
    # FOLLOWUP MANAGEMENT
    # ========================================================================

    def set_followup(
        self,
        lead_id: str,
        next_followup_at: str,
        set_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Set next followup date"""
        lead = self.db.get_lead(lead_id)
        if not lead:
            return None, "Lead not found"

        if lead['status'] == LeadStatus.DNC.value:
            return None, "Cannot set followup for DNC lead"

        updated_lead = self.db.update_lead(lead_id, next_followup_at=next_followup_at)

        if updated_lead:
            self.db.add_activity(
                lead_id=lead_id,
                activity_type=LeadActivityType.FOLLOWUP_SET.value,
                payload={"next_followup_at": next_followup_at},
                created_by=set_by
            )
            return updated_lead, "Followup set successfully"

        return None, "Failed to set followup"

    # ========================================================================
    # NOTES
    # ========================================================================

    def add_note(
        self,
        lead_id: str,
        note: str,
        added_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Add a note to lead"""
        lead = self.db.get_lead(lead_id)
        if not lead:
            return None, "Lead not found"

        # Append note to existing notes
        existing_notes = lead.get('notes') or ""
        timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
        new_notes = f"{existing_notes}\n\n[{timestamp}] {note}".strip()

        updated_lead = self.db.update_lead(lead_id, notes=new_notes)

        if updated_lead:
            self.db.add_activity(
                lead_id=lead_id,
                activity_type=LeadActivityType.NOTE_ADDED.value,
                payload={"note": note[:200]},  # Truncate for activity log
                created_by=added_by
            )
            return updated_lead, "Note added successfully"

        return None, "Failed to add note"

    # ========================================================================
    # MERGE
    # ========================================================================

    def merge_leads(
        self,
        source_lead_id: str,
        target_lead_id: str,
        strategy: ImportStrategy,
        merged_by: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """
        Merge source lead into target lead.
        Source lead will be deleted after merge.
        """
        source = self.db.get_lead(source_lead_id)
        target = self.db.get_lead(target_lead_id)

        if not source:
            return None, "Source lead not found"
        if not target:
            return None, "Target lead not found"
        if source_lead_id == target_lead_id:
            return None, "Cannot merge lead with itself"

        # Build updates based on strategy
        updates = {}

        if strategy == ImportStrategy.UPDATE:
            # Update target with non-empty source fields
            for field in ['full_name', 'email', 'company', 'city', 'country',
                          'campaign', 'use_case', 'budget_range']:
                if source.get(field) and not target.get(field):
                    updates[field] = source[field]

        elif strategy == ImportStrategy.MERGE:
            # Merge tags
            source_tags = source.get('tags', []) or []
            target_tags = target.get('tags', []) or []
            merged_tags = list(set(target_tags + source_tags))
            if merged_tags != target_tags:
                updates['tags'] = merged_tags

            # Merge notes
            if source.get('notes'):
                existing = target.get('notes') or ""
                merged_notes = f"{existing}\n\n[Merged from {source_lead_id}]\n{source['notes']}".strip()
                updates['notes'] = merged_notes

            # Take higher score
            if source.get('score') and (not target.get('score') or source['score'] > target['score']):
                updates['score'] = source['score']

        # Apply updates
        if updates:
            self.db.update_lead(target_lead_id, **updates)

        # Log activity on target
        self.db.add_activity(
            lead_id=target_lead_id,
            activity_type=LeadActivityType.MERGED.value,
            payload={
                "merged_from": source_lead_id,
                "strategy": strategy.value,
                "fields_updated": list(updates.keys())
            },
            created_by=merged_by
        )

        # Delete source lead
        self.db.delete_lead(source_lead_id)

        return self.db.get_lead(target_lead_id), f"Merged lead {source_lead_id} into {target_lead_id}"

    # ========================================================================
    # ACTIVITIES
    # ========================================================================

    def get_activities(
        self,
        lead_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get lead activities"""
        return self.db.get_activities(lead_id, limit, offset)

    # ========================================================================
    # REPORTS
    # ========================================================================

    def get_summary_report(self) -> Dict[str, Any]:
        """Get lead summary report"""
        return self.db.get_summary_report()

    def get_trend_report(self, days: int = 30, bucket: str = "daily") -> Dict[str, Any]:
        """Get lead trend report"""
        trends = self.db.get_trend_report(days, bucket)
        return {
            "period": bucket,
            "data": trends
        }


# Singleton instance
_lead_service: Optional[LeadService] = None


def get_lead_service() -> LeadService:
    """Get lead service singleton"""
    global _lead_service
    if _lead_service is None:
        _lead_service = LeadService()
    return _lead_service
