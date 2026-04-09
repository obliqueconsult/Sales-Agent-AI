"""
Seed script to add sample data for all new features
Run: python seed_sample_data.py
"""

import sqlite3
import json
import random
from datetime import datetime, timedelta
import uuid

DB_PATH = "calls.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def seed_call_summaries():
    """Add sample call summaries"""
    conn = get_db()
    cursor = conn.cursor()

    # Create table if not exists
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS call_summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_sid TEXT UNIQUE NOT NULL,
            summary TEXT,
            key_points TEXT,
            objections TEXT,
            next_steps TEXT,
            sentiment TEXT,
            interest_level TEXT,
            follow_up_required INTEGER DEFAULT 0,
            follow_up_date TEXT,
            tags TEXT,
            confidence_score REAL DEFAULT 0.0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Get existing calls
    cursor.execute("SELECT call_sid, customer_name FROM calls LIMIT 10")
    calls = cursor.fetchall()

    summaries = [
        {
            "summary": "Customer showed strong interest in premium package. Discussed pricing and implementation timeline. Ready to move forward with demo.",
            "key_points": ["Interested in premium features", "Budget approved for Q1", "Needs demo before final decision"],
            "objections": ["Price seems high compared to competitors", "Concerned about implementation time"],
            "next_steps": ["Schedule demo for next week", "Send pricing comparison doc", "Follow up in 3 days"],
            "sentiment": "positive",
            "interest_level": "high",
            "follow_up_required": True,
            "tags": ["hot-lead", "demo-scheduled", "enterprise"]
        },
        {
            "summary": "Initial discovery call. Customer exploring options for their small team. Budget constraints mentioned.",
            "key_points": ["Small team of 5-10 users", "Currently using spreadsheets", "Looking for automation"],
            "objections": ["Limited budget", "Not sure about ROI"],
            "next_steps": ["Send case study for similar company", "Propose starter plan", "Schedule follow-up"],
            "sentiment": "neutral",
            "interest_level": "medium",
            "follow_up_required": True,
            "tags": ["smb", "budget-conscious", "nurture"]
        },
        {
            "summary": "Customer not interested at this time. Happy with current solution. Requested to be contacted in 6 months.",
            "key_points": ["Using competitor product", "Contract renewal in 6 months", "Generally satisfied"],
            "objections": ["Already committed to current vendor", "No budget for switch"],
            "next_steps": ["Add to 6-month follow-up list", "Send quarterly newsletter"],
            "sentiment": "negative",
            "interest_level": "low",
            "follow_up_required": False,
            "tags": ["not-now", "competitor-user", "future-opportunity"]
        },
        {
            "summary": "Excellent call with decision maker. Very interested in enterprise features. Wants to bring in technical team.",
            "key_points": ["CTO on the call", "Enterprise requirements", "Security compliance needed", "Multi-region deployment"],
            "objections": ["Need SOC2 certification", "Want on-premise option"],
            "next_steps": ["Schedule technical deep-dive", "Send security documentation", "Prepare custom proposal"],
            "sentiment": "very_positive",
            "interest_level": "very_high",
            "follow_up_required": True,
            "tags": ["enterprise", "technical-eval", "priority"]
        },
        {
            "summary": "Quick call to gather requirements. Customer needs solution for customer support team.",
            "key_points": ["Support team of 20 agents", "Need call recording", "Integration with Zendesk required"],
            "objections": ["Need to see Zendesk integration first"],
            "next_steps": ["Demo Zendesk integration", "Send integration documentation"],
            "sentiment": "positive",
            "interest_level": "medium",
            "follow_up_required": True,
            "tags": ["support-team", "integration-required"]
        }
    ]

    for i, call in enumerate(calls):
        summary_data = summaries[i % len(summaries)]
        follow_up_date = (datetime.now() + timedelta(days=random.randint(1, 14))).isoformat() if summary_data["follow_up_required"] else None

        try:
            cursor.execute("""
                INSERT OR REPLACE INTO call_summaries
                (call_sid, summary, key_points, objections, next_steps, sentiment,
                 interest_level, follow_up_required, follow_up_date, tags, confidence_score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                call['call_sid'],
                summary_data['summary'],
                json.dumps(summary_data['key_points']),
                json.dumps(summary_data['objections']),
                json.dumps(summary_data['next_steps']),
                summary_data['sentiment'],
                summary_data['interest_level'],
                1 if summary_data['follow_up_required'] else 0,
                follow_up_date,
                json.dumps(summary_data['tags']),
                random.uniform(0.75, 0.98)
            ))
        except Exception as e:
            print(f"Error inserting summary for {call['call_sid']}: {e}")

    conn.commit()
    print(f"[+] Added {len(calls)} call summaries")
    conn.close()

def seed_ab_testing():
    """Add sample A/B testing experiments - uses schema from ab_testing.py"""
    conn = get_db()
    cursor = conn.cursor()

    # Create tables matching ab_testing.py service schema
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ab_experiments (
            experiment_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            base_script_id TEXT NOT NULL,
            status TEXT DEFAULT 'draft',
            min_calls_per_variant INTEGER DEFAULT 50,
            confidence_level REAL DEFAULT 0.95,
            auto_promote INTEGER DEFAULT 0,
            created_at TEXT,
            started_at TEXT,
            completed_at TEXT,
            winning_variant_id TEXT,
            total_calls INTEGER DEFAULT 0
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ab_variants (
            variant_id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT,
            variant_type TEXT DEFAULT 'full_script',
            script_id TEXT NOT NULL,
            weight REAL DEFAULT 1.0,
            is_control INTEGER DEFAULT 0,
            calls_count INTEGER DEFAULT 0,
            conversions INTEGER DEFAULT 0,
            conversion_rate REAL DEFAULT 0.0,
            avg_duration REAL DEFAULT 0.0,
            avg_sentiment REAL DEFAULT 0.0,
            interested_count INTEGER DEFAULT 0,
            not_interested_count INTEGER DEFAULT 0,
            FOREIGN KEY (experiment_id) REFERENCES ab_experiments(experiment_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ab_call_assignments (
            assignment_id TEXT PRIMARY KEY,
            call_sid TEXT UNIQUE NOT NULL,
            experiment_id TEXT NOT NULL,
            variant_id TEXT NOT NULL,
            outcome TEXT,
            is_conversion INTEGER DEFAULT 0,
            duration INTEGER DEFAULT 0,
            sentiment REAL,
            created_at TEXT,
            FOREIGN KEY (experiment_id) REFERENCES ab_experiments(experiment_id),
            FOREIGN KEY (variant_id) REFERENCES ab_variants(variant_id)
        )
    """)

    experiments = [
        {
            "name": "Opening Script Test",
            "description": "Testing friendly vs professional opening statements",
            "status": "running",
            "variants": [
                {"name": "Friendly Opening", "weight": 0.5, "total_calls": 145, "successful_calls": 52, "conversion_rate": 0.358},
                {"name": "Professional Opening", "weight": 0.5, "total_calls": 138, "successful_calls": 41, "conversion_rate": 0.297}
            ]
        },
        {
            "name": "Objection Handling",
            "description": "Testing different approaches to price objections",
            "status": "running",
            "variants": [
                {"name": "Value-First Response", "weight": 0.5, "total_calls": 89, "successful_calls": 34, "conversion_rate": 0.382},
                {"name": "Comparison Response", "weight": 0.5, "total_calls": 92, "successful_calls": 28, "conversion_rate": 0.304}
            ]
        },
        {
            "name": "Closing Technique",
            "description": "Testing assumptive vs question-based closing",
            "status": "completed",
            "variants": [
                {"name": "Assumptive Close", "weight": 0.5, "total_calls": 200, "successful_calls": 78, "conversion_rate": 0.390},
                {"name": "Question Close", "weight": 0.5, "total_calls": 195, "successful_calls": 62, "conversion_rate": 0.318}
            ]
        },
        {
            "name": "Follow-up Timing",
            "description": "Testing immediate vs delayed follow-up offers",
            "status": "draft",
            "variants": [
                {"name": "Immediate Offer", "weight": 0.5, "total_calls": 0, "successful_calls": 0, "conversion_rate": 0},
                {"name": "Delayed Offer", "weight": 0.5, "total_calls": 0, "successful_calls": 0, "conversion_rate": 0}
            ]
        }
    ]

    for exp in experiments:
        exp_id = f"exp_{uuid.uuid4().hex[:16]}"
        created_at = (datetime.now() - timedelta(days=random.randint(7, 30))).isoformat()
        started_at = created_at if exp['status'] in ['running', 'completed'] else None
        completed_at = datetime.now().isoformat() if exp['status'] == 'completed' else None
        total_calls = sum(v['total_calls'] for v in exp['variants'])

        cursor.execute("""
            INSERT INTO ab_experiments
            (experiment_id, name, description, base_script_id, status, created_at, started_at, completed_at, total_calls)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (exp_id, exp['name'], exp['description'], 'english', exp['status'], created_at, started_at, completed_at, total_calls))

        for i, variant in enumerate(exp['variants']):
            variant_id = f"var_{uuid.uuid4().hex[:16]}"
            avg_sentiment = random.uniform(0.5, 0.8) if variant['total_calls'] > 0 else 0
            avg_duration = random.uniform(120, 300) if variant['total_calls'] > 0 else 0
            is_control = 1 if i == 0 else 0

            cursor.execute("""
                INSERT INTO ab_variants
                (variant_id, experiment_id, name, description, script_id, weight, is_control,
                 calls_count, conversions, conversion_rate, avg_duration, avg_sentiment,
                 interested_count, not_interested_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (variant_id, exp_id, variant['name'], f"Variant for {exp['name']}",
                  'english', variant['weight'], is_control,
                  variant['total_calls'], variant['successful_calls'], variant['conversion_rate'],
                  avg_duration, avg_sentiment,
                  variant['successful_calls'], variant['total_calls'] - variant['successful_calls']))

    conn.commit()
    print(f"[+] Added {len(experiments)} A/B experiments with variants")
    conn.close()

def seed_smart_scheduling():
    """Add sample scheduling data"""
    conn = get_db()
    cursor = conn.cursor()

    # Create tables
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schedule_timeslots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day_of_week INTEGER NOT NULL,
            hour INTEGER NOT NULL,
            total_calls INTEGER DEFAULT 0,
            successful_calls INTEGER DEFAULT 0,
            avg_duration REAL DEFAULT 0,
            avg_sentiment REAL DEFAULT 0,
            success_rate REAL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(day_of_week, hour)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_phone TEXT NOT NULL,
            preferred_day INTEGER,
            preferred_hour INTEGER,
            avoid_days TEXT,
            avoid_hours TEXT,
            timezone TEXT DEFAULT 'UTC',
            total_calls INTEGER DEFAULT 0,
            best_outcome_day INTEGER,
            best_outcome_hour INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(customer_phone)
        )
    """)

    # Generate realistic scheduling data
    # Best times: Tue-Thu, 10am-12pm and 2pm-4pm
    for day in range(7):  # 0=Monday, 6=Sunday
        for hour in range(8, 20):  # 8am to 7pm
            # Calculate success rate based on typical patterns
            base_rate = 0.25

            # Day adjustments
            if day in [1, 2, 3]:  # Tue, Wed, Thu are best
                base_rate += 0.15
            elif day in [0, 4]:  # Mon, Fri are okay
                base_rate += 0.05
            else:  # Weekend is worst
                base_rate -= 0.10

            # Hour adjustments
            if hour in [10, 11, 14, 15]:  # Best hours
                base_rate += 0.15
            elif hour in [9, 12, 13, 16]:  # Good hours
                base_rate += 0.08
            elif hour in [8, 17, 18, 19]:  # Edge hours
                base_rate -= 0.05

            # Add some randomness
            success_rate = max(0.05, min(0.75, base_rate + random.uniform(-0.1, 0.1)))
            total_calls = random.randint(20, 150)
            successful_calls = int(total_calls * success_rate)

            cursor.execute("""
                INSERT OR REPLACE INTO schedule_timeslots
                (day_of_week, hour, total_calls, successful_calls, avg_duration, avg_sentiment, success_rate)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (day, hour, total_calls, successful_calls,
                  random.uniform(120, 300), random.uniform(0.4, 0.8), success_rate))

    # Add customer-specific schedules
    customers = [
        ("+1234567890", 2, 10, "[0,6]", "[8,18,19]", "America/New_York"),
        ("+1987654321", 3, 14, "[5,6]", "[8,9,17,18,19]", "America/Chicago"),
        ("+1555123456", 1, 11, "[0,5,6]", "[8,17,18,19]", "America/Los_Angeles"),
        ("+1555987654", 4, 15, "[6]", "[8,9]", "America/Denver"),
        ("+1444555666", 2, 10, "[0,6]", "[8,18,19]", "Europe/London"),
    ]

    for phone, pref_day, pref_hour, avoid_days, avoid_hours, tz in customers:
        cursor.execute("""
            INSERT OR REPLACE INTO customer_schedules
            (customer_phone, preferred_day, preferred_hour, avoid_days, avoid_hours, timezone,
             total_calls, best_outcome_day, best_outcome_hour)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (phone, pref_day, pref_hour, avoid_days, avoid_hours, tz,
              random.randint(5, 20), pref_day, pref_hour))

    conn.commit()
    print(f"[+] Added scheduling data for 7 days x 12 hours + {len(customers)} customer preferences")
    conn.close()

def seed_webhooks():
    """Add sample webhook configurations - uses schema from webhooks.py"""
    conn = get_db()
    cursor = conn.cursor()

    # Create tables matching webhooks.py schema
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS webhooks (
            webhook_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            events TEXT NOT NULL,
            secret TEXT,
            is_active INTEGER DEFAULT 1,
            headers TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS webhook_deliveries (
            delivery_id TEXT PRIMARY KEY,
            webhook_id TEXT NOT NULL,
            event TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            attempts INTEGER DEFAULT 0,
            last_attempt TEXT,
            response_code INTEGER,
            response_body TEXT,
            error_message TEXT,
            created_at TEXT,
            FOREIGN KEY (webhook_id) REFERENCES webhooks(webhook_id)
        )
    """)

    # Create index
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_deliveries_status
        ON webhook_deliveries(status)
    """)

    webhooks = [
        {
            "name": "CRM Integration",
            "url": "https://crm.example.com/webhooks/calls",
            "events": ["call.ended", "summary.generated", "action.created"],
            "is_active": True
        },
        {
            "name": "Slack Notifications",
            "url": "https://hooks.slack.com/services/xxx/yyy/zzz",
            "events": ["call.ended", "action.created", "call.interested"],
            "is_active": True
        },
        {
            "name": "Analytics Platform",
            "url": "https://analytics.example.com/ingest",
            "events": ["call.started", "call.ended", "summary.generated"],
            "is_active": True
        },
        {
            "name": "Email Service (Disabled)",
            "url": "https://email.example.com/trigger",
            "events": ["action.created", "action.completed"],
            "is_active": False
        }
    ]

    for webhook in webhooks:
        webhook_id = f"wh_{uuid.uuid4().hex[:16]}"
        secret = f"whsec_{uuid.uuid4().hex[:24]}"
        created_at = datetime.now().isoformat()

        cursor.execute("""
            INSERT INTO webhooks (webhook_id, name, url, events, secret, is_active, headers, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (webhook_id, webhook['name'], webhook['url'], json.dumps(webhook['events']),
              secret, 1 if webhook['is_active'] else 0, json.dumps({}), created_at))

        # Add sample deliveries for active webhooks
        if webhook['is_active']:
            for _ in range(random.randint(5, 15)):
                event_type = random.choice(webhook['events'])
                success = random.random() > 0.1  # 90% success rate
                delivery_id = f"del_{uuid.uuid4().hex[:16]}"
                status = "delivered" if success else random.choice(["failed", "retrying"])

                cursor.execute("""
                    INSERT INTO webhook_deliveries
                    (delivery_id, webhook_id, event, payload, status, attempts, last_attempt, response_code, response_body, error_message, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    delivery_id,
                    webhook_id,
                    event_type,
                    json.dumps({"event": event_type, "timestamp": datetime.now().isoformat(), "data": {}}),
                    status,
                    1 if success else random.randint(1, 3),
                    datetime.now().isoformat(),
                    200 if success else random.choice([500, 502, 503, 504]),
                    '{"status": "ok"}' if success else '{"error": "Internal Server Error"}',
                    None if success else "Connection timeout",
                    created_at
                ))

    conn.commit()
    print(f"[+] Added {len(webhooks)} webhooks with delivery history")
    conn.close()

def seed_conversation_analytics():
    """Add sample conversation analytics"""
    conn = get_db()
    cursor = conn.cursor()

    # Create table for storing analyzed conversations
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversation_analytics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_sid TEXT UNIQUE NOT NULL,
            talk_ratio REAL,
            listen_ratio REAL,
            interruption_count INTEGER DEFAULT 0,
            avg_response_time REAL,
            objections_detected TEXT,
            topics_discussed TEXT,
            sentiment_timeline TEXT,
            coaching_notes TEXT,
            performance_score REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Get existing calls
    cursor.execute("SELECT call_sid FROM calls LIMIT 10")
    calls = cursor.fetchall()

    objection_types = [
        {"type": "price", "quote": "That's more than we budgeted for", "handled": True},
        {"type": "timing", "quote": "We're not ready to make a decision right now", "handled": True},
        {"type": "competitor", "quote": "We're already looking at another solution", "handled": False},
        {"type": "authority", "quote": "I need to check with my manager", "handled": True},
        {"type": "need", "quote": "I'm not sure we really need this", "handled": False}
    ]

    topics = ["pricing", "features", "implementation", "support", "integration", "security", "timeline", "competition"]

    for call in calls:
        talk_ratio = random.uniform(0.35, 0.65)
        listen_ratio = 1 - talk_ratio

        # Select random objections
        num_objections = random.randint(0, 3)
        selected_objections = random.sample(objection_types, num_objections) if num_objections > 0 else []

        # Select random topics
        num_topics = random.randint(2, 5)
        selected_topics = random.sample(topics, num_topics)

        # Generate sentiment timeline
        sentiment_timeline = []
        for i in range(5):
            sentiment_timeline.append({
                "timestamp": i * 60,
                "sentiment": random.uniform(-0.3, 0.8)
            })

        # Generate coaching notes based on performance
        performance_score = random.uniform(0.5, 0.95)
        coaching_notes = []
        if talk_ratio > 0.55:
            coaching_notes.append("Consider letting the customer speak more")
        if performance_score < 0.7:
            coaching_notes.append("Work on objection handling techniques")
        if len(selected_objections) > 0 and not all(o.get('handled', False) for o in selected_objections):
            coaching_notes.append("Some objections were not fully addressed")
        if performance_score > 0.85:
            coaching_notes.append("Excellent call - consider using as training example")

        cursor.execute("""
            INSERT OR REPLACE INTO conversation_analytics
            (call_sid, talk_ratio, listen_ratio, interruption_count, avg_response_time,
             objections_detected, topics_discussed, sentiment_timeline, coaching_notes, performance_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            call['call_sid'],
            talk_ratio,
            listen_ratio,
            random.randint(0, 5),
            random.uniform(0.5, 3.0),
            json.dumps(selected_objections),
            json.dumps(selected_topics),
            json.dumps(sentiment_timeline),
            json.dumps(coaching_notes),
            performance_score
        ))

    conn.commit()
    print(f"[+] Added conversation analytics for {len(calls)} calls")
    conn.close()

def seed_schedules():
    """Add sample schedules"""
    conn = get_db()
    cursor = conn.cursor()

    # Create table if not exists
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            list_id INTEGER NOT NULL,
            script_id TEXT NOT NULL,
            scheduled_time TEXT NOT NULL,
            status TEXT DEFAULT 'SCHEDULED',
            recurrence TEXT,
            batch_id TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (list_id) REFERENCES customer_lists(id)
        )
    """)

    # Get existing customer lists
    cursor.execute("SELECT id, name FROM customer_lists LIMIT 5")
    lists = cursor.fetchall()

    if not lists:
        # Create sample lists if none exist
        cursor.execute("""
            INSERT INTO customer_lists (name, description, language, script_id, customer_count, status, created_at)
            VALUES ('VIP Customers', 'High-value customers', 'en', 'english', 50, 'active', ?)
        """, (datetime.now().isoformat(),))
        cursor.execute("""
            INSERT INTO customer_lists (name, description, language, script_id, customer_count, status, created_at)
            VALUES ('New Leads', 'Fresh leads from website', 'en', 'english', 120, 'active', ?)
        """, (datetime.now().isoformat(),))
        cursor.execute("""
            INSERT INTO customer_lists (name, description, language, script_id, customer_count, status, created_at)
            VALUES ('Follow-ups', 'Customers needing follow-up', 'en', 'english', 35, 'active', ?)
        """, (datetime.now().isoformat(),))
        conn.commit()

        cursor.execute("SELECT id, name FROM customer_lists LIMIT 5")
        lists = cursor.fetchall()

    schedules = [
        {
            "name": "Morning Outreach",
            "list_id": lists[0]['id'] if lists else 1,
            "script_id": "english",
            "scheduled_time": (datetime.now() + timedelta(days=1, hours=9)).isoformat(),
            "status": "SCHEDULED",
            "recurrence": {"type": "weekly", "days": [1, 3, 5], "time": "09:00"}
        },
        {
            "name": "Afternoon Follow-ups",
            "list_id": lists[1]['id'] if len(lists) > 1 else 1,
            "script_id": "english",
            "scheduled_time": (datetime.now() + timedelta(days=1, hours=14)).isoformat(),
            "status": "SCHEDULED",
            "recurrence": {"type": "daily", "days": [], "time": "14:00"}
        },
        {
            "name": "VIP Priority Calls",
            "list_id": lists[0]['id'] if lists else 1,
            "script_id": "english",
            "scheduled_time": (datetime.now() + timedelta(hours=2)).isoformat(),
            "status": "SCHEDULED",
            "recurrence": None
        },
        {
            "name": "Weekend Catch-up",
            "list_id": lists[2]['id'] if len(lists) > 2 else 1,
            "script_id": "english",
            "scheduled_time": (datetime.now() + timedelta(days=5)).isoformat(),
            "status": "SCHEDULED",
            "recurrence": {"type": "weekly", "days": [6], "time": "10:00"}
        },
        {
            "name": "Completed Campaign",
            "list_id": lists[0]['id'] if lists else 1,
            "script_id": "english",
            "scheduled_time": (datetime.now() - timedelta(days=2)).isoformat(),
            "status": "COMPLETED",
            "recurrence": None
        }
    ]

    for schedule in schedules:
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO schedules (name, list_id, script_id, scheduled_time, status, recurrence, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            schedule['name'],
            schedule['list_id'],
            schedule['script_id'],
            schedule['scheduled_time'],
            schedule['status'],
            json.dumps(schedule['recurrence']) if schedule['recurrence'] else None,
            now,
            now
        ))

    conn.commit()
    print(f"[+] Added {len(schedules)} schedules")
    conn.close()

def main():
    print("\n[*] Seeding sample data for new features...\n")

    seed_call_summaries()
    seed_ab_testing()
    seed_smart_scheduling()
    seed_webhooks()
    seed_conversation_analytics()
    seed_schedules()

    print("\n[OK] All sample data seeded successfully!")
    print("\nYou can now test the following APIs:")
    print("  - GET /api/calls/{call_sid}/summary")
    print("  - GET /api/ab-testing/experiments")
    print("  - GET /api/scheduling/heatmap")
    print("  - GET /api/webhooks")
    print("  - GET /api/conversation-intelligence/calls/{call_sid}/analysis")

if __name__ == "__main__":
    main()