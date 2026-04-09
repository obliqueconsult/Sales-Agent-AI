# seed_leads_data.py
"""
Seed script for Leads Engine sample data.

Run with: python seed_leads_data.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import init_db
from services.leads import (
    get_lead_service, get_import_service,
    LeadCreate, LeadSource, LeadStatus
)
from services.leads.engine import (
    get_playbook_service, get_routing_service, get_asset_service,
    get_handoff_service, get_policy_service, get_leads_engine,
    PlaybookCreate, PlaybookStepCreate, ActionType, Channel,
    RoutingRuleCreate, SLAConfigCreate, RoutingActionType,
    AssetCreate, AssetType, HandoffCreate,
    QuietHoursConfig, AttemptLimitsConfig
)

def seed_leads():
    """Seed sample leads"""
    print("[+] Seeding leads...")
    service = get_lead_service()
    engine = get_leads_engine()

    leads_data = [
        {
            "full_name": "Sarah Johnson",
            "email": "sarah@techcorp.com",
            "phone": "+12025551001",
            "company": "TechCorp",
            "city": "San Francisco",
            "country": "USA",
            "source": LeadSource.WEBSITE_FORM,
            "tags": ["enterprise", "tech", "hot"],
            "notes": "CTO interested in AI solutions. Budget approved.",
        },
        {
            "full_name": "Ahmed Al-Rashid",
            "email": "ahmed@gulfenterprises.sa",
            "phone": "+966501234567",
            "company": "Gulf Enterprises",
            "city": "Riyadh",
            "country": "Saudi Arabia",
            "source": LeadSource.REFERRAL,
            "tags": ["enterprise", "middle-east"],
            "notes": "Referred by existing customer. Large potential deal.",
        },
        {
            "full_name": "Emily Chen",
            "email": "emily.chen@startupxyz.io",
            "phone": "+14155552222",
            "company": "StartupXYZ",
            "city": "Austin",
            "country": "USA",
            "source": LeadSource.WEBSITE_FORM,
            "tags": ["startup", "tech"],
            "notes": "Early stage startup, exploring options.",
        },
        {
            "full_name": "Michael Brown",
            "email": "mbrown@financeco.com",
            "phone": "+12125553333",
            "company": "FinanceCo",
            "city": "New York",
            "country": "USA",
            "source": LeadSource.COLD_CALL,
            "tags": ["finance", "enterprise"],
            "notes": "CFO looking for automation solutions.",
        },
        {
            "full_name": "Fatima Hassan",
            "email": "fatima@dubaitech.ae",
            "phone": "+971501234567",
            "company": "Dubai Tech Solutions",
            "city": "Dubai",
            "country": "UAE",
            "source": LeadSource.PARTNER,
            "tags": ["tech", "middle-east", "partner"],
            "notes": "Partner referral, needs demo ASAP.",
        },
        {
            "full_name": "James Wilson",
            "email": "jwilson@retailgiant.com",
            "phone": "+14435554444",
            "company": "Retail Giant Inc",
            "city": "Chicago",
            "country": "USA",
            "source": LeadSource.WEBSITE_FORM,
            "tags": ["retail", "enterprise"],
            "notes": "VP of Operations. Looking to automate customer service.",
        },
        {
            "full_name": "Lisa Martinez",
            "email": "lisa@healthplus.org",
            "phone": "+13105555555",
            "company": "HealthPlus",
            "city": "Los Angeles",
            "country": "USA",
            "source": LeadSource.EVENT,
            "tags": ["healthcare", "compliance"],
            "notes": "Met at healthcare conference. HIPAA compliance important.",
        },
        {
            "full_name": "Robert Kim",
            "email": "rkim@globallogistics.com",
            "phone": "+12065556666",
            "company": "Global Logistics",
            "city": "Seattle",
            "country": "USA",
            "source": LeadSource.COLD_CALL,
            "tags": ["logistics", "enterprise"],
            "notes": "Supply chain manager. High volume needs.",
        },
    ]

    created_leads = []
    for data in leads_data:
        lead, msg = service.create_lead(LeadCreate(**data), skip_dedup=True)
        if lead:
            print(f"  [OK] Created lead: {lead['full_name']}")
            created_leads.append(lead)
        else:
            print(f"  [FAIL] Failed: {msg}")

    # Update scores for some leads
    if created_leads:
        # Hot lead
        engine.update_lead_scores(created_leads[0]['id'], {
            "maturity_score": 85,
            "fit_score": 90,
            "intent_score": 80,
            "timing_score": 75
        })

        # Warm lead
        engine.update_lead_scores(created_leads[1]['id'], {
            "maturity_score": 65,
            "fit_score": 70,
            "intent_score": 60,
            "timing_score": 55
        })

        # Cold leads
        engine.update_lead_scores(created_leads[2]['id'], {
            "maturity_score": 30,
            "fit_score": 50,
            "intent_score": 25,
            "timing_score": 40
        })

    return created_leads


def seed_playbooks():
    """Seed sample playbooks"""
    print("\n[+] Seeding playbooks...")
    service = get_playbook_service()

    playbooks_data = [
        {
            "name": "New Lead Welcome",
            "description": "Initial contact sequence for new website leads",
            "trigger_conditions": {"trigger_type": "on_create", "sources": ["website_form"]},
            "priority": 10,
            "steps": [
                PlaybookStepCreate(step_order=1, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=0),
                PlaybookStepCreate(step_order=2, action_type=ActionType.SMS, channel=Channel.SMS, delay_minutes=60, template_id="welcome_sms"),
                PlaybookStepCreate(step_order=3, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=1440),
                PlaybookStepCreate(step_order=4, action_type=ActionType.EMAIL, channel=Channel.EMAIL, delay_minutes=2880),
            ]
        },
        {
            "name": "Hot Lead Fast Track",
            "description": "Accelerated sequence for high-score leads",
            "trigger_conditions": {"trigger_type": "on_score_threshold", "min_score": 80},
            "priority": 20,
            "steps": [
                PlaybookStepCreate(step_order=1, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=0),
                PlaybookStepCreate(step_order=2, action_type=ActionType.WHATSAPP, channel=Channel.WHATSAPP, delay_minutes=30),
                PlaybookStepCreate(step_order=3, action_type=ActionType.HANDOFF, delay_minutes=60),
            ]
        },
        {
            "name": "Nurture Sequence",
            "description": "Long-term nurture for cold leads",
            "trigger_conditions": {"trigger_type": "on_stage_change", "stages": ["warming"]},
            "priority": 5,
            "steps": [
                PlaybookStepCreate(step_order=1, action_type=ActionType.EMAIL, channel=Channel.EMAIL, delay_minutes=0),
                PlaybookStepCreate(step_order=2, action_type=ActionType.SMS, channel=Channel.SMS, delay_minutes=10080),
                PlaybookStepCreate(step_order=3, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=20160),
            ]
        },
        {
            "name": "Re-engagement Campaign",
            "description": "Re-activate dormant leads",
            "trigger_conditions": {"trigger_type": "manual"},
            "priority": 3,
            "steps": [
                PlaybookStepCreate(step_order=1, action_type=ActionType.SMS, channel=Channel.SMS, delay_minutes=0),
                PlaybookStepCreate(step_order=2, action_type=ActionType.EMAIL, channel=Channel.EMAIL, delay_minutes=2880),
                PlaybookStepCreate(step_order=3, action_type=ActionType.CALL, channel=Channel.CALL, delay_minutes=7200),
            ]
        },
    ]

    for data in playbooks_data:
        playbook, msg = service.create_playbook(PlaybookCreate(**data))
        if playbook:
            print(f"  [OK] Created playbook: {playbook['name']} ({len(data['steps'])} steps)")
        else:
            print(f"  [FAIL] Failed: {msg}")


def seed_assets():
    """Seed sample assets (templates, objections)"""
    print("\n[+] Seeding assets...")
    service = get_asset_service()

    assets_data = [
        # SMS Templates
        {
            "asset_type": AssetType.TEMPLATE,
            "name": "Welcome SMS",
            "description": "Initial welcome message for new leads",
            "content": "Hi {{first_name}}! Thanks for your interest in our solutions. I'm {{agent_name}} and I'd love to schedule a quick call. When works best for you?",
            "language": "en",
            "channel": Channel.SMS,
            "tags": ["welcome", "initial"],
            "variables": ["first_name", "agent_name"]
        },
        {
            "asset_type": AssetType.TEMPLATE,
            "name": "Follow-up SMS",
            "description": "Follow-up after missed call",
            "content": "Hi {{first_name}}, I tried reaching you earlier. Would love to connect about {{company}}'s needs. Reply with a good time to chat!",
            "language": "en",
            "channel": Channel.SMS,
            "tags": ["followup", "missed-call"],
            "variables": ["first_name", "company"]
        },
        {
            "asset_type": AssetType.TEMPLATE,
            "name": "Demo Confirmation",
            "description": "Confirm scheduled demo",
            "content": "Hi {{first_name}}! Just confirming our demo tomorrow at {{time}}. Looking forward to showing you how we can help {{company}}. See you then!",
            "language": "en",
            "channel": Channel.SMS,
            "tags": ["demo", "confirmation"],
            "variables": ["first_name", "time", "company"]
        },
        # WhatsApp Templates
        {
            "asset_type": AssetType.TEMPLATE,
            "name": "WhatsApp Welcome",
            "description": "WhatsApp initial contact",
            "content": "Hello {{first_name}}! 👋\n\nThank you for reaching out to us. I'm here to help you explore how our AI solutions can benefit {{company}}.\n\nWould you prefer a quick call or would you like me to send more information first?",
            "language": "en",
            "channel": Channel.WHATSAPP,
            "tags": ["welcome", "whatsapp"],
            "variables": ["first_name", "company"]
        },
        # Email Templates
        {
            "asset_type": AssetType.TEMPLATE,
            "name": "Introduction Email",
            "description": "Formal introduction email",
            "content": "Dear {{first_name}},\n\nThank you for your interest in our solutions. I noticed that {{company}} is looking for ways to improve efficiency.\n\nI'd love to schedule a brief 15-minute call to understand your specific needs and show you how we've helped similar companies achieve 40% improvement in their operations.\n\nWould {{suggested_time}} work for you?\n\nBest regards,\n{{agent_name}}",
            "language": "en",
            "channel": Channel.EMAIL,
            "tags": ["introduction", "formal"],
            "variables": ["first_name", "company", "suggested_time", "agent_name"]
        },
        # Objection Handlers
        {
            "asset_type": AssetType.OBJECTION,
            "name": "Price Objection",
            "description": "Handle price/budget concerns",
            "content": "I completely understand budget is a key consideration. Let me share some context: our clients typically see ROI within 3-6 months. For example, {{case_study}} reduced costs by 35% in the first quarter. Would it help if I showed you a detailed ROI projection for {{company}}?",
            "language": "en",
            "tags": ["price", "budget", "cost", "expensive"],
            "variables": ["case_study", "company"]
        },
        {
            "asset_type": AssetType.OBJECTION,
            "name": "Timing Objection",
            "description": "Handle 'not the right time' objection",
            "content": "I appreciate you sharing that. Many of our best customers initially felt the same way. What we've found is that getting started sooner often prevents issues from compounding. What specifically is making now feel challenging? Perhaps we can work around that.",
            "language": "en",
            "tags": ["timing", "later", "busy", "not now"],
            "variables": []
        },
        {
            "asset_type": AssetType.OBJECTION,
            "name": "Competitor Objection",
            "description": "Handle competitor comparison",
            "content": "That's great that you're evaluating options carefully. What specifically do you like about {{competitor}}? I'd love to understand so I can show you how we compare on those specific points. Many clients who switched to us from {{competitor}} mentioned {{key_differentiator}} as the deciding factor.",
            "language": "en",
            "tags": ["competitor", "alternative", "other option"],
            "variables": ["competitor", "key_differentiator"]
        },
        # Call Scripts
        {
            "asset_type": AssetType.SCRIPT,
            "name": "Cold Call Opening",
            "description": "Opening script for cold calls",
            "content": "Hi {{first_name}}, this is {{agent_name}} from [Company]. I know I'm calling out of the blue, so I'll be brief. I noticed {{company}} is in the {{industry}} space, and we've been helping similar companies automate their customer interactions. Do you have 30 seconds for me to share why I called?",
            "language": "en",
            "channel": Channel.CALL,
            "tags": ["cold-call", "opening", "intro"],
            "variables": ["first_name", "agent_name", "company", "industry"]
        },
        {
            "asset_type": AssetType.SCRIPT,
            "name": "Discovery Questions",
            "description": "Key discovery questions for qualification",
            "content": "Great questions to ask:\n\n1. What's your current process for handling {{use_case}}?\n2. What's working well and what's frustrating?\n3. If you could wave a magic wand, what would the ideal solution look like?\n4. Who else would be involved in evaluating a solution like this?\n5. What's your timeline for making a decision?",
            "language": "en",
            "channel": Channel.CALL,
            "tags": ["discovery", "qualification", "questions"],
            "variables": ["use_case"]
        },
        # Arabic Templates
        {
            "asset_type": AssetType.TEMPLATE,
            "name": "Arabic Welcome SMS",
            "description": "Welcome message in Arabic",
            "content": "مرحباً {{first_name}}! شكراً لاهتمامك بحلولنا. أنا {{agent_name}} وأود جدولة مكالمة قصيرة معك. ما هو الوقت المناسب لك؟",
            "language": "ar",
            "channel": Channel.SMS,
            "tags": ["welcome", "arabic"],
            "variables": ["first_name", "agent_name"]
        },
    ]

    for data in assets_data:
        asset, msg = service.create_asset(AssetCreate(**data))
        if asset:
            print(f"  [OK] Created asset: {asset['name']} ({asset['asset_type']})")
        else:
            print(f"  [FAIL] Failed: {msg}")


def seed_routing_rules():
    """Seed sample routing rules"""
    print("\n[+] Seeding routing rules...")
    service = get_routing_service()

    rules_data = [
        {
            "name": "Enterprise to Senior Sales",
            "description": "Route enterprise leads to senior sales team",
            "priority": 10,
            "conditions": {"tags": ["enterprise"], "min_score": 70},
            "action_type": RoutingActionType.ASSIGN_POOL,
            "action_params": {"pool": "senior_sales"}
        },
        {
            "name": "Middle East Leads",
            "description": "Route Middle East leads to regional team",
            "priority": 8,
            "conditions": {"countries": ["Saudi Arabia", "UAE", "Qatar", "Kuwait"]},
            "action_type": RoutingActionType.ASSIGN_POOL,
            "action_params": {"pool": "mena_team"}
        },
        {
            "name": "Hot Leads Round Robin",
            "description": "Distribute hot leads evenly",
            "priority": 15,
            "conditions": {"stages": ["hot"]},
            "action_type": RoutingActionType.ROUND_ROBIN,
            "action_params": {"user_ids": [1, 2, 3]}
        },
        {
            "name": "Healthcare Specialist",
            "description": "Route healthcare leads to specialist",
            "priority": 12,
            "conditions": {"tags": ["healthcare"]},
            "action_type": RoutingActionType.ASSIGN_USER,
            "action_params": {"user_id": 2}
        },
    ]

    for data in rules_data:
        rule, msg = service.create_routing_rule(RoutingRuleCreate(**data))
        if rule:
            print(f"  [OK] Created routing rule: {rule['name']}")
        else:
            print(f"  [FAIL] Failed: {msg}")


def seed_sla_configs():
    """Seed sample SLA configurations"""
    print("\n[+] Seeding SLA configs...")
    service = get_routing_service()

    slas_data = [
        {
            "name": "Hot Lead SLA",
            "description": "Respond to hot leads within 1 hour",
            "conditions": {"stages": ["hot"]},
            "response_time_minutes": 60,
            "escalation_time_minutes": 120,
            "escalation_to": "manager",
            "auto_reassign": True
        },
        {
            "name": "Enterprise SLA",
            "description": "Priority response for enterprise leads",
            "conditions": {"tags": ["enterprise"]},
            "response_time_minutes": 120,
            "escalation_time_minutes": 240,
            "escalation_to": "senior_sales",
            "auto_reassign": True
        },
        {
            "name": "Standard SLA",
            "description": "Default SLA for all leads",
            "conditions": {},
            "response_time_minutes": 480,
            "escalation_time_minutes": 1440,
            "auto_reassign": False
        },
    ]

    for data in slas_data:
        sla, msg = service.create_sla_config(SLAConfigCreate(**data))
        if sla:
            print(f"  [OK] Created SLA: {sla['name']} ({sla['response_time_minutes']} min)")
        else:
            print(f"  [FAIL] Failed: {msg}")


def seed_policies():
    """Seed sample policy configurations"""
    print("\n[+] Seeding policies...")
    policy_service = get_policy_service()

    # Quiet hours
    quiet_hours_data = [
        {
            "name": "US Evening Hours",
            "country": "USA",
            "timezone": "America/New_York",
            "start_time": "21:00",
            "end_time": "08:00",
            "days_of_week": [0, 1, 2, 3, 4, 5, 6]
        },
        {
            "name": "Saudi Arabia",
            "country": "Saudi Arabia",
            "timezone": "Asia/Riyadh",
            "start_time": "22:00",
            "end_time": "09:00",
            "days_of_week": [0, 1, 2, 3, 4, 5, 6]
        },
        {
            "name": "Weekend Quiet (US)",
            "country": "USA",
            "timezone": "America/New_York",
            "start_time": "00:00",
            "end_time": "23:59",
            "days_of_week": [0, 6]  # Sunday, Saturday
        },
    ]

    for data in quiet_hours_data:
        config, msg = policy_service.create_quiet_hours_config(QuietHoursConfig(**data))
        if config:
            print(f"  [OK] Created quiet hours: {config['name']}")
        else:
            print(f"  [FAIL] Failed: {msg}")

    # Attempt limits
    limits_data = [
        {"channel": Channel.CALL, "max_attempts_per_day": 3, "max_attempts_total": 10, "cooldown_minutes": 60},
        {"channel": Channel.SMS, "max_attempts_per_day": 2, "max_attempts_total": 8, "cooldown_minutes": 120},
        {"channel": Channel.WHATSAPP, "max_attempts_per_day": 2, "max_attempts_total": 6, "cooldown_minutes": 180},
        {"channel": Channel.EMAIL, "max_attempts_per_day": 1, "max_attempts_total": 5, "cooldown_minutes": 1440},
    ]

    for data in limits_data:
        config, msg = policy_service.set_attempt_limits(AttemptLimitsConfig(**data))
        if config:
            print(f"  [OK] Set attempt limits: {data['channel'].value}")
        else:
            print(f"  [FAIL] Failed: {msg}")


def seed_handoffs(leads):
    """Seed sample handoffs"""
    print("\n[+] Seeding handoffs...")
    service = get_handoff_service()

    if not leads or len(leads) < 3:
        print("  [WARN] Not enough leads to create handoffs")
        return

    handoffs_data = [
        {
            "lead_id": leads[0]['id'],
            "priority": "urgent",
            "reason": "Hot lead with 85 score - ready for sales call",
            "context": {"maturity_score": 85, "stage": "hot", "tags": leads[0].get('tags', [])}
        },
        {
            "lead_id": leads[1]['id'],
            "priority": "high",
            "reason": "Enterprise referral - high potential deal",
            "context": {"maturity_score": 65, "stage": "warm", "referral": True}
        },
        {
            "lead_id": leads[4]['id'] if len(leads) > 4 else leads[2]['id'],
            "priority": "medium",
            "reason": "Partner lead needs demo scheduling",
            "context": {"partner_referral": True, "demo_requested": True}
        },
    ]

    for data in handoffs_data:
        handoff, msg = service.create_handoff(HandoffCreate(**data))
        if handoff:
            print(f"  [OK] Created handoff: {handoff['priority']} priority")
        else:
            print(f"  [FAIL] Failed: {msg}")


def main():
    """Run all seed functions"""
    print("=" * 60)
    print("LEADS ENGINE SAMPLE DATA SEEDER")
    print("=" * 60)

    # Initialize database
    print("\n[+] Initializing database...")
    init_db()
    print("  [OK] Database ready")

    # Seed all data
    leads = seed_leads()
    seed_playbooks()
    seed_assets()
    seed_routing_rules()
    seed_sla_configs()
    seed_policies()
    seed_handoffs(leads)

    print("\n" + "=" * 60)
    print("SEEDING COMPLETE!")
    print("=" * 60)
    print("\nYou can now start the server with: python app.py")
    print("Or run: uvicorn app:socket_app --reload --host 0.0.0.0 --port 8000")


if __name__ == "__main__":
    main()
