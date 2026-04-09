# Backend API Requirements for Engine, Playbooks, and Sales Inbox

Your backend needs to implement these endpoints for the Engine Dashboard, Playbooks, and Sales Inbox features to work.

## 1. Engine Dashboard Endpoints

### GET /api/leads/engine/stats
Returns statistics about engine performance.

**Query Parameters:**
- `days` (optional, default: 7) - Number of days to analyze

**Response:**
```json
{
  "total_runs": 1250,
  "avg_execution_time_ms": 45,
  "decisions_by_type": {
    "call": 450,
    "sms": 320,
    "whatsapp": 280,
    "email": 150,
    "wait": 50
  },
  "leads_by_maturity": {
    "cold": 120,
    "warming": 85,
    "warm": 45,
    "hot": 25,
    "converted": 15
  }
}
```

### GET /api/leads/reports/funnel
Returns conversion funnel data.

**Query Parameters:**
- `days` (optional, default: 30) - Number of days to analyze

**Response:**
```json
[
  {
    "stage": "cold",
    "count": 500,
    "conversion_rate": 100.0
  },
  {
    "stage": "warming",
    "count": 350,
    "conversion_rate": 70.0
  },
  {
    "stage": "warm",
    "count": 150,
    "conversion_rate": 42.9
  },
  {
    "stage": "hot",
    "count": 50,
    "conversion_rate": 33.3
  },
  {
    "stage": "converted",
    "count": 25,
    "conversion_rate": 50.0
  }
]
```

### GET /api/leads/reports/sla-compliance
Returns SLA compliance metrics.

**Query Parameters:**
- `days` (optional, default: 30) - Number of days to analyze

**Response:**
```json
{
  "compliance_rate": 85.5,
  "within_sla": 342,
  "breached": 58,
  "total": 400
}
```

### GET /api/leads/sla/breached
Returns leads that have breached SLA.

**Query Parameters:**
- `limit` (optional, default: 10) - Maximum number of leads to return

**Response:**
```json
[
  {
    "id": "lead-123",
    "name": "John Doe",
    "phone": "+1234567890",
    "owner": "agent-1",
    "overdue_hours": 12
  }
]
```

### POST /api/leads/engine/process/{lead_id}
Process a lead and get AI recommendations.

**Response:**
```json
{
  "action": "call",
  "reason": "Lead has high engagement score and hasn't been contacted in 3 days",
  "confidence": 92,
  "channel": "phone",
  "policy_checks": [
    {
      "check": "Quiet hours",
      "passed": true,
      "reason": null
    },
    {
      "check": "Attempt limit",
      "passed": true,
      "reason": null
    },
    {
      "check": "DNC check",
      "passed": true,
      "reason": null
    }
  ]
}
```

### POST /api/leads/engine/execute/{lead_id}
Execute the recommended action for a lead.

**Response:**
```json
{
  "success": true
}
```

---

## 2. Playbooks Endpoints

### GET /api/leads/playbooks
Returns all playbooks.

**Response:**
```json
[
  {
    "id": "playbook-1",
    "name": "New Lead Nurture",
    "description": "Automated sequence for new leads",
    "priority": 5,
    "trigger_type": "auto",
    "trigger_conditions": {},
    "is_active": true,
    "steps": [
      {
        "id": "step-1",
        "order": 0,
        "action_type": "call",
        "channel": "phone",
        "template_id": null,
        "delay_minutes": 0
      },
      {
        "id": "step-2",
        "order": 1,
        "action_type": "sms",
        "channel": "sms",
        "template_id": "template-123",
        "delay_minutes": 60
      }
    ]
  }
]
```

### POST /api/leads/playbooks
Create a new playbook.

**Request Body:**
```json
{
  "name": "New Lead Nurture",
  "description": "Automated sequence for new leads",
  "priority": 5,
  "trigger_type": "auto",
  "trigger_conditions": {},
  "steps": [
    {
      "action_type": "call",
      "channel": "phone",
      "template_id": null,
      "delay_minutes": 0,
      "order": 0
    }
  ]
}
```

**Response:** Same as GET single playbook

### PATCH /api/leads/playbooks/{id}
Update a playbook.

**Request Body:** Partial playbook object

**Response:** Updated playbook object

### DELETE /api/leads/playbooks/{id}
Delete a playbook.

**Response:** 204 No Content

### POST /api/leads/playbooks/{playbook_id}/steps
Add a step to a playbook.

**Request Body:**
```json
{
  "action_type": "sms",
  "channel": "sms",
  "template_id": "template-123",
  "delay_minutes": 60,
  "order": 1
}
```

**Response:** Created step object

### POST /api/leads/{lead_id}/assign-playbook
Assign a playbook to a lead.

**Request Body:**
```json
{
  "playbook_id": "playbook-1"
}
```

**Response:** 200 OK

---

## 3. Sales Inbox (Handoffs) Endpoints

### GET /api/leads/handoffs/stats
Returns handoff statistics.

**Response:**
```json
{
  "pending_count": 12,
  "overdue_count": 3,
  "accepted_today": 8,
  "avg_response_time_minutes": 45,
  "priority_breakdown": {
    "urgent": 2,
    "high": 5,
    "medium": 3,
    "low": 2
  }
}
```

### GET /api/leads/handoffs/inbox
Returns handoffs for the inbox.

**Query Parameters:**
- `status` (optional) - Filter by status: "pending", "accepted", "rejected"

**Response:**
```json
[
  {
    "id": "handoff-1",
    "lead_id": "lead-123",
    "lead_name": "John Doe",
    "company": "Acme Corp",
    "to_user_id": "user-1",
    "priority": "high",
    "reason": "Lead is hot and ready to close",
    "notes": "Has budget approved, needs pricing quote",
    "status": "pending",
    "sla_deadline": "2025-01-03T10:00:00Z",
    "created_at": "2025-01-02T14:00:00Z",
    "accepted_at": null,
    "rejected_at": null,
    "rejected_reason": null
  }
]
```

### POST /api/leads/handoffs
Create a new handoff.

**Request Body:**
```json
{
  "lead_id": "lead-123",
  "to_user_id": "user-1",
  "priority": "high",
  "reason": "Lead is hot and ready to close",
  "notes": "Has budget approved"
}
```

**Response:** Created handoff object

### POST /api/leads/handoffs/{id}/accept
Accept a handoff.

**Response:** 200 OK

### POST /api/leads/handoffs/{id}/reject
Reject a handoff.

**Request Body:**
```json
{
  "reason": "Lead doesn't meet qualification criteria"
}
```

**Response:** 200 OK

---

## Summary

The frontend is calling these endpoints and currently receiving HTML error pages instead of JSON. Once you implement these endpoints with the exact response formats shown above, all three pages (Engine Dashboard, Playbooks, and Sales Inbox) will work automatically.

All endpoints require authentication via Bearer token in the Authorization header.
