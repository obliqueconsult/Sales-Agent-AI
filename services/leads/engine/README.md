# Leads Engine Module

The Leads Engine is an intelligent orchestration system for lead maturation that provides:

- **Playbooks**: Automated multi-step engagement sequences
- **Routing & SLA**: Smart lead assignment with SLA enforcement
- **Assets**: Templates, objections, and scripts storage
- **Handoffs**: Sales inbox for human follow-up
- **Policy Enforcement**: DNC, quiet hours, and attempt limits
- **NBA (Next Best Action)**: LLM-powered decision making

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      LeadsEngine                            │
│                     (Orchestrator)                          │
├─────────────────────────────────────────────────────────────┤
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐       │
│  │  Playbooks   │  │   Routing    │  │   Assets     │       │
│  │   Service    │  │   Service    │  │   Service    │       │
│  └──────────────┘  └──────────────┘  └──────────────┘       │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐       │
│  │  Handoffs    │  │  Policies    │  │    LLM       │       │
│  │   Service    │  │   Service    │  │  (Optional)  │       │
│  └──────────────┘  └──────────────┘  └──────────────┘       │
└─────────────────────────────────────────────────────────────┘
```

## Components

### 1. Playbook Service (`playbooks.py`)

Manages maturation sequences with steps like calls, SMS, emails, and wait periods.

```python
from services.leads.engine import get_playbook_service, PlaybookCreate, PlaybookStepCreate, ActionType, Channel

service = get_playbook_service()

# Create a playbook
playbook, msg = service.create_playbook(PlaybookCreate(
    name="New Lead Nurture",
    description="Initial contact sequence for new leads",
    trigger_type="on_create",
    trigger_conditions={
        "trigger_type": "on_create",
        "sources": ["website_form", "csv"]
    },
    steps=[
        PlaybookStepCreate(step_order=1, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=0),
        PlaybookStepCreate(step_order=2, action_type=ActionType.SMS, channel=Channel.SMS, delay_minutes=60),
        PlaybookStepCreate(step_order=3, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=1440),
    ]
))

# Assign to lead
service.assign_playbook_to_lead("lead-123", playbook['id'])
```

### 2. Routing Service (`routing.py`)

Handles lead assignment based on rules and enforces SLA deadlines.

```python
from services.leads.engine import get_routing_service, RoutingRuleCreate, SLAConfigCreate, RoutingActionType

service = get_routing_service()

# Create routing rule
rule, msg = service.create_routing_rule(RoutingRuleCreate(
    name="Enterprise Leads to Sales Team",
    conditions={"tags": ["enterprise"], "min_score": 70},
    action_type=RoutingActionType.ROUND_ROBIN,
    action_params={"user_ids": [1, 2, 3]}
))

# Create SLA config
sla, msg = service.create_sla_config(SLAConfigCreate(
    name="Hot Lead SLA",
    conditions={"stages": ["hot"]},
    response_time_minutes=60,
    escalation_time_minutes=120,
    auto_reassign=True
))
```

### 3. Asset Service (`assets.py`)

Stores and renders templates, objections, and scripts.

```python
from services.leads.engine import get_asset_service, AssetCreate, AssetType, Channel

service = get_asset_service()

# Create SMS template
asset, msg = service.create_asset(AssetCreate(
    asset_type=AssetType.TEMPLATE,
    name="Initial Contact SMS",
    content="Hi {{first_name}}, thanks for your interest in {{company}}! When's a good time to chat?",
    language="en",
    channel=Channel.SMS,
    variables=["first_name", "company"]
))

# Render for a lead
rendered, err = service.render_for_lead(asset['id'], lead_dict)
```

### 4. Handoff Service (`handoffs.py`)

Manages the sales inbox for human follow-up.

```python
from services.leads.engine import get_handoff_service, HandoffCreate

service = get_handoff_service()

# Create handoff
handoff, msg = service.create_handoff(HandoffCreate(
    lead_id="lead-123",
    to_user_id=5,
    priority="high",
    reason="Hot lead ready for sales call",
    context={"maturity_score": 85}
))

# Get inbox
inbox = service.get_inbox(user_id=5, status="pending")

# Accept/reject
service.accept_handoff(handoff['id'], user_id=5)
service.reject_handoff(handoff['id'], user_id=5, reason="Not qualified")
```

### 5. Policy Service (`policies.py`)

Enforces DNC, quiet hours, consent, and attempt limits.

```python
from services.leads.engine import get_policy_service, Channel, QuietHoursConfig, AttemptLimitsConfig

service = get_policy_service()

# Check all policies before contacting
can_contact, results, blocked_reason = service.check_all_policies(lead, Channel.CALL)

# Configure quiet hours
service.create_quiet_hours_config(QuietHoursConfig(
    name="Evening Hours",
    country="US",
    timezone="America/New_York",
    start_time="21:00",
    end_time="08:00"
))

# Configure attempt limits
service.set_attempt_limits(AttemptLimitsConfig(
    channel=Channel.CALL,
    max_attempts_per_day=3,
    max_attempts_total=10,
    cooldown_minutes=60
))
```

### 6. Leads Engine (`orchestrator.py`)

The main orchestrator that ties everything together.

```python
from services.leads.engine import get_leads_engine

engine = get_leads_engine()

# Process a single lead
decision = engine.process_lead("lead-123", trigger="manual")
print(f"Action: {decision.action}, Reason: {decision.reason}")

# Execute the decision
success, message = engine.execute_decision(decision)

# Process batch of leads due for action
decisions = engine.process_batch(limit=100)

# Update lead scores
engine.update_lead_scores("lead-123", {
    "maturity_score": 75,
    "fit_score": 80,
    "intent_score": 60
})
```

## API Endpoints

### Engine Orchestrator
- `POST /api/leads/engine/process/{lead_id}` - Process lead for NBA
- `POST /api/leads/engine/process-batch` - Process batch of leads
- `POST /api/leads/engine/execute/{lead_id}` - Execute engine decision
- `POST /api/leads/{lead_id}/scores` - Update lead scores
- `GET /api/leads/engine/stats` - Get engine statistics

### Playbooks
- `POST /api/leads/playbooks` - Create playbook
- `GET /api/leads/playbooks` - List playbooks
- `GET /api/leads/playbooks/{id}` - Get playbook
- `PATCH /api/leads/playbooks/{id}` - Update playbook
- `DELETE /api/leads/playbooks/{id}` - Delete playbook
- `POST /api/leads/playbooks/{id}/steps` - Add step
- `POST /api/leads/{lead_id}/assign-playbook` - Assign playbook to lead

### Routing & SLA
- `POST /api/leads/routing-rules` - Create routing rule
- `GET /api/leads/routing-rules` - List routing rules
- `DELETE /api/leads/routing-rules/{id}` - Delete rule
- `POST /api/leads/sla-configs` - Create SLA config
- `GET /api/leads/sla-configs` - List SLA configs
- `GET /api/leads/sla/breached` - Get breached leads

### Assets
- `POST /api/leads/assets` - Create asset
- `GET /api/leads/assets` - List assets
- `GET /api/leads/assets/{id}` - Get asset
- `PATCH /api/leads/assets/{id}` - Update asset
- `DELETE /api/leads/assets/{id}` - Delete asset
- `POST /api/leads/assets/{id}/render` - Render template
- `GET /api/leads/assets/stats` - Asset statistics

### Handoffs (Sales Inbox)
- `POST /api/leads/handoffs` - Create handoff
- `GET /api/leads/handoffs/inbox` - Get sales inbox
- `GET /api/leads/handoffs/stats` - Inbox statistics
- `GET /api/leads/handoffs/{id}` - Get handoff
- `POST /api/leads/handoffs/{id}/accept` - Accept handoff
- `POST /api/leads/handoffs/{id}/reject` - Reject handoff

### Policies
- `POST /api/leads/{lead_id}/check-policies` - Check policies
- `POST /api/leads/{lead_id}/dnc` - Add to DNC
- `DELETE /api/leads/{lead_id}/dnc` - Remove from DNC
- `POST /api/leads/{lead_id}/consent` - Update consent
- `GET /api/leads/policies/quiet-hours` - List quiet hours
- `POST /api/leads/policies/quiet-hours` - Create quiet hours
- `GET /api/leads/policies/attempt-limits` - List attempt limits
- `POST /api/leads/policies/attempt-limits` - Set attempt limits

### Enhanced Reports
- `GET /api/leads/reports/funnel` - Funnel report by stage
- `GET /api/leads/reports/sla-compliance` - SLA compliance report

## Lead Maturity Scoring

The engine uses a multi-dimensional scoring system:

| Score | Description | Weight |
|-------|-------------|--------|
| `maturity_score` | Overall maturity (0-100) | 30% |
| `fit_score` | ICP fit | 25% |
| `intent_score` | Buying intent signals | 25% |
| `timing_score` | Right time to engage | 20% |
| `reachability_score` | Contactability | - |
| `authority_score` | Decision-making power | - |

### Maturity Stages

Based on `maturity_score`:
- **cold** (0-39): Initial contact needed
- **warming** (40-59): Nurturing in progress
- **warm** (60-79): Engaged, building relationship
- **hot** (80+): Ready for sales handoff
- **converted**: Deal closed

## Policy Checks

Before any contact, the engine runs these checks:

1. **DNC**: Is lead on Do Not Contact list?
2. **Consent**: Has lead opted in (required for SMS/email)?
3. **Quiet Hours**: Is it within allowed contact hours?
4. **Attempt Limits**: Have we exceeded daily/total limits?
5. **Cooldown**: Has enough time passed since last contact?

## LLM Integration (Optional)

Set `OPENAI_API_KEY` and optionally `LEADS_ENGINE_LLM_MODEL` to enable intelligent NBA decisions:

```env
OPENAI_API_KEY=sk-...
LEADS_ENGINE_LLM_MODEL=gpt-4o-mini
```

The LLM considers lead profile, engagement history, and scores to recommend the optimal next action.

## Database Tables

### Enhanced Lead Fields
- `consent_status`: opted_in, opted_out, pending
- `msg_attempts`, `call_attempts`: Contact counters
- `maturity_score`, `fit_score`, etc.: Scoring fields
- `maturity_stage`: cold, warming, warm, hot, converted
- `assigned_playbook_id`, `playbook_step`: Playbook state
- `next_action_type`, `next_action_at`: Scheduled action
- `sla_deadline_at`, `sla_breached`: SLA tracking
- `handoff_status`, `handoff_to`: Handoff state

### New Tables
- `playbooks` - Playbook definitions
- `playbook_steps` - Steps in playbooks
- `routing_rules` - Lead routing rules
- `sla_configs` - SLA configurations
- `assets` - Templates, objections, scripts
- `handoffs` - Sales inbox items
- `lead_engine_runs` - Engine decision audit log
- `quiet_hours_config` - Quiet hours settings
- `attempt_limits_config` - Channel attempt limits

## Environment Variables

```env
# Existing
LEADS_ENABLED=true

# New (optional)
OPENAI_API_KEY=sk-...
LEADS_ENGINE_LLM_MODEL=gpt-4o-mini
```
