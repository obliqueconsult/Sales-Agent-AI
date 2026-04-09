# Voxa Frontend API Requirements

This document describes all API endpoints that the frontend expects from the backend.

## Base Configuration

- **Base URL**: The frontend uses `process.env.NEXT_PUBLIC_BACKEND_URL` or falls back to `http://localhost:8000`
- **Authentication**: JWT token sent in `Authorization: Bearer {token}` header
- **Headers Required**:
  - `Content-Type: application/json`
  - `ngrok-skip-browser-warning: true` (for ngrok deployments)

## Authentication Endpoints

### POST /api/auth/login
Login user and return JWT token.

**Request Body**:
```json
{
  "email": "user@example.com",
  "password": "password123"
}
```

**Response** (200 OK):
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "user": {
    "id": "user-123",
    "email": "user@example.com",
    "full_name": "John Doe",
    "role": "admin"
  }
}
```

### POST /api/auth/refresh
Refresh expired JWT token.

**Request Body**:
```json
{
  "refresh_token": "refresh_token_here"
}
```

**Response** (200 OK):
```json
{
  "access_token": "new_jwt_token_here",
  "token_type": "bearer"
}
```

### GET /api/auth/me
Get current authenticated user details.

**Response** (200 OK):
```json
{
  "id": "user-123",
  "email": "user@example.com",
  "full_name": "John Doe",
  "role": "admin",
  "avatar_url": "https://example.com/avatar.jpg"
}
```

## Leads Endpoints

### GET /api/leads
Get paginated list of leads with optional filters.

**Query Parameters**:
- `page` (optional): Page number (default: 1)
- `per_page` (optional): Items per page (default: 50)
- `status` (optional): Filter by status (new/contacted/qualified/unqualified/converted)
- `source` (optional): Filter by source (website/referral/cold_call/social_media/event)
- `owner_id` (optional): Filter by owner
- `search` (optional): Search in name, email, phone, company

**Response** (200 OK):
```json
{
  "leads": [
    {
      "id": 1,
      "full_name": "Sarah Johnson",
      "email": "sarah@techcorp.com",
      "phone": "+1234567890",
      "whatsapp_enabled": true,
      "company": "TechCorp",
      "title": "CTO",
      "status": "qualified",
      "source": "website",
      "score": 85,
      "tags": ["enterprise", "tech"],
      "notes": "Interested in enterprise plan",
      "owner_id": "agent-1",
      "created_at": "2025-01-15T10:00:00Z",
      "updated_at": "2025-01-20T14:30:00Z",
      "last_contacted_at": "2025-01-20T14:30:00Z",
      "next_follow_up": "2025-01-25T10:00:00Z"
    }
  ],
  "total": 150,
  "page": 1,
  "per_page": 50,
  "total_pages": 3
}
```

### GET /api/leads/{id}
Get single lead details with activities.

**Response** (200 OK):
```json
{
  "id": 1,
  "full_name": "Sarah Johnson",
  "email": "sarah@techcorp.com",
  "phone": "+1234567890",
  "whatsapp_enabled": true,
  "company": "TechCorp",
  "title": "CTO",
  "status": "qualified",
  "source": "website",
  "score": 85,
  "tags": ["enterprise", "tech"],
  "notes": "Interested in enterprise plan",
  "owner_id": "agent-1",
  "created_at": "2025-01-15T10:00:00Z",
  "updated_at": "2025-01-20T14:30:00Z",
  "last_contacted_at": "2025-01-20T14:30:00Z",
  "next_follow_up": "2025-01-25T10:00:00Z",
  "address": "123 Tech Street",
  "city": "San Francisco",
  "state": "CA",
  "country": "USA",
  "timezone": "America/Los_Angeles",
  "budget": "$50k-100k",
  "timeline": "Q1 2025",
  "pain_points": "Need to scale infrastructure",
  "decision_maker": true,
  "activities": [
    {
      "id": 1,
      "type": "call",
      "description": "Initial discovery call - 45 minutes",
      "created_at": "2025-01-20T14:30:00Z",
      "created_by": "agent-1"
    },
    {
      "id": 2,
      "type": "email",
      "description": "Sent proposal document",
      "created_at": "2025-01-19T10:00:00Z",
      "created_by": "agent-1"
    }
  ]
}
```

**Error Response** (404 Not Found):
```json
{
  "detail": "Lead not found"
}
```

### POST /api/leads
Create new lead.

**Request Body**:
```json
{
  "full_name": "Jane Doe",
  "email": "jane@example.com",
  "phone": "+1987654321",
  "company": "Example Corp",
  "title": "CEO",
  "source": "website",
  "tags": ["urgent"]
}
```

**Response** (201 Created):
```json
{
  "id": 2,
  "full_name": "Jane Doe",
  "email": "jane@example.com",
  "phone": "+1987654321",
  "company": "Example Corp",
  "title": "CEO",
  "status": "new",
  "source": "website",
  "score": 0,
  "tags": ["urgent"],
  "created_at": "2025-01-22T15:00:00Z"
}
```

### PUT /api/leads/{id}
Update existing lead.

**Request Body** (partial update supported):
```json
{
  "status": "qualified",
  "score": 90,
  "notes": "Very interested, follow up next week"
}
```

**Response** (200 OK):
```json
{
  "id": 1,
  "full_name": "Sarah Johnson",
  "status": "qualified",
  "score": 90,
  "notes": "Very interested, follow up next week",
  "updated_at": "2025-01-22T16:00:00Z"
}
```

### DELETE /api/leads/{id}
Delete a lead.

**Response** (204 No Content)

## Auto-Calling Campaign Endpoints

### GET /api/leads/campaigns
Get list of auto-calling campaigns.

**Response** (200 OK):
```json
{
  "campaigns": [
    {
      "id": 1,
      "name": "Q1 Outreach",
      "status": "active",
      "total_leads": 100,
      "pending": 45,
      "called": 40,
      "successful": 30,
      "failed": 10,
      "schedule": {
        "start_time": "09:00",
        "end_time": "17:00",
        "days_of_week": [1, 2, 3, 4, 5],
        "timezone": "America/Los_Angeles"
      },
      "max_retries": 3,
      "retry_delay": 3600,
      "filters": {
        "status": ["new", "contacted"],
        "score_min": 50
      },
      "created_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

### POST /api/leads/campaigns
Create new campaign.

**Request Body**:
```json
{
  "name": "New Campaign",
  "schedule": {
    "start_time": "09:00",
    "end_time": "17:00",
    "days_of_week": [1, 2, 3, 4, 5]
  },
  "filters": {
    "status": ["new"]
  }
}
```

**Response** (201 Created): Same as campaign object above

## Engine Endpoints

### GET /api/leads/engine/stats
Get engine dashboard statistics.

**Response** (200 OK):
```json
{
  "total_runs": 1250,
  "avg_execution_time_ms": 145,
  "hot_leads_count": 23,
  "sla_compliance": 94.5,
  "decisions_by_action": {
    "call": 450,
    "sms": 320,
    "whatsapp": 180,
    "email": 220,
    "handoff": 50,
    "wait": 30
  },
  "maturity_stages": {
    "unqualified": 100,
    "nurturing": 200,
    "qualified": 150,
    "converted": 50
  },
  "conversion_funnel": [
    { "stage": "New", "count": 500, "conversion_rate": 100 },
    { "stage": "Contacted", "count": 350, "conversion_rate": 70 },
    { "stage": "Qualified", "count": 150, "conversion_rate": 43 },
    { "stage": "Converted", "count": 50, "conversion_rate": 33 }
  ],
  "breached_slas": [
    {
      "lead_id": 1,
      "lead_name": "Sarah Johnson",
      "owner": "Agent 1",
      "breach_time": "2h 15m",
      "severity": "high"
    }
  ]
}
```

### GET /api/leads/playbooks
Get list of playbooks.

**Response** (200 OK):
```json
{
  "playbooks": [
    {
      "id": 1,
      "name": "New Lead Nurture",
      "description": "7-day nurture sequence for new leads",
      "status": "active",
      "priority": "high",
      "trigger_condition": "status == 'new'",
      "steps": [
        {
          "step_number": 1,
          "action_type": "call",
          "delay_minutes": 0,
          "template_id": 1
        },
        {
          "step_number": 2,
          "action_type": "sms",
          "delay_minutes": 1440,
          "template_id": 2
        }
      ],
      "stats": {
        "total_leads": 150,
        "active_leads": 45,
        "completed": 100,
        "avg_completion_days": 7.5
      }
    }
  ]
}
```

### GET /api/leads/inbox/handoffs
Get sales inbox handoffs.

**Response** (200 OK):
```json
{
  "handoffs": [
    {
      "id": 1,
      "lead_id": 1,
      "lead_name": "Sarah Johnson",
      "phone": "+1234567890",
      "maturity_stage": "qualified",
      "priority": "high",
      "reason": "High engagement score",
      "context": "Had 3 successful calls, requested demo",
      "assigned_to": "agent-1",
      "status": "pending",
      "sla_due_at": "2025-01-22T18:00:00Z",
      "created_at": "2025-01-22T14:00:00Z"
    }
  ]
}
```

### GET /api/leads/assets
Get templates and assets.

**Response** (200 OK):
```json
{
  "assets": [
    {
      "id": 1,
      "name": "Welcome Call Script",
      "type": "script",
      "content": "Hi {{name}}, I'm calling from {{company}}...",
      "channel": "call",
      "language": "en",
      "variables": ["name", "company"],
      "tags": ["intro", "discovery"],
      "usage_count": 245
    }
  ]
}
```

### GET /api/leads/policies/quiet-hours
Get quiet hours policies.

**Response** (200 OK):
```json
{
  "policies": [
    {
      "id": 1,
      "name": "US East Coast",
      "country": "US",
      "timezone": "America/New_York",
      "start_time": "21:00",
      "end_time": "09:00",
      "days": [0, 6],
      "active": true
    }
  ]
}
```

## WebSocket Events (for real-time updates)

**Connection**: `ws://your-backend-url/ws`

**Events Sent by Backend**:

```json
// Call status update
{
  "event": "call_status",
  "data": {
    "call_id": "call-123",
    "status": "connected",
    "duration": 45
  }
}

// Transcription update
{
  "event": "transcription",
  "data": {
    "speaker": "user",
    "text": "I'm interested in your product",
    "timestamp": "2025-01-22T15:30:45Z"
  }
}

// AI response
{
  "event": "ai_response",
  "data": {
    "text": "That's great! Let me tell you about our features...",
    "timestamp": "2025-01-22T15:30:50Z"
  }
}
```

## Error Responses

All endpoints should return appropriate HTTP status codes and error details:

**400 Bad Request**:
```json
{
  "detail": "Validation error",
  "errors": [
    {
      "field": "email",
      "message": "Invalid email format"
    }
  ]
}
```

**401 Unauthorized**:
```json
{
  "detail": "Invalid or expired token"
}
```

**404 Not Found**:
```json
{
  "detail": "Resource not found"
}
```

**500 Internal Server Error**:
```json
{
  "detail": "Internal server error",
  "error": "Error details for debugging"
}
```

## Notes for Backend Implementation

1. **CORS**: Enable CORS for the frontend domain
2. **Rate Limiting**: Implement appropriate rate limiting
3. **Pagination**: Use consistent pagination format across all list endpoints
4. **Date Format**: Always use ISO 8601 format (YYYY-MM-DDTHH:mm:ssZ)
5. **Field Names**: Use snake_case for all JSON fields
6. **Authentication**: JWT token expiration should be handled with refresh token flow
7. **WebSocket**: Implement Socket.IO compatible WebSocket server for real-time features
