# Backend Implementation Guide for Voxa Frontend

## Status Overview

### ✅ Working Endpoints
- `POST /api/auth/login` - Authentication working perfectly
- `GET /api/leads` - Leads list with pagination (offset/limit)
- `GET /api/leads/{lead_id}` - Lead details
- `GET /api/leads/engine/stats` - Engine dashboard statistics
- `GET /api/leads/playbooks` - Playbooks list
- `GET /api/leads/assets` - Assets list
- `POST /api/leads/playbooks` - Create playbook
- `PATCH /api/leads/playbooks/{playbook_id}` - Update playbook
- `POST /api/leads/assets` - Create asset

### ❌ Missing Optional Endpoints

These endpoints are optional - the frontend has mock data fallbacks. Implementing them will enhance the user experience:

## 1. Assets Statistics Endpoint (Optional)

**Currently returning 404 - Frontend gracefully falls back to defaults**

```
GET /api/leads/assets/stats
Authorization: Bearer {token}
```

**Expected Response:**
```json
{
  "success": true,
  "total_assets": 25,
  "by_type": {
    "template": 10,
    "script": 8,
    "recording": 7
  },
  "by_channel": {
    "call": 15,
    "sms": 5,
    "email": 5,
    "whatsapp": 3
  }
}
```

## 2. Sales Inbox Endpoint (Optional)

```
GET /api/leads/inbox
Authorization: Bearer {token}
Query params: ?priority=all&status=all&limit=50&offset=0
```

**Expected Response:**
```json
{
  "success": true,
  "items": [
    {
      "id": "uuid",
      "lead_id": "uuid",
      "lead_name": "John Doe - Acme Corp",
      "priority": "urgent",
      "action_type": "call",
      "due_date": "2025-01-15T14:30:00Z",
      "status": "pending",
      "assigned_to": "agent-1",
      "context": "Follow up on pricing discussion"
    }
  ],
  "total": 45,
  "limit": 50,
  "offset": 0
}
```

**Also needed:**
```
GET /api/leads/inbox/stats
```

**Expected Response:**
```json
{
  "success": true,
  "total_tasks": 45,
  "overdue": 8,
  "due_today": 12,
  "priority_breakdown": {
    "urgent": 8,
    "high": 15,
    "medium": 12,
    "low": 10
  }
}
```

## 3. Policies Endpoints (Optional)

### Routing Rules
```
GET /api/leads/routing-rules
Authorization: Bearer {token}
```

**Expected Response:**
```json
{
  "success": true,
  "rules": [
    {
      "id": "uuid",
      "name": "High Value Leads",
      "priority": 1,
      "conditions": {
        "score": {"min": 80},
        "source": ["website", "referral"]
      },
      "action": {
        "assign_to": "senior-team",
        "notify": true
      },
      "is_active": true
    }
  ]
}
```

### SLA Configurations
```
GET /api/leads/sla-configs
Authorization: Bearer {token}
```

**Expected Response:**
```json
{
  "success": true,
  "configs": [
    {
      "id": "uuid",
      "name": "Hot Lead Response",
      "trigger": "on_stage_change",
      "stage": "hot",
      "response_time_hours": 1,
      "escalation_hours": 2,
      "is_active": true
    }
  ]
}
```

### Rate Limits
```
GET /api/leads/rate-limits
Authorization: Bearer {token}
```

**Expected Response:**
```json
{
  "success": true,
  "limits": [
    {
      "id": "uuid",
      "channel": "call",
      "max_per_hour": 5,
      "max_per_day": 20,
      "is_active": true
    }
  ]
}
```

## Important Notes

### Response Format Consistency

All paginated endpoints use this format:
```json
{
  "success": true,
  "items": [...],
  "total": 100,
  "limit": 50,
  "offset": 0
}
```

NOT this format:
```json
{
  "items": [...],
  "page": 1,
  "per_page": 50,
  "total_pages": 2
}
```

### Validation Rules

**Playbooks:**
- `trigger_type` must be one of: 'on_create', 'on_stage_change', 'on_score_threshold', 'on_tag', 'on_source', 'manual', 'scheduled'
- `steps[].step_order` must be >= 1 (starts at 1, not 0)
- `steps[].action_type` must be one of: 'call', 'sms', 'email', 'whatsapp', 'wait', 'tag', 'score_update'

**Assets:**
- `asset_type` must be one of: 'template', 'script', 'recording'
- `channel` must be one of: 'call', 'sms', 'email', 'whatsapp'

### Route Ordering

**CRITICAL:** In FastAPI, specific routes must be defined BEFORE dynamic routes:

```python
# ✅ CORRECT ORDER
@app.get("/api/leads/playbooks")
async def get_playbooks():
    pass

@app.get("/api/leads/engine/stats")
async def get_engine_stats():
    pass

@app.get("/api/leads/{lead_id}")  # Dynamic route LAST
async def get_lead(lead_id: UUID):
    pass
```

If you define routes in the wrong order, requests to `/api/leads/playbooks` will be caught by the `{lead_id}` route and return "string_pattern_mismatch" errors.

## Frontend Status

The frontend is production-ready and handles all missing endpoints gracefully:
- Shows mock data when endpoints are unavailable
- Displays clear messages indicating when real data isn't available
- All core functionality (leads list, lead details, engine dashboard) works perfectly
- Optional features (inbox, policies, asset stats) have fallback UI

Implementing the missing endpoints will enhance the user experience but is not required for the app to function.
