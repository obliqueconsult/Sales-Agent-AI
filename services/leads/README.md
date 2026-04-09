# Leads Module

A pluggable lead management module for Voxa (AI Call Agent).

## Features

- **Lead CRUD** - Create, read, update, delete leads
- **CSV Import** - Bulk import leads from CSV files
- **CRM Connectors** - Import from HubSpot, Zoho, Salesforce, or custom APIs
- **Deduplication** - Smart dedup by phone (primary) and email (secondary)
- **Lifecycle Management** - Track lead status through sales funnel
- **Activity Tracking** - Full audit log of all lead actions
- **Reports** - Summary and trend analytics
- **RBAC** - Role-based access control (admin, manager, agent)

## Configuration

Add to your `.env` file:

```bash
# Enable/disable the Leads module
LEADS_ENABLED=true

# Default country for phone normalization (ISO 2-letter code)
LEADS_DEFAULT_COUNTRY=US
```

## Database Setup

Tables are created automatically via `init_db()`:

- `leads` - Core lead entity
- `lead_activities` - Audit log
- `lead_import_jobs` - Import job tracking
- `lead_import_errors` - Import error details
- `lead_connector_configs` - CRM connector configurations

## API Endpoints

Base URL: `/api/leads`

### Lead CRUD

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/leads` | Create lead | All |
| GET | `/api/leads` | List leads | All |
| GET | `/api/leads/{id}` | Get lead | All |
| PATCH | `/api/leads/{id}` | Update lead | All |
| DELETE | `/api/leads/{id}` | Delete lead | Admin |

### Lead Actions

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/leads/{id}/assign` | Assign owner | Manager+ |
| POST | `/api/leads/{id}/status` | Update status | All |
| POST | `/api/leads/{id}/followup` | Set followup | All |
| POST | `/api/leads/{id}/note` | Add note | All |
| POST | `/api/leads/{id}/merge` | Merge leads | Manager+ |
| GET | `/api/leads/{id}/activities` | Get activities | All |

### Import

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/leads/import/csv` | Import CSV | Manager+ |
| GET | `/api/leads/import/jobs` | List jobs | Manager+ |
| GET | `/api/leads/import/jobs/{id}` | Get job | Manager+ |
| GET | `/api/leads/import/jobs/{id}/errors` | Get errors | Manager+ |

### Connectors

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/leads/connectors` | List connectors | Manager+ |
| POST | `/api/leads/connectors/{name}/connect` | Connect | Admin |
| POST | `/api/leads/connectors/{name}/disconnect` | Disconnect | Admin |
| POST | `/api/leads/connectors/{name}/import` | Import | Manager+ |

### Reports

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/leads/reports/summary` | Summary stats | All |
| GET | `/api/leads/reports/trends` | Trend data | All |

## RBAC Permissions

| Role | Permissions |
|------|-------------|
| Admin | Full access, manage connectors, delete leads |
| Manager | View all leads, import, assign owners |
| Agent | View/update assigned leads only |

## Sample curl Commands

### Create Lead

```bash
curl -X POST http://localhost:8000/api/leads \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "phone": "+1234567890",
    "full_name": "John Doe",
    "email": "john@example.com",
    "company": "Acme Corp",
    "source": "website_form",
    "tags": ["enterprise", "sales"]
  }'
```

### List Leads with Filters

```bash
curl "http://localhost:8000/api/leads?status=new&source=website_form&limit=20" \
  -H "Authorization: Bearer $TOKEN"
```

### Import CSV

```bash
curl -X POST http://localhost:8000/api/leads/import/csv \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@leads.csv" \
  -F "phone_column=phone" \
  -F "name_column=name" \
  -F "email_column=email" \
  -F "strategy=skip"
```

### Connect HubSpot

```bash
curl -X POST http://localhost:8000/api/leads/connectors/hubspot/connect \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "api_key": "your-hubspot-api-key"
    }
  }'
```

### Import from HubSpot

```bash
curl -X POST http://localhost:8000/api/leads/connectors/hubspot/import \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "params": {"limit": 100},
    "strategy": "update"
  }'
```

### Get Summary Report

```bash
curl http://localhost:8000/api/leads/reports/summary \
  -H "Authorization: Bearer $TOKEN"
```

## Lead Status Flow

```
new -> contacted -> in_progress -> qualified -> scheduled -> converted
                                                    |
                                                    v
                                                  dead
                                                    |
                                                    v
                                                  dnc (Do Not Contact)
```

## Import Strategies

| Strategy | Behavior |
|----------|----------|
| `skip` | Skip duplicates, only import new leads |
| `update` | Update existing leads with non-empty incoming fields |
| `merge` | Merge tags and notes, take higher score |

## Phone Normalization

Phones are normalized to E.164 format:
- US: `(123) 456-7890` -> `+11234567890`
- SA: `0501234567` -> `+966501234567`
- International: `+44 20 7123 4567` -> `+442071234567`

## Deduplication

1. **Primary key**: Normalized phone number
2. **Secondary key**: Lowercase email

Duplicates are detected and handled based on import strategy.

## Running Tests

```bash
pytest tests/test_leads.py -v
```

## Architecture

```
services/leads/
├── __init__.py          # Module exports & feature flag
├── models.py            # Pydantic DTOs & Enums
├── repository.py        # Database layer (LeadDB)
├── service.py           # Business logic (LeadService)
├── import_service.py    # Import & dedup logic
├── README.md            # This file
└── connectors/
    ├── __init__.py      # Connector registry
    ├── base.py          # Abstract connector interface
    ├── hubspot.py       # HubSpot connector
    ├── zoho.py          # Zoho CRM connector
    ├── salesforce.py    # Salesforce connector
    └── custom.py        # Custom webhook connector
```

## Adding Custom Connectors

1. Create a new file in `services/leads/connectors/`
2. Extend `BaseConnector` class
3. Implement required methods:
   - `connect(config)` - Validate and store credentials
   - `disconnect()` - Clear credentials
   - `fetch_leads(params)` - Yield `LeadUpsertDTO` objects
   - `map_fields(external_data)` - Map external data to DTO
   - `health_check()` - Check connectivity
4. Register in `connectors/__init__.py`

Example:

```python
from .base import BaseConnector, LeadUpsertDTO
from ..models import ConnectorAuthType

class MyConnector(BaseConnector):
    connector_name = "my_crm"
    display_name = "My CRM"
    auth_type = ConnectorAuthType.API_KEY
    required_fields = ["api_key", "account_id"]

    def connect(self, config):
        # Validate and connect
        ...

    def fetch_leads(self, params):
        # Yield leads
        for record in api_response:
            yield self.map_fields(record)

    def map_fields(self, data):
        return LeadUpsertDTO(
            phone=data['phone'],
            full_name=data['name'],
            external_id=data['id'],
            external_source="my_crm"
        )
```
