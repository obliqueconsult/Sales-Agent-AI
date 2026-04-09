# Backend API Requirements for Voxa Frontend

## Critical Issue: Route Ordering

**IMPORTANT:** FastAPI route order matters! Define specific routes BEFORE dynamic routes.

### Current Problem:
```python
# ❌ WRONG ORDER - Dynamic route catches everything
@app.get("/api/leads/{lead_id}")
async def get_lead(lead_id: UUID):
    pass

@app.get("/api/leads/playbooks")  # This will never be reached!
async def get_playbooks():
    pass
```

### Correct Order:
```python
# ✅ CORRECT ORDER - Specific routes first
@app.get("/api/leads/engine/stats")
async def get_engine_stats():
    pass

@app.get("/api/leads/playbooks")
async def get_playbooks():
    pass

@app.get("/api/leads/inbox")
async def get_inbox():
    pass

# Dynamic route LAST
@app.get("/api/leads/{lead_id}")
async def get_lead(lead_id: UUID):
    pass
```

---

## API Response Format Standards

**All paginated endpoints use this consistent format:**

```json
{
  "success": true,
  "items": [...],      // Array of data
  "total": 150,        // Total count
  "limit": 50,         // Items per page
  "offset": 0          // Starting position
}
```

**Non-paginated collections use specific field names:**
- Routing rules: `{ "success": true, "rules": [...] }`
- SLA configs: `{ "success": true, "configs": [...] }`
- Quiet hours: `{ "success": true, "configs": [...] }`
- Attempt limits: `{ "success": true, "limits": [...] }`

---

## Required API Endpoints

### 1. ✅ Leads List (Already Working)
**Endpoint:** `GET /api/leads`

**Query Parameters:**
- `offset` (int): Starting position (default: 0)
- `limit` (int): Number of results (default: 50)
- `status` (optional): Filter by status
- `source` (optional): Filter by source
- `search` (optional): Search query

**Response Format:**
```json
{
  "items": [
    {
      "id": 1,
      "full_name": "John Doe",
      "email": "john@example.com",
      "phone": "+1234567890",
      "whatsapp_enabled": true,
      "company": "Acme Corp",
      "title": "CEO",
      "status": "qualified",
      "source": "website",
      "score": 85,
      "tags": ["enterprise"],
      "owner_id": "agent-1",
      "created_at": "2025-01-15T10:00:00Z",
      "updated_at": "2025-01-20T14:30:00Z",
      "last_contacted_at": "2025-01-20T14:30:00Z",
      "next_follow_up": "2025-01-25T10:00:00Z"
    }
  ],
  "total": 150
}
```

---

### 2. ✅ Lead Details (Already Working)
**Endpoint:** `GET /api/leads/{lead_id}`

**Response Format:**
```json
{
  "success": true,
  "lead": {
    "id": 1,
    "full_name": "John Doe",
    "email": "john@example.com",
    "phone": "+1234567890",
    "whatsapp_enabled": true,
    "company": "Acme Corp",
    "title": "CEO",
    "status": "qualified",
    "source": "website",
    "score": 85,
    "tags": ["enterprise"],
    "notes": "Interested in enterprise plan",
    "timeline": "Q1 2025",
    "decision_maker": "Yes",
    "budget": "$50,000",
    "owner_id": "agent-1",
    "created_at": "2025-01-15T10:00:00Z",
    "updated_at": "2025-01-20T14:30:00Z"
  }
}
```

---

### 3. ✅ Engine Stats (Already Working)
**Endpoint:** `GET /api/leads/engine/stats`

**Query Parameters:**
- `period_days` (optional): Number of days to look back (default: 7)

**Response Format:**
```json
{
  "success": true,
  "period_days": 7,
  "total_runs": 1247,
  "hot_leads_count": 34,
  "sla_compliance": 87.5,
  "avg_execution_time_ms": 142,
  "decisions_by_action": {
    "call": 456,
    "sms": 289,
    "whatsapp": 312,
    "email": 190
  },
  "maturity_stages": {
    "cold": 145,
    "warming": 234,
    "warm": 189,
    "hot": 34,
    "converted": 78
  },
  "conversion_funnel": [
    {"stage": "cold", "count": 145, "rate": 0},
    {"stage": "warming", "count": 234, "rate": 61.7},
    {"stage": "warm", "count": 189, "rate": 80.8},
    {"stage": "hot", "count": 34, "rate": 18.0},
    {"stage": "converted", "count": 78, "rate": 229.4}
  ],
  "breached_slas": [
    {
      "lead_id": "1",
      "name": "Acme Corp - John Doe",
      "owner": "agent-1",
      "breach_time": "2h 15m",
      "severity": "high"
    }
  ]
}
```

---

### 4. ❌ Playbooks (NOT IMPLEMENTED - Required)
**Endpoint:** `GET /api/leads/playbooks`

**Note:** This route MUST be defined BEFORE `/api/leads/{lead_id}` in your FastAPI app.

**Response Format:**
```json
{
  "success": true,
  "items": [
    {
      "id": "1",
      "name": "Cold Lead Outreach",
      "description": "Initial contact sequence for cold leads",
      "status": "active",
      "trigger": "New lead with score < 30",
      "steps": 5,
      "success_rate": 23.5,
      "total_runs": 342,
      "last_modified": "2025-01-15T10:00:00Z",
      "created_by": "agent-1"
    }
  ],
  "total": 10,
  "limit": 50,
  "offset": 0
}
```

---

### 5. ❌ Sales Inbox (Partially Working - Needs Complete Response)
**Endpoint:** `GET /api/leads/inbox`

**Query Parameters:**
- `limit` (int): Number of results (default: 50)
- `offset` (int): Starting position (default: 0)
- `status` (optional): Filter by status
- `priority` (optional): Filter by priority

**Response Format:**
```json
{
  "success": true,
  "stats": {
    "total_messages": 156,
    "unread_count": 23,
    "priority_breakdown": {
      "urgent": 5,
      "high": 12,
      "medium": 18,
      "low": 121
    }
  },
  "items": [
    {
      "id": "1",
      "lead_id": 42,
      "lead_name": "John Doe",
      "company": "Acme Corp",
      "message": "Interested in your product",
      "channel": "whatsapp",
      "priority": "high",
      "status": "unread",
      "timestamp": "2025-01-20T14:30:00Z",
      "requires_action": true
    }
  ],
  "total": 156,
  "limit": 50,
  "offset": 0
}
```

**IMPORTANT:** The `priority_breakdown` field is required. Frontend currently crashes without it.

---

### 6. ❌ Assets (NOT IMPLEMENTED - Required)
**Endpoint:** `GET /api/leads/assets`

**Query Parameters:**
- `limit` (int): Number of results (default: 50)
- `offset` (int): Starting position (default: 0)
- `asset_type` (optional): Filter by type
- `channel` (optional): Filter by channel
- `language` (optional): Filter by language
- `search` (optional): Search query
- `is_active` (boolean): Filter by active status

**Response Format:**
```json
{
  "success": true,
  "items": [
    {
      "id": "1",
      "name": "Product Demo Video",
      "asset_type": "video",
      "channel": "email",
      "language": "en",
      "url": "https://example.com/demo.mp4",
      "size_mb": 45.2,
      "usage_count": 234,
      "is_active": true,
      "last_used": "2025-01-20T14:30:00Z",
      "created_at": "2025-01-15T10:00:00Z"
    }
  ],
  "total": 42,
  "limit": 50,
  "offset": 0
}
```

---

### 7. ❌ Routing Rules (NOT IMPLEMENTED - Required)
**Endpoint:** `GET /api/leads/routing-rules`

**Response Format:**
```json
{
  "success": true,
  "rules": [
    {
      "id": "1",
      "name": "Enterprise Leads to Sarah",
      "description": "Route enterprise leads to senior sales rep",
      "priority": 1,
      "conditions": {
        "score": {"min": 80},
        "tags": ["enterprise"]
      },
      "action": {
        "type": "assign",
        "user_id": "agent-2"
      },
      "is_active": true,
      "created_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

---

### 8. ❌ SLA Configs (NOT IMPLEMENTED - Required)
**Endpoint:** `GET /api/leads/sla-configs`

**Response Format:**
```json
{
  "success": true,
  "configs": [
    {
      "id": "1",
      "name": "Hot Lead Response Time",
      "description": "Respond to hot leads within 5 minutes",
      "lead_status": "hot",
      "response_time_minutes": 5,
      "escalation_enabled": true,
      "escalation_after_minutes": 10,
      "is_active": true,
      "created_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

---

### 9. ❌ Quiet Hours (NOT IMPLEMENTED - Required)
**Endpoint:** `GET /api/leads/policies/quiet-hours`

**Response Format:**
```json
{
  "success": true,
  "configs": [
    {
      "id": "1",
      "name": "Evening Quiet Hours",
      "country": "US",
      "timezone": "America/New_York",
      "start_time": "22:00:00",
      "end_time": "08:00:00",
      "days_of_week": [0, 1, 2, 3, 4, 5, 6],
      "is_active": true,
      "created_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

---

### 10. ❌ Attempt Limits (NOT IMPLEMENTED - Required)
**Endpoint:** `GET /api/leads/policies/attempt-limits`

**Response Format:**
```json
{
  "success": true,
  "limits": [
    {
      "id": "1",
      "channel": "call",
      "max_attempts_per_day": 3,
      "max_attempts_total": 10,
      "cooldown_minutes": 60,
      "created_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

---

## Authentication

All endpoints require Bearer token authentication:

```
Authorization: Bearer {JWT_TOKEN}
```

The token is obtained from the `/api/auth/login` endpoint (already implemented).

---

## Error Responses

All errors should return proper JSON, not HTML:

```json
{
  "detail": "Error message here"
}
```

**Common Status Codes:**
- `200` - Success
- `404` - Resource not found
- `422` - Validation error
- `401` - Unauthorized
- `500` - Internal server error

---

## Testing Your API

Use this curl command to test each endpoint:

```bash
# Get your token first
curl -X POST "https://your-ngrok-url.ngrok-free.dev/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"admin123!"}'

# Then test endpoints
curl -X GET "https://your-ngrok-url.ngrok-free.dev/api/leads/playbooks" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -H "ngrok-skip-browser-warning: true"
```

---

## Summary of What Needs to be Done

1. **URGENT:** Reorder routes - put specific routes BEFORE `/api/leads/{lead_id}`
2. Implement `/api/leads/playbooks` with `items` field (not `playbooks`)
3. Fix `/api/leads/inbox` to include `priority_breakdown` in stats and use `items` field
4. Implement `/api/leads/assets` with `items` field (not `assets`)
5. Implement `/api/leads/routing-rules` with `rules` field
6. Implement `/api/leads/sla-configs` with `configs` field
7. Implement `/api/leads/policies/quiet-hours` with `configs` field
8. Implement `/api/leads/policies/attempt-limits` with `limits` field

**Note:** All paginated endpoints use `limit` and `offset` (not `page`/`per_page`).

The frontend is already fully built and tested with proper fallbacks to mock data. Once these endpoints are implemented with the exact response formats above, everything will work automatically.
