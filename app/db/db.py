# db.py - COMPLETE VERSION WITH METADATA SUPPORT
import sqlite3
from datetime import datetime
from pathlib import Path

# Use project-level calls.db so all services share one database file
DB_PATH = Path(__file__).resolve().parents[2] / "calls.db"


def init_db():
    """Initialize database tables"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Create calls table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_sid TEXT UNIQUE NOT NULL,
            stream_sid TEXT,
            call_type TEXT,
            script_id TEXT,
            customer_phone TEXT,
            customer_name TEXT,
            start_time TEXT,
            end_time TEXT,
            duration INTEGER,
            outcome TEXT,
            interested INTEGER,
            metadata TEXT
        )
    """)
    
    # Create messages table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_sid TEXT NOT NULL,
            speaker TEXT NOT NULL,
            message_text TEXT NOT NULL,
            message_type TEXT,
            metadata TEXT,
            timestamp TEXT,
            FOREIGN KEY (call_sid) REFERENCES calls (call_sid)
        )
    """)

    # Create customer_lists table (groups of customers)
    # Note: customer_count is calculated dynamically via subquery, not stored
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_lists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            language TEXT DEFAULT 'en',
            script_id TEXT,
            status TEXT DEFAULT 'active',
            created_at TEXT,
            updated_at TEXT
        )
    """)

    # Create customers table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            list_id INTEGER,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT,
            company TEXT,
            language TEXT DEFAULT 'en',
            status TEXT DEFAULT 'pending',
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            last_called_at TEXT,
            call_count INTEGER DEFAULT 0,
            FOREIGN KEY (list_id) REFERENCES customer_lists (id)
        )
    """)

    # Ensure list_id column exists (for existing databases)
    try:
        cursor.execute("ALTER TABLE customers ADD COLUMN list_id INTEGER")
        print("[OK] Added list_id column to customers table")
    except sqlite3.OperationalError:
        pass  # Column already exists

    # Create scheduled_calls table for batch scheduling
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS scheduled_calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL,
            customer_id INTEGER NOT NULL,
            customer_name TEXT,
            customer_phone TEXT NOT NULL,
            script_id TEXT NOT NULL,
            scheduled_time TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            call_sid TEXT,
            error_message TEXT,
            created_at TEXT,
            executed_at TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers (id)
        )
    """)

    # Create call_batches table to group scheduled calls
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS call_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT UNIQUE NOT NULL,
            name TEXT,
            script_id TEXT NOT NULL,
            scheduled_time TEXT,
            is_immediate INTEGER DEFAULT 0,
            total_calls INTEGER DEFAULT 0,
            completed_calls INTEGER DEFAULT 0,
            successful_calls INTEGER DEFAULT 0,
            failed_calls INTEGER DEFAULT 0,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            started_at TEXT,
            completed_at TEXT
        )
    """)

    # Ensure metadata column exists (for existing databases)
    try:
        cursor.execute("ALTER TABLE calls ADD COLUMN metadata TEXT")
        print("[OK] Added metadata column to calls table")
    except sqlite3.OperationalError:
        pass  # Column already exists

    # Ensure sentiment column exists (for existing databases)
    try:
        cursor.execute("ALTER TABLE calls ADD COLUMN sentiment TEXT")
        print("[OK] Added sentiment column to calls table")
    except sqlite3.OperationalError:
        pass  # Column already exists

    # Ensure sentiment_score column exists
    try:
        cursor.execute("ALTER TABLE calls ADD COLUMN sentiment_score REAL")
        print("[OK] Added sentiment_score column to calls table")
    except sqlite3.OperationalError:
        pass  # Column already exists

    # ========================================================================
    # ACTION HUB TABLES
    # ========================================================================

    # Create actions table - first-class entity for trackable actions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_type TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            priority TEXT DEFAULT 'MEDIUM',
            status TEXT DEFAULT 'OPEN',
            due_at TEXT,
            owner_id TEXT,
            confidence REAL DEFAULT 1.0,
            evidence TEXT,
            notes TEXT,
            customer_phone TEXT,
            customer_name TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    # Create indexes for actions table
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actions_created_at ON actions(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actions_due_at ON actions(due_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actions_status ON actions(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actions_owner_id ON actions(owner_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actions_type_status ON actions(action_type, status)")

    # Create action_call_links table - many-to-many relationship
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS action_call_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_id INTEGER NOT NULL,
            call_sid TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (action_id) REFERENCES actions(id) ON DELETE CASCADE,
            FOREIGN KEY (call_sid) REFERENCES calls(call_sid),
            UNIQUE(action_id, call_sid)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_action_call_links_action ON action_call_links(action_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_action_call_links_call ON action_call_links(call_sid)")

    # Create action_executions table - audit log for action executions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS action_executions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_id INTEGER NOT NULL,
            idempotency_key TEXT UNIQUE,
            executor_id TEXT,
            payload TEXT,
            result TEXT,
            error TEXT,
            status TEXT DEFAULT 'PENDING',
            executed_at TEXT NOT NULL,
            completed_at TEXT,
            FOREIGN KEY (action_id) REFERENCES actions(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_action_executions_action ON action_executions(action_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_action_executions_idempotency ON action_executions(idempotency_key)")

    # ========================================================================
    # USER AUTHENTICATION TABLES
    # ========================================================================

    # Create users table for authentication
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT DEFAULT 'agent',
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT,
            last_login TEXT
        )
    """)
    

    # Create indexes for users table
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_role ON users(role)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_is_active ON users(is_active)")

    # ========================================================================
    # LEADS MODULE TABLES
    # ========================================================================

    # Create leads table - core lead entity
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            id TEXT PRIMARY KEY,
            full_name TEXT,
            phone TEXT NOT NULL,
            phone_normalized TEXT NOT NULL,
            whatsapp_enabled INTEGER DEFAULT 0,
            email TEXT,
            email_normalized TEXT,
            company TEXT,
            city TEXT,
            country TEXT,
            source TEXT DEFAULT 'website_form',
            campaign TEXT,
            tags TEXT,
            notes TEXT,
            status TEXT DEFAULT 'new',
            stage_reason TEXT,
            owner_id INTEGER,
            last_contacted_at TEXT,
            next_followup_at TEXT,
            use_case TEXT,
            timeline TEXT DEFAULT 'unknown',
            budget_range TEXT,
            decision_maker TEXT DEFAULT 'unknown',
            score INTEGER,
            external_id TEXT,
            external_source TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (owner_id) REFERENCES users(id),
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    # Create indexes for leads table
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_phone_normalized ON leads(phone_normalized)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_email_normalized ON leads(email_normalized)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_source ON leads(source)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_owner_id ON leads(owner_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_created_at ON leads(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_last_contacted_at ON leads(last_contacted_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_next_followup_at ON leads(next_followup_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_score ON leads(score)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_leads_external ON leads(external_id, external_source)")

    # Create lead_activities table - audit log
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lead_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id TEXT NOT NULL,
            activity_type TEXT NOT NULL,
            payload TEXT,
            created_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lead_activities_lead_id ON lead_activities(lead_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lead_activities_type ON lead_activities(activity_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lead_activities_created_at ON lead_activities(created_at)")

    # Create lead_import_jobs table - track import operations
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lead_import_jobs (
            id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            connector_name TEXT,
            file_name TEXT,
            strategy TEXT DEFAULT 'skip',
            status TEXT DEFAULT 'pending',
            total_rows INTEGER DEFAULT 0,
            imported INTEGER DEFAULT 0,
            updated INTEGER DEFAULT 0,
            skipped_duplicates INTEGER DEFAULT 0,
            failed INTEGER DEFAULT 0,
            error_message TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT,
            created_by INTEGER,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lead_import_jobs_status ON lead_import_jobs(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lead_import_jobs_created_at ON lead_import_jobs(created_at)")

    # Create lead_import_errors table - track row-level import errors
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lead_import_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL,
            row_number INTEGER,
            raw_data TEXT,
            error_message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (job_id) REFERENCES lead_import_jobs(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lead_import_errors_job_id ON lead_import_errors(job_id)")

    # Create lead_connector_configs table - store encrypted connector configs
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lead_connector_configs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            connector_name TEXT NOT NULL UNIQUE,
            auth_type TEXT NOT NULL,
            config_encrypted TEXT,
            is_connected INTEGER DEFAULT 0,
            last_sync_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_lead_connector_configs_name ON lead_connector_configs(connector_name)")

    # ========================================================================
    # LEADS ENGINE TABLES - Enhanced fields for orchestration
    # ========================================================================

    # Add enhanced fields to leads table for engine support
    lead_engine_columns = [
        ("consent_status", "TEXT DEFAULT 'pending'"),  # opted_in, opted_out, pending
        ("msg_attempts", "INTEGER DEFAULT 0"),
        ("call_attempts", "INTEGER DEFAULT 0"),
        ("last_msg_at", "TEXT"),
        ("last_call_at", "TEXT"),
        ("maturity_score", "REAL DEFAULT 0"),
        ("fit_score", "REAL DEFAULT 0"),
        ("intent_score", "REAL DEFAULT 0"),
        ("timing_score", "REAL DEFAULT 0"),
        ("reachability_score", "REAL DEFAULT 0"),
        ("authority_score", "REAL DEFAULT 0"),
        ("maturity_stage", "TEXT DEFAULT 'cold'"),  # cold, warming, warm, hot, converted
        ("assigned_playbook_id", "TEXT"),
        ("playbook_step", "INTEGER DEFAULT 0"),
        ("playbook_started_at", "TEXT"),
        ("next_action_type", "TEXT"),  # call, sms, whatsapp, email, wait, handoff
        ("next_action_at", "TEXT"),
        ("next_action_reason", "TEXT"),
        ("routing_pool", "TEXT"),  # pool assignment for routing
        ("sla_deadline_at", "TEXT"),
        ("sla_breached", "INTEGER DEFAULT 0"),
        ("handoff_status", "TEXT"),  # null, pending, accepted, rejected
        ("handoff_at", "TEXT"),
        ("handoff_to", "INTEGER"),  # user_id of sales rep
        ("quiet_hours_start", "TEXT"),  # per-lead quiet hours override
        ("quiet_hours_end", "TEXT"),
        ("timezone", "TEXT DEFAULT 'UTC'"),
    ]

    for col_name, col_def in lead_engine_columns:
        try:
            cursor.execute(f"ALTER TABLE leads ADD COLUMN {col_name} {col_def}")
            print(f"[OK] Added {col_name} column to leads table")
        except sqlite3.OperationalError:
            pass  # Column already exists

    # Create leads engine indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_consent_status ON leads(consent_status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_maturity_stage ON leads(maturity_stage)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_next_action_at ON leads(next_action_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_sla_deadline ON leads(sla_deadline_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_handoff_status ON leads(handoff_status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_routing_pool ON leads(routing_pool)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_playbook ON leads(assigned_playbook_id)")

    # Create playbooks table - maturation sequences
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS playbooks (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            trigger_conditions TEXT,
            is_active INTEGER DEFAULT 1,
            priority INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_playbooks_active ON playbooks(is_active)")

    # Create playbook_steps table - individual steps in a playbook
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS playbook_steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            playbook_id TEXT NOT NULL,
            step_order INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            channel TEXT,
            template_id TEXT,
            delay_minutes INTEGER DEFAULT 0,
            delay_type TEXT DEFAULT 'fixed',
            conditions TEXT,
            fallback_action TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (playbook_id) REFERENCES playbooks(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_playbook_steps_playbook ON playbook_steps(playbook_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_playbook_steps_order ON playbook_steps(playbook_id, step_order)")

    # Create routing_rules table - lead assignment rules
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS routing_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            priority INTEGER DEFAULT 0,
            conditions TEXT NOT NULL,
            action_type TEXT NOT NULL,
            action_params TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_routing_rules_active ON routing_rules(is_active)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_routing_rules_priority ON routing_rules(priority)")

    # Create sla_configs table - SLA definitions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sla_configs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            conditions TEXT,
            response_time_minutes INTEGER NOT NULL,
            escalation_time_minutes INTEGER,
            escalation_to TEXT,
            auto_reassign INTEGER DEFAULT 0,
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sla_configs_active ON sla_configs(is_active)")

    # Create assets table - templates, objections, scripts
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS assets (
            id TEXT PRIMARY KEY,
            asset_type TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT,
            content TEXT NOT NULL,
            language TEXT DEFAULT 'en',
            channel TEXT,
            tags TEXT,
            variables TEXT,
            is_active INTEGER DEFAULT 1,
            usage_count INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_type ON assets(asset_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_channel ON assets(channel)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_active ON assets(is_active)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_language ON assets(language)")

    # Create handoffs table - sales inbox
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS handoffs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id TEXT NOT NULL,
            from_user_id INTEGER,
            to_user_id INTEGER,
            status TEXT DEFAULT 'pending',
            priority TEXT DEFAULT 'medium',
            reason TEXT,
            context TEXT,
            notes TEXT,
            accepted_at TEXT,
            rejected_at TEXT,
            rejection_reason TEXT,
            sla_deadline_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE,
            FOREIGN KEY (from_user_id) REFERENCES users(id),
            FOREIGN KEY (to_user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_handoffs_lead ON handoffs(lead_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_handoffs_to_user ON handoffs(to_user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_handoffs_status ON handoffs(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_handoffs_created ON handoffs(created_at)")

    # Create lead_engine_runs table - audit log for engine decisions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lead_engine_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id TEXT NOT NULL,
            run_type TEXT NOT NULL,
            input_state TEXT,
            decision TEXT,
            output_action TEXT,
            llm_prompt TEXT,
            llm_response TEXT,
            policy_checks TEXT,
            execution_ms INTEGER,
            error TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_engine_runs_lead ON lead_engine_runs(lead_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_engine_runs_type ON lead_engine_runs(run_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_engine_runs_created ON lead_engine_runs(created_at)")

    # Create quiet_hours_config table - global quiet hours settings
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quiet_hours_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            country TEXT,
            timezone TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            days_of_week TEXT DEFAULT '0,1,2,3,4,5,6',
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quiet_hours_country ON quiet_hours_config(country)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quiet_hours_active ON quiet_hours_config(is_active)")

    # Create attempt_limits_config table - channel attempt limits
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS attempt_limits_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel TEXT NOT NULL,
            max_attempts_per_day INTEGER DEFAULT 3,
            max_attempts_total INTEGER DEFAULT 10,
            cooldown_minutes INTEGER DEFAULT 60,
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_attempt_limits_channel ON attempt_limits_config(channel)")

    conn.commit()
    conn.close()
    print("[OK] Database initialized")


class CallDB:
    """Database operations for calls"""
    
    @staticmethod
    def create_call(call_sid: str, stream_sid: str = "", call_type: str = "outbound",
                    script_id: str = None, customer_phone: str = None, 
                    customer_name: str = None):
        """Create a new call record"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        start_time = datetime.utcnow().isoformat()
        
        cursor.execute("""
            INSERT OR REPLACE INTO calls 
            (call_sid, stream_sid, call_type, script_id, customer_phone, customer_name, start_time)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (call_sid, stream_sid, call_type, script_id, customer_phone, customer_name, start_time))
        
        conn.commit()
        conn.close()
        
        print(f"📝 Call created: {call_sid}")
    
    @staticmethod
    def end_call(call_sid: str, outcome: str = None, interested: bool = None,
                 metadata: dict = None, sentiment: str = None, sentiment_score: float = None):
        """End a call and update duration with optional metadata and sentiment"""
        import json

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        end_time = datetime.utcnow().isoformat()

        # Merge metadata with any existing metadata to avoid overwriting
        merged_meta = {}
        cursor.execute("SELECT metadata FROM calls WHERE call_sid = ?", (call_sid,))
        row = cursor.fetchone()
        if row and row[0]:
            try:
                merged_meta = json.loads(row[0]) or {}
            except Exception:
                merged_meta = {}
        if metadata:
            merged_meta.update(metadata)

        metadata_json = json.dumps(merged_meta) if merged_meta else None

        cursor.execute("""
            UPDATE calls
            SET end_time = ?, outcome = ?, interested = ?, metadata = ?, sentiment = ?, sentiment_score = ?
            WHERE call_sid = ?
        """, (end_time, outcome, interested, metadata_json, sentiment, sentiment_score, call_sid))

        # Calculate duration
        cursor.execute("""
            UPDATE calls
            SET duration = CAST((julianday(end_time) - julianday(start_time)) * 86400 AS INTEGER)
            WHERE call_sid = ?
        """, (call_sid,))

        conn.commit()
        conn.close()

        print(f"[OK] Call ended: {call_sid}, outcome={outcome}, interested={interested}, sentiment={sentiment}")

    @staticmethod
    def update_call_analysis(call_sid: str, outcome: str = None, interested: bool = None,
                             sentiment: str = None, sentiment_score: float = None,
                             metadata: dict = None):
        """Update analytics fields without modifying end_time/duration."""
        import json

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT outcome, interested, sentiment, sentiment_score, metadata FROM calls WHERE call_sid = ?", (call_sid,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return

        current_outcome, current_interested, current_sentiment, current_score, current_meta = row
        merged_meta = {}
        if current_meta:
            try:
                merged_meta = json.loads(current_meta)
            except Exception:
                merged_meta = {}
        if metadata:
            merged_meta.update(metadata)

        cursor.execute("""
            UPDATE calls
            SET outcome = ?, interested = ?, sentiment = ?, sentiment_score = ?, metadata = ?
            WHERE call_sid = ?
        """, (
            outcome if outcome is not None else current_outcome,
            interested if interested is not None else current_interested,
            sentiment if sentiment is not None else current_sentiment,
            sentiment_score if sentiment_score is not None else current_score,
            json.dumps(merged_meta) if merged_meta else None,
            call_sid
        ))

        conn.commit()
        conn.close()
    
    @staticmethod
    def save_message(call_sid: str, speaker: str, text: str, 
                     message_type: str = "text", metadata: dict = None):
        """Save a message to the database"""
        import json
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        timestamp = datetime.utcnow().isoformat()
        metadata_json = json.dumps(metadata) if metadata else None
        
        cursor.execute("""
            INSERT INTO messages (call_sid, speaker, message_text, message_type, metadata, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (call_sid, speaker, text, message_type, metadata_json, timestamp))
        
        conn.commit()
        conn.close()
    
    @staticmethod
    def get_call(call_sid: str) -> dict:
        """Get a call by SID"""
        import json
        
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM calls WHERE call_sid = ?", (call_sid,))
        row = cursor.fetchone()
        
        conn.close()
        
        if row:
            call = dict(row)
            # Parse metadata JSON
            if call.get('metadata'):
                try:
                    call['metadata'] = json.loads(call['metadata'])
                except:
                    pass
            return call
        return None
    
    @staticmethod
    def get_messages(call_sid: str) -> list:
        """Get all messages for a call"""
        import json
        
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM messages 
            WHERE call_sid = ? 
            ORDER BY timestamp
        """, (call_sid,))
        
        rows = cursor.fetchall()
        conn.close()
        
        messages = []
        for row in rows:
            msg = dict(row)
            # Parse metadata JSON
            if msg.get('metadata'):
                try:
                    msg['metadata'] = json.loads(msg['metadata'])
                except:
                    pass
            messages.append(msg)
        
        return messages
    
    @staticmethod
    def get_recent_calls(limit: int = 20) -> list:
        """Get recent calls"""
        import json
        
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM calls 
            ORDER BY start_time DESC 
            LIMIT ?
        """, (limit,))
        
        rows = cursor.fetchall()
        conn.close()
        
        calls = []
        for row in rows:
            call = dict(row)
            # Parse metadata JSON
            if call.get('metadata'):
                try:
                    call['metadata'] = json.loads(call['metadata'])
                except:
                    pass
            calls.append(call)
        
        return calls
    
    @staticmethod
    def get_call_stats() -> dict:
        """Get call statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Total calls
        cursor.execute("SELECT COUNT(*) FROM calls")
        total_calls = cursor.fetchone()[0]
        
        # Interested count
        cursor.execute("SELECT COUNT(*) FROM calls WHERE interested = 1")
        interested = cursor.fetchone()[0]
        
        # Average duration
        cursor.execute("SELECT AVG(duration) FROM calls WHERE duration IS NOT NULL")
        avg_duration = cursor.fetchone()[0] or 0
        
        # Total duration
        cursor.execute("SELECT SUM(duration) FROM calls WHERE duration IS NOT NULL")
        total_duration = cursor.fetchone()[0] or 0
        
        # Today's calls
        today = datetime.utcnow().date().isoformat()
        cursor.execute("SELECT COUNT(*) FROM calls WHERE start_time LIKE ?", (f"{today}%",))
        today_calls = cursor.fetchone()[0]
        
        # Success rate
        success_rate = (interested / total_calls * 100) if total_calls > 0 else 0
        
        conn.close()
        
        return {
            "total_calls": total_calls,
            "interested": interested,
            "avg_duration": round(avg_duration, 1),
            "total_duration": total_duration,
            "today": today_calls,
            "success_rate": round(success_rate, 1)
        }

    # ========================================================================
    # CUSTOMER LIST METHODS
    # ========================================================================

    @staticmethod
    def create_customer_list(name: str, description: str = None,
                              language: str = "en", script_id: str = None) -> dict:
        """Create a new customer list"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        created_at = datetime.utcnow().isoformat()

        cursor.execute("""
            INSERT INTO customer_lists (name, description, language, script_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (name, description, language, script_id, created_at, created_at))

        list_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return {
            "id": list_id,
            "name": name,
            "description": description,
            "language": language,
            "script_id": script_id,
            "customer_count": 0,
            "status": "active",
            "created_at": created_at
        }

    @staticmethod
    def get_all_customer_lists() -> list:
        """Get all customer lists with accurate customer counts"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                cl.id,
                cl.name,
                cl.description,
                cl.language,
                cl.script_id,
                cl.status,
                cl.created_at,
                cl.updated_at,
                (SELECT COUNT(*) FROM customers WHERE list_id = cl.id) as customer_count
            FROM customer_lists cl
            ORDER BY cl.created_at DESC
        """)

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def get_customer_list(list_id: int) -> dict:
        """Get customer list by ID with accurate customer count"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                cl.id,
                cl.name,
                cl.description,
                cl.language,
                cl.script_id,
                cl.status,
                cl.created_at,
                cl.updated_at,
                (SELECT COUNT(*) FROM customers WHERE list_id = cl.id) as customer_count
            FROM customer_lists cl
            WHERE cl.id = ?
        """, (list_id,))

        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    @staticmethod
    def update_customer_list(list_id: int, **kwargs) -> bool:
        """Update customer list fields"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        fields = []
        values = []
        for key, value in kwargs.items():
            if key in ['name', 'description', 'language', 'script_id', 'status']:
                fields.append(f"{key} = ?")
                values.append(value)

        if not fields:
            return False

        fields.append("updated_at = ?")
        values.append(datetime.utcnow().isoformat())
        values.append(list_id)

        query = f"UPDATE customer_lists SET {', '.join(fields)} WHERE id = ?"
        cursor.execute(query, values)

        conn.commit()
        affected = cursor.rowcount
        conn.close()

        return affected > 0

    @staticmethod
    def delete_customer_list(list_id: int) -> bool:
        """Delete customer list (customers remain but list_id becomes NULL)"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Remove list association from customers
        cursor.execute("UPDATE customers SET list_id = NULL WHERE list_id = ?", (list_id,))

        # Delete the list
        cursor.execute("DELETE FROM customer_lists WHERE id = ?", (list_id,))

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        return affected > 0

    @staticmethod
    def get_customers_by_list(list_id: int) -> list:
        """Get all customers in a specific list"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM customers
            WHERE list_id = ?
            ORDER BY created_at DESC
        """, (list_id,))

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def get_customers_without_list() -> list:
        """Get customers not assigned to any list"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM customers
            WHERE list_id IS NULL
            ORDER BY created_at DESC
        """)

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def assign_customers_to_list(customer_ids: list, list_id: int) -> int:
        """Assign multiple customers to a list"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        placeholders = ','.join('?' * len(customer_ids))
        cursor.execute(f"""
            UPDATE customers
            SET list_id = ?, updated_at = ?
            WHERE id IN ({placeholders})
        """, [list_id, datetime.utcnow().isoformat()] + customer_ids)

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        return affected

    @staticmethod
    def remove_customers_from_list(customer_ids: list) -> int:
        """Remove customers from their list (set list_id to NULL)"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        placeholders = ','.join('?' * len(customer_ids))
        cursor.execute(f"""
            UPDATE customers
            SET list_id = NULL, updated_at = ?
            WHERE id IN ({placeholders})
        """, [datetime.utcnow().isoformat()] + customer_ids)

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        return affected

    # ========================================================================
    # CUSTOMER METHODS
    # ========================================================================

    @staticmethod
    def create_customer(name: str, phone: str, email: str = None,
                        company: str = None, language: str = "en",
                        notes: str = None, list_id: int = None) -> dict:
        """Create a new customer"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        created_at = datetime.utcnow().isoformat()

        cursor.execute("""
            INSERT INTO customers (list_id, name, phone, email, company, language, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (list_id, name, phone, email, company, language, notes, created_at, created_at))

        customer_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return {
            "id": customer_id,
            "list_id": list_id,
            "name": name,
            "phone": phone,
            "email": email,
            "company": company,
            "language": language,
            "notes": notes,
            "status": "pending",
            "created_at": created_at
        }

    @staticmethod
    def get_all_customers() -> list:
        """Get all customers"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM customers ORDER BY created_at DESC
        """)

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def get_customer(customer_id: int) -> dict:
        """Get customer by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM customers WHERE id = ?", (customer_id,))
        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    @staticmethod
    def update_customer(customer_id: int, **kwargs) -> bool:
        """Update customer fields"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Build dynamic update query
        fields = []
        values = []
        for key, value in kwargs.items():
            if key in ['name', 'phone', 'email', 'company', 'language', 'status', 'notes', 'list_id']:
                fields.append(f"{key} = ?")
                values.append(value)

        if not fields:
            return False

        fields.append("updated_at = ?")
        values.append(datetime.utcnow().isoformat())
        values.append(customer_id)

        query = f"UPDATE customers SET {', '.join(fields)} WHERE id = ?"
        cursor.execute(query, values)

        conn.commit()
        affected = cursor.rowcount
        conn.close()

        return affected > 0

    @staticmethod
    def delete_customer(customer_id: int) -> bool:
        """Delete customer by ID"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM customers WHERE id = ?", (customer_id,))

        conn.commit()
        affected = cursor.rowcount
        conn.close()

        return affected > 0

    @staticmethod
    def bulk_create_customers(customers: list, list_id: int = None) -> int:
        """Bulk create customers from list"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        created_at = datetime.utcnow().isoformat()
        count = 0

        for c in customers:
            if c.get('name') and c.get('phone'):
                cursor.execute("""
                    INSERT INTO customers (list_id, name, phone, email, company, language, notes, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    list_id,
                    c.get('name', '').strip(),
                    c.get('phone', '').strip(),
                    c.get('email', '').strip(),
                    c.get('company', '').strip(),
                    c.get('language', 'en').strip() or 'en',
                    c.get('notes', ''),
                    created_at,
                    created_at
                ))
                count += 1

        conn.commit()
        conn.close()

        return count

    @staticmethod
    def clear_all_customers() -> int:
        """Delete all customers"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM customers")
        count = cursor.fetchone()[0]

        cursor.execute("DELETE FROM customers")

        conn.commit()
        conn.close()

        return count

    @staticmethod
    def update_customer_call_status(customer_id: int, call_sid: str = None):
        """Update customer after a call"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE customers
            SET last_called_at = ?, call_count = call_count + 1, updated_at = ?
            WHERE id = ?
        """, (datetime.utcnow().isoformat(), datetime.utcnow().isoformat(), customer_id))

        conn.commit()
        conn.close()

    @staticmethod
    def update_customer_call_count_by_phone(phone: str) -> bool:
        """
        Update customer call count by phone number.
        Returns True if customer found and updated, False otherwise.
        """
        if not phone:
            return False

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Normalize phone number for matching (remove spaces, dashes)
        phone_normalized = phone.replace(" ", "").replace("-", "")

        cursor.execute("""
            UPDATE customers
            SET last_called_at = ?, call_count = call_count + 1, updated_at = ?
            WHERE REPLACE(REPLACE(phone, ' ', ''), '-', '') = ?
        """, (datetime.utcnow().isoformat(), datetime.utcnow().isoformat(), phone_normalized))

        updated = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return updated

    @staticmethod
    def update_customer_status_by_phone(phone: str, status: str) -> bool:
        """Update customer status by phone number"""
        if not phone or not status:
            return False

        allowed_statuses = {"pending", "called", "interested", "not_interested", "active", "inactive"}
        if status not in allowed_statuses:
            return False

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        phone_normalized = phone.replace(" ", "").replace("-", "")

        cursor.execute("""
            UPDATE customers
            SET status = ?, updated_at = ?
            WHERE REPLACE(REPLACE(phone, ' ', ''), '-', '') = ?
        """, (status, datetime.utcnow().isoformat(), phone_normalized))

        updated = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return updated

    @staticmethod
    def get_customer_by_phone(phone: str) -> dict:
        """Get customer by phone number"""
        if not phone:
            return None

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        phone_normalized = phone.replace(" ", "").replace("-", "")

        cursor.execute("""
            SELECT * FROM customers
            WHERE REPLACE(REPLACE(phone, ' ', ''), '-', '') = ?
        """, (phone_normalized,))

        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    @staticmethod
    def get_customers_by_status(status: str) -> list:
        """Get customers by status"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM customers WHERE status = ? ORDER BY created_at DESC", (status,))
        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def get_customer_stats() -> dict:
        """Get customer statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM customers")
        total = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM customers WHERE status = 'pending'")
        pending = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM customers WHERE status = 'called'")
        called = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM customers WHERE status = 'interested'")
        interested = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM customers WHERE status = 'not_interested'")
        not_interested = cursor.fetchone()[0]

        conn.close()

        return {
            "total": total,
            "pending": pending,
            "called": called,
            "interested": interested,
            "not_interested": not_interested
        }

    # ========================================================================
    # BATCH CALL SCHEDULING METHODS
    # ========================================================================

    @staticmethod
    def create_call_batch(batch_id: str, name: str, script_id: str,
                          customer_ids: list, scheduled_time: str = None,
                          is_immediate: bool = False) -> dict:
        """Create a batch of scheduled calls"""
        import uuid

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        created_at = datetime.utcnow().isoformat()
        if not scheduled_time:
            scheduled_time = created_at

        # Create batch record
        cursor.execute("""
            INSERT INTO call_batches
            (batch_id, name, script_id, scheduled_time, is_immediate, total_calls, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (batch_id, name, script_id, scheduled_time, 1 if is_immediate else 0,
              len(customer_ids), created_at))

        # Get customer details and create scheduled calls
        for customer_id in customer_ids:
            cursor.execute("SELECT id, name, phone FROM customers WHERE id = ?", (customer_id,))
            row = cursor.fetchone()
            if row:
                cursor.execute("""
                    INSERT INTO scheduled_calls
                    (batch_id, customer_id, customer_name, customer_phone, script_id,
                     scheduled_time, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """, (batch_id, row[0], row[1], row[2], script_id, scheduled_time, created_at))

        conn.commit()
        conn.close()

        return {
            "batch_id": batch_id,
            "name": name,
            "script_id": script_id,
            "scheduled_time": scheduled_time,
            "is_immediate": is_immediate,
            "total_calls": len(customer_ids),
            "status": "pending"
        }

    @staticmethod
    def get_all_batches() -> list:
        """Get all call batches"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM call_batches ORDER BY created_at DESC
        """)

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def get_batch(batch_id: str) -> dict:
        """Get batch by ID"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM call_batches WHERE batch_id = ?", (batch_id,))
        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    @staticmethod
    def get_batch_calls(batch_id: str) -> list:
        """Get all scheduled calls for a batch"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM scheduled_calls
            WHERE batch_id = ?
            ORDER BY id
        """, (batch_id,))

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def get_pending_scheduled_calls(before_time: str = None) -> list:
        """Get pending scheduled calls that should be executed"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if before_time:
            cursor.execute("""
                SELECT sc.*, cb.is_immediate
                FROM scheduled_calls sc
                JOIN call_batches cb ON sc.batch_id = cb.batch_id
                WHERE sc.status = 'pending'
                AND (cb.is_immediate = 1 OR sc.scheduled_time <= ?)
                ORDER BY sc.scheduled_time
            """, (before_time,))
        else:
            cursor.execute("""
                SELECT sc.*, cb.is_immediate
                FROM scheduled_calls sc
                JOIN call_batches cb ON sc.batch_id = cb.batch_id
                WHERE sc.status = 'pending' AND cb.is_immediate = 1
                ORDER BY sc.id
            """)

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    @staticmethod
    def update_scheduled_call(call_id: int, status: str, call_sid: str = None,
                               error_message: str = None):
        """Update a scheduled call status"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        executed_at = datetime.utcnow().isoformat() if status in ['completed', 'failed'] else None

        cursor.execute("""
            UPDATE scheduled_calls
            SET status = ?, call_sid = ?, error_message = ?, executed_at = ?
            WHERE id = ?
        """, (status, call_sid, error_message, executed_at, call_id))

        # Update batch counters
        cursor.execute("SELECT batch_id FROM scheduled_calls WHERE id = ?", (call_id,))
        row = cursor.fetchone()
        if row:
            batch_id = row[0]
            if status == 'completed':
                cursor.execute("""
                    UPDATE call_batches
                    SET completed_calls = completed_calls + 1,
                        successful_calls = successful_calls + 1
                    WHERE batch_id = ?
                """, (batch_id,))
            elif status == 'failed':
                cursor.execute("""
                    UPDATE call_batches
                    SET completed_calls = completed_calls + 1,
                        failed_calls = failed_calls + 1
                    WHERE batch_id = ?
                """, (batch_id,))

            # Check if batch is complete
            cursor.execute("""
                SELECT total_calls, completed_calls FROM call_batches WHERE batch_id = ?
            """, (batch_id,))
            batch_row = cursor.fetchone()
            if batch_row and batch_row[0] == batch_row[1]:
                cursor.execute("""
                    UPDATE call_batches
                    SET status = 'completed', completed_at = ?
                    WHERE batch_id = ?
                """, (datetime.utcnow().isoformat(), batch_id))

        conn.commit()
        conn.close()

    @staticmethod
    def start_batch(batch_id: str):
        """Mark batch as started"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE call_batches
            SET status = 'running', started_at = ?
            WHERE batch_id = ?
        """, (datetime.utcnow().isoformat(), batch_id))

        conn.commit()
        conn.close()

    @staticmethod
    def cancel_batch(batch_id: str) -> int:
        """Cancel all pending calls in a batch"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE scheduled_calls
            SET status = 'cancelled'
            WHERE batch_id = ? AND status = 'pending'
        """, (batch_id,))

        cancelled = cursor.rowcount

        cursor.execute("""
            UPDATE call_batches
            SET status = 'cancelled'
            WHERE batch_id = ?
        """, (batch_id,))

        conn.commit()
        conn.close()

        return cancelled

    @staticmethod
    def delete_batch(batch_id: str) -> bool:
        """Delete a batch and its scheduled calls"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM scheduled_calls WHERE batch_id = ?", (batch_id,))
        cursor.execute("DELETE FROM call_batches WHERE batch_id = ?", (batch_id,))

        affected = cursor.rowcount
        conn.commit()
        conn.close()

        return affected > 0

    @staticmethod
    def get_batch_stats() -> dict:
        """Get batch scheduling statistics"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM call_batches")
        total_batches = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM call_batches WHERE status = 'pending'")
        pending_batches = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM call_batches WHERE status = 'running'")
        running_batches = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM call_batches WHERE status = 'completed'")
        completed_batches = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM scheduled_calls WHERE status = 'pending'")
        pending_calls = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM scheduled_calls WHERE status = 'calling'")
        calling_calls = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM scheduled_calls WHERE status = 'completed'")
        completed_calls = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM scheduled_calls WHERE status = 'failed'")
        failed_calls = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM scheduled_calls WHERE status = 'cancelled'")
        cancelled_calls = cursor.fetchone()[0]

        conn.close()

        return {
            "total_batches": total_batches,
            "pending_batches": pending_batches,
            "running_batches": running_batches,
            "completed_batches": completed_batches,
            "pending_calls": pending_calls,
            "calling_calls": calling_calls,
            "completed_calls": completed_calls,
            "failed_calls": failed_calls,
            "cancelled_calls": cancelled_calls
        }

    # ========================================================================
    # REPORT METHODS
    # ========================================================================

    @staticmethod
    def get_calls_report(start_date: str, end_date: str,
                         outcome_filter: str = None,
                         script_filter: str = None) -> list:
        """
        Get detailed call report for date range.

        Args:
            start_date: Start date in ISO format (YYYY-MM-DD)
            end_date: End date in ISO format (YYYY-MM-DD)
            outcome_filter: Optional filter by outcome
            script_filter: Optional filter by script_id

        Returns:
            List of call records with full details and recommended actions
        """
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Build query with optional filters
        query = """
            SELECT
                c.id,
                c.call_sid,
                c.call_type,
                c.script_id,
                c.customer_phone,
                c.customer_name,
                c.start_time,
                c.end_time,
                c.duration,
                c.outcome,
                c.interested,
                c.sentiment,
                c.sentiment_score,
                c.metadata
            FROM calls c
            WHERE c.start_time >= ? AND c.start_time < ?
        """
        params = [start_date, end_date + "T23:59:59"]

        if outcome_filter:
            query += " AND c.outcome = ?"
            params.append(outcome_filter)

        if script_filter:
            query += " AND c.script_id = ?"
            params.append(script_filter)

        query += " ORDER BY c.start_time DESC"

        cursor.execute(query, params)
        rows = cursor.fetchall()

        reports = []
        for row in rows:
            call = dict(row)

            # Parse metadata
            metadata = {}
            if call.get('metadata'):
                try:
                    metadata = json.loads(call['metadata'])
                except:
                    pass

            # Get message count for this call
            cursor.execute(
                "SELECT COUNT(*) FROM messages WHERE call_sid = ?",
                (call['call_sid'],)
            )
            message_count = cursor.fetchone()[0]

            # Get last stage reached
            cursor.execute("""
                SELECT metadata FROM messages
                WHERE call_sid = ?
                ORDER BY timestamp DESC LIMIT 1
            """, (call['call_sid'],))
            last_msg = cursor.fetchone()
            last_stage = "UNKNOWN"
            if last_msg and last_msg[0]:
                try:
                    msg_meta = json.loads(last_msg[0])
                    last_stage = msg_meta.get('stage', 'UNKNOWN')
                except:
                    pass
            if last_stage == "UNKNOWN" and metadata.get("provider") == "convai":
                last_stage = "Conversation"

            # Get conversation messages for context analysis
            cursor.execute("""
                SELECT speaker, message_text FROM messages
                WHERE call_sid = ?
                ORDER BY timestamp ASC
            """, (call['call_sid'],))
            messages = [{"role": row[0], "content": row[1]} for row in cursor.fetchall()]

            # Load script configuration for dynamic analysis
            script_config = CallDB._load_script_config(call.get('script_id'))

            # Analyze conversation for context-based actions (using script-specific keywords)
            conversation_context = CallDB._analyze_conversation(messages, script_config)

            # Determine recommended actions based on outcome, sentiment, AND conversation
            recommended_actions = CallDB._get_recommended_actions(
                outcome=call.get('outcome'),
                interested=call.get('interested'),
                sentiment=call.get('sentiment'),
                last_stage=last_stage,
                conversation_context=conversation_context,
                script_config=script_config
            )

            # Extract costs from metadata
            costs = metadata.get('costs', {})

            reports.append({
                "call_id": call['id'],
                "call_sid": call['call_sid'],
                "call_type": call['call_type'] or 'outbound',
                "date_time": call['start_time'],
                "end_time": call['end_time'],
                "duration_seconds": call['duration'],
                "duration_formatted": CallDB._format_duration(call['duration']),
                "customer": {
                    "name": call['customer_name'],
                    "phone": call['customer_phone']
                },
                "agent": {
                    "script_id": call['script_id'],
                    "script_name": script_config.get("description", call['script_id']) if script_config else call['script_id'],
                    "company": script_config.get("agent", {}).get("company", "") if script_config else "",
                    "agent_name": script_config.get("agent", {}).get("name", "") if script_config else ""
                },
                "outcome": call['outcome'] or 'unknown',
                "interested": bool(call['interested']) if call['interested'] is not None else None,
                "sentiment": {
                    "label": call['sentiment'] or 'neutral',
                    "score": call['sentiment_score']
                },
                "conversation": {
                    "message_count": message_count,
                    "last_stage": last_stage,
                    "services_discussed": conversation_context.get("services_mentioned", []),
                    "topics_discussed": conversation_context.get("topics_discussed", []),
                    "timeline": conversation_context.get("timeline"),
                    "objections_raised": conversation_context.get("objections", []),
                    "key_points": conversation_context.get("key_points", []),
                    "customer_questions": conversation_context.get("questions_asked", [])[:5]
                },
                "costs": {
                    "whisper": costs.get('whisper', 0),
                    "gpt": costs.get('gpt', 0),
                    "tts": costs.get('tts', 0),
                    "total": costs.get('total', 0)
                },
                "recommended_actions": recommended_actions
            })

        conn.close()
        return reports

    @staticmethod
    def _load_script_config(script_id: str) -> dict:
        """
        Load script configuration from JSON file.
        Returns script config dict or empty dict if not found.
        """
        import os
        import json as json_module

        if not script_id:
            return {}

        # Try different possible script file paths
        script_paths = [
            f"scripts/{script_id}.json",
            f"scripts/{script_id}",
            os.path.join(os.path.dirname(__file__), f"scripts/{script_id}.json"),
        ]

        for path in script_paths:
            if os.path.exists(path):
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        return json_module.load(f)
                except Exception as e:
                    print(f"Error loading script {path}: {e}")
                    return {}

        return {}

    @staticmethod
    def _get_script_service_keywords(script_config: dict) -> dict:
        """
        Extract service keywords from script configuration.
        Returns dict mapping service name to list of detection keywords.
        """
        service_keywords = {}

        if not script_config:
            return service_keywords

        # Extract from knowledge_base
        knowledge_base = script_config.get("knowledge_base", {})
        for key, value in knowledge_base.items():
            if key in ["company_experience", "pricing_response", "how_we_got_number",
                       "consultation_process", "website", "working_hours", "contact",
                       "locations", "meaning", "mission", "vision", "vision_2030"]:
                continue  # Skip non-service entries

            # Create keywords from the key and content
            service_name = key.replace("_", " ").title()
            keywords = [key.lower(), key.replace("_", " ").lower()]

            # Add keywords from description
            if isinstance(value, str):
                # Extract key terms from the description
                words = value.lower().split()
                for word in words:
                    if len(word) > 4 and word not in ["about", "their", "these", "those", "which", "where", "would"]:
                        if word not in keywords:
                            keywords.append(word)

            service_keywords[service_name.lower()] = keywords[:10]  # Limit keywords

        # Extract from services_list if available
        services_list = script_config.get("services_list", [])
        for service in services_list:
            service_lower = service.lower()
            if service_lower not in service_keywords:
                # Generate keywords from service name
                keywords = [service_lower]
                words = service_lower.replace("-", " ").replace("&", " ").split()
                keywords.extend([w for w in words if len(w) > 2])
                service_keywords[service_lower] = keywords

        # Extract from service_responses if available
        service_responses = script_config.get("service_responses", {})
        for key, value in service_responses.items():
            service_name = key.replace("_", " ").lower()
            if service_name not in service_keywords:
                keywords = [key.lower(), service_name]
                service_keywords[service_name] = keywords

        return service_keywords

    @staticmethod
    def _analyze_conversation(messages: list, script_config: dict = None) -> dict:
        """
        Analyze conversation messages to extract context for follow-up actions.
        Uses script-specific keywords when script_config is provided.

        Returns:
            dict with: services_mentioned, questions_asked, topics_discussed,
                       customer_needs, key_points, objections
        """
        context = {
            "services_mentioned": [],
            "questions_asked": [],
            "topics_discussed": [],
            "customer_needs": [],
            "key_points": [],
            "objections": [],
            "timeline": None,
            "script_id": script_config.get("script_id", "") if script_config else "",
            "company": script_config.get("agent", {}).get("company", "") if script_config else ""
        }

        # Get service keywords from script or use defaults
        if script_config:
            service_keywords = CallDB._get_script_service_keywords(script_config)
        else:
            # Fallback to generic keywords
            service_keywords = {
                "consulting": ["consult", "advice", "advisory"],
                "services": ["service", "help", "support"]
            }

        # Objection keywords (universal across scripts)
        objection_keywords = {
            "pricing": ["expensive", "cost", "price", "budget", "afford", "how much"],
            "timing": ["busy", "not now", "later", "call back", "bad time"],
            "competitor": ["already have", "using another", "current provider", "have someone"],
            "not_interested": ["not interested", "don't need", "no thanks", "no need"]
        }

        # Combine all messages into text for analysis
        customer_text = ""
        bot_text = ""

        for msg in messages:
            content = (msg.get("content") or "").lower()
            role = msg.get("role", "")

            if role == "customer":
                customer_text += " " + content

                # Check for questions
                if "?" in content or any(q in content for q in ["what", "how", "when", "where", "why", "can you", "do you"]):
                    context["questions_asked"].append(msg.get("content", ""))

            elif role == "bot":
                bot_text += " " + content

        # Detect services mentioned
        full_text = customer_text + " " + bot_text
        for service, keywords in service_keywords.items():
            if any(kw in full_text for kw in keywords):
                context["services_mentioned"].append(service)

        # Detect objections
        for objection_type, keywords in objection_keywords.items():
            if any(kw in customer_text for kw in keywords):
                context["objections"].append(objection_type)

        # Extract timeline mentions (universal)
        timeline_words = ["urgent", "asap", "immediately", "next week", "this month", "rush", "deadline", "soon"]
        for word in timeline_words:
            if word in customer_text:
                context["timeline"] = word
                break

        # Extract topics from script's qualification questions
        if script_config:
            flow = script_config.get("flow", {})
            qual_stage = flow.get("qualification") or flow.get("needs_discovery") or {}
            questions = qual_stage.get("questions", [])
            for q in questions:
                key = q.get("key", "")
                # Check if customer mentioned anything related to this question topic
                if key and key.lower() in customer_text:
                    context["topics_discussed"].append(key)

        # Generate key points summary (generic - works for any script)
        if context["services_mentioned"]:
            # Capitalize service names for display
            formatted_services = [s.title() for s in context["services_mentioned"][:5]]
            context["key_points"].append(f"Services discussed: {', '.join(formatted_services)}")

        if context["topics_discussed"]:
            formatted_topics = [t.replace("_", " ").title() for t in context["topics_discussed"][:3]]
            context["key_points"].append(f"Topics: {', '.join(formatted_topics)}")

        if context["timeline"]:
            context["key_points"].append(f"Timeline: {context['timeline']}")

        if context["objections"]:
            context["key_points"].append(f"Objections: {', '.join(context['objections'])}")

        return context

    @staticmethod
    def _get_recommended_actions(outcome: str, interested: bool,
                                  sentiment: str, last_stage: str,
                                  conversation_context: dict = None,
                                  script_config: dict = None) -> list:
        """
        Determine recommended follow-up actions based on outcome AND conversation.
        Fully generic - works with any script type.
        """
        actions = []
        context = conversation_context or {}
        services = context.get("services_mentioned", [])
        questions = context.get("questions_asked", [])
        objections = context.get("objections", [])
        topics = context.get("topics_discussed", [])
        timeline = context.get("timeline")

        # Get company name from script for personalized descriptions
        company = ""
        if script_config:
            company = script_config.get("agent", {}).get("company", "")

        # Determine base priority based on timeline urgency
        base_priority = "high" if timeline in ["urgent", "asap", "immediately", "rush", "deadline", "soon"] else "medium"

        # ============================================================
        # SERVICE-SPECIFIC ACTIONS (dynamically generated from discussed services)
        # ============================================================
        for service in services[:5]:  # Limit to top 5 services
            service_name = service.replace("_", " ").title()
            action_name = f"send_{service.replace(' ', '_').lower()}_info"
            actions.append({
                "action": action_name,
                "priority": base_priority,
                "description": f"Send detailed information about {service_name} services"
            })

        # ============================================================
        # TOPIC-SPECIFIC ACTIONS (from qualification questions)
        # ============================================================
        for topic in topics[:3]:  # Limit to top 3 topics
            topic_name = topic.replace("_", " ").title()
            actions.append({
                "action": f"followup_{topic.replace(' ', '_').lower()}",
                "priority": base_priority,
                "description": f"Follow up on {topic_name} discussion"
            })

        # ============================================================
        # OBJECTION-BASED ACTIONS (generic for any business)
        # ============================================================
        objection_actions = {
            "pricing": {
                "action": "send_pricing_info",
                "priority": "high",
                "description": "Send detailed pricing and value proposition"
            },
            "timing": {
                "action": "schedule_callback",
                "priority": "medium",
                "description": "Schedule callback at customer's preferred time"
            },
            "competitor": {
                "action": "send_comparison",
                "priority": "medium",
                "description": f"Send {company} advantages and comparison" if company else "Send service comparison and advantages"
            },
            "not_interested": {
                "action": "add_to_nurture",
                "priority": "low",
                "description": "Add to nurture campaign for future engagement"
            }
        }

        for objection in objections:
            if objection in objection_actions:
                actions.append(objection_actions[objection])

        # ============================================================
        # QUESTION-BASED ACTIONS (address customer questions)
        # ============================================================
        if questions and len(questions) > 0:
            for question in questions[:3]:
                q_lower = question.lower() if question else ""
                q_display = f"'{question[:50]}...'" if len(question) > 50 else f"'{question}'"

                if any(word in q_lower for word in ["price", "cost", "rate", "how much", "fee", "charge"]):
                    actions.append({
                        "action": "answer_pricing_question",
                        "priority": "high",
                        "description": f"Respond to pricing question: {q_display}"
                    })
                elif any(word in q_lower for word in ["how long", "time", "when", "duration", "timeline"]):
                    actions.append({
                        "action": "answer_timeline_question",
                        "priority": "medium",
                        "description": f"Respond to timeline question: {q_display}"
                    })
                elif any(word in q_lower for word in ["certified", "accredit", "license", "approved", "qualified"]):
                    actions.append({
                        "action": "send_credentials",
                        "priority": "medium",
                        "description": "Send certifications and credentials"
                    })
                elif any(word in q_lower for word in ["how", "what", "why", "explain"]):
                    actions.append({
                        "action": "send_detailed_info",
                        "priority": "medium",
                        "description": f"Provide detailed response to: {q_display}"
                    })

        # ============================================================
        # OUTCOME-BASED ACTIONS (generic for any business)
        # ============================================================
        if interested:
            if not services and not topics:
                actions.append({
                    "action": "schedule_followup_call",
                    "priority": "high",
                    "description": "Schedule follow-up call to discuss requirements"
                })
            actions.append({
                "action": "assign_representative",
                "priority": "high",
                "description": "Assign dedicated representative for this lead"
            })

        elif outcome == "not_interested":
            if "not_interested" not in objections:
                actions.append({
                    "action": "add_to_nurture",
                    "priority": "low",
                    "description": "Add to long-term nurture campaign"
                })

        elif outcome == "wrong_person":
            actions.append({
                "action": "find_correct_contact",
                "priority": "high",
                "description": "Research and find correct decision maker"
            })

        elif outcome in ["no_answer", "failed"]:
            actions.append({
                "action": "retry_call",
                "priority": "medium",
                "description": "Retry call at different time of day"
            })

        elif outcome == "callback_requested":
            actions.append({
                "action": "schedule_callback",
                "priority": "high",
                "description": "Schedule callback at customer's requested time"
            })

        # ============================================================
        # STAGE-SPECIFIC ACTIONS (generic stage names)
        # ============================================================
        discovery_stages = ["needs_discovery", "qualification", "QUALIFICATION"]
        presentation_stages = ["service_presentation", "conversion", "CONVERSION"]

        if last_stage and last_stage.lower() in [s.lower() for s in discovery_stages]:
            actions.append({
                "action": "complete_discovery",
                "priority": "medium",
                "description": "Call ended during discovery - complete assessment on next call"
            })
        elif last_stage and last_stage.lower() in [s.lower() for s in presentation_stages]:
            actions.append({
                "action": "send_proposal",
                "priority": "high",
                "description": "Customer reached presentation stage - send formal proposal"
            })

        # ============================================================
        # SENTIMENT-BASED ACTIONS
        # ============================================================
        if sentiment == "frustrated" and not any(a.get("action") == "manager_review" for a in actions):
            actions.insert(0, {
                "action": "manager_review",
                "priority": "urgent",
                "description": "REVIEW REQUIRED: Customer showed frustration during call"
            })

        # ============================================================
        # TIMELINE URGENCY ACTIONS
        # ============================================================
        if timeline in ["urgent", "asap", "immediately", "rush", "deadline"]:
            actions.insert(0, {
                "action": "expedite_response",
                "priority": "urgent",
                "description": f"URGENT: Customer needs {timeline} response - prioritize immediately"
            })

        # ============================================================
        # ENSURE AT LEAST ONE ACTION
        # ============================================================
        if not actions:
            actions.append({
                "action": "review_conversation",
                "priority": "low",
                "description": "Review conversation to determine appropriate next steps"
            })

        # Remove duplicate actions
        seen = set()
        unique_actions = []
        for action in actions:
            action_key = action.get("action", "")
            if action_key not in seen:
                seen.add(action_key)
                unique_actions.append(action)

        return unique_actions

    @staticmethod
    def _format_duration(seconds: int) -> str:
        """Format duration in seconds to MM:SS or HH:MM:SS"""
        if not seconds:
            return "00:00"

        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60

        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

    @staticmethod
    def get_report_summary(start_date: str, end_date: str) -> dict:
        """Get summary statistics for a date range"""
        import json

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        date_filter = (start_date, end_date + "T23:59:59")

        # Total calls
        cursor.execute(
            "SELECT COUNT(*) FROM calls WHERE start_time >= ? AND start_time < ?",
            date_filter
        )
        total_calls = cursor.fetchone()[0]

        # Interested count
        cursor.execute(
            "SELECT COUNT(*) FROM calls WHERE start_time >= ? AND start_time < ? AND interested = 1",
            date_filter
        )
        interested_count = cursor.fetchone()[0]

        # Not interested count
        cursor.execute(
            "SELECT COUNT(*) FROM calls WHERE start_time >= ? AND start_time < ? AND interested = 0",
            date_filter
        )
        not_interested_count = cursor.fetchone()[0]

        # Outcome breakdown
        cursor.execute("""
            SELECT outcome, COUNT(*) as count
            FROM calls
            WHERE start_time >= ? AND start_time < ?
            GROUP BY outcome
        """, date_filter)
        outcome_breakdown = {row[0] or 'unknown': row[1] for row in cursor.fetchall()}

        # Sentiment breakdown
        cursor.execute("""
            SELECT sentiment, COUNT(*) as count
            FROM calls
            WHERE start_time >= ? AND start_time < ?
            GROUP BY sentiment
        """, date_filter)
        sentiment_breakdown = {row[0] or 'unknown': row[1] for row in cursor.fetchall()}

        # Average duration
        cursor.execute(
            "SELECT AVG(duration) FROM calls WHERE start_time >= ? AND start_time < ? AND duration IS NOT NULL",
            date_filter
        )
        avg_duration = cursor.fetchone()[0] or 0

        # Total duration
        cursor.execute(
            "SELECT SUM(duration) FROM calls WHERE start_time >= ? AND start_time < ? AND duration IS NOT NULL",
            date_filter
        )
        total_duration = cursor.fetchone()[0] or 0

        # Total costs
        cursor.execute(
            "SELECT metadata FROM calls WHERE start_time >= ? AND start_time < ?",
            date_filter
        )
        total_cost = 0
        for row in cursor.fetchall():
            if row[0]:
                try:
                    meta = json.loads(row[0])
                    total_cost += meta.get('costs', {}).get('total', 0)
                except:
                    pass

        # Calls by script
        cursor.execute("""
            SELECT script_id, COUNT(*) as count
            FROM calls
            WHERE start_time >= ? AND start_time < ?
            GROUP BY script_id
        """, date_filter)
        by_script = {row[0] or 'unknown': row[1] for row in cursor.fetchall()}

        # Calls by day
        cursor.execute("""
            SELECT DATE(start_time) as day, COUNT(*) as count
            FROM calls
            WHERE start_time >= ? AND start_time < ?
            GROUP BY DATE(start_time)
            ORDER BY day
        """, date_filter)
        by_day = [{"date": row[0], "count": row[1]} for row in cursor.fetchall()]

        conn.close()

        conversion_rate = (interested_count / total_calls * 100) if total_calls > 0 else 0

        return {
            "period": {
                "start_date": start_date,
                "end_date": end_date
            },
            "totals": {
                "calls": total_calls,
                "interested": interested_count,
                "not_interested": not_interested_count,
                "conversion_rate": round(conversion_rate, 2),
                "total_duration_seconds": total_duration,
                "total_duration_formatted": CallDB._format_duration(int(total_duration)),
                "avg_duration_seconds": round(avg_duration, 1),
                "total_cost": round(total_cost, 2)
            },
            "breakdown": {
                "by_outcome": outcome_breakdown,
                "by_sentiment": sentiment_breakdown,
                "by_script": by_script,
                "by_day": by_day
            },
            "action_summary": CallDB._get_action_summary(outcome_breakdown, interested_count)
        }

    @staticmethod
    def _get_action_summary(outcome_breakdown: dict, interested_count: int) -> dict:
        """Generate action summary counts"""
        return {
            "high_priority_followups": interested_count,
            "callbacks_needed": outcome_breakdown.get('callback_requested', 0),
            "retry_calls_needed": (
                outcome_breakdown.get('no_answer', 0) +
                outcome_breakdown.get('failed', 0) +
                outcome_breakdown.get('voicemail', 0)
            ),
            "contact_updates_needed": outcome_breakdown.get('wrong_person', 0),
            "reviews_needed": outcome_breakdown.get('error', 0)
        }


# ============================================================================
# ACTION HUB DATABASE OPERATIONS
# ============================================================================

class ActionDB:
    """Database operations for actions"""

    # Action types
    ACTION_TYPES = ['SEND_EMAIL', 'SEND_DOCUMENT', 'FOLLOWUP_CALL', 'ESCALATE', 'CREATE_TASK', 'OTHER']
    PRIORITIES = ['LOW', 'MEDIUM', 'HIGH']
    STATUSES = ['OPEN', 'IN_PROGRESS', 'DONE', 'CANCELED']

    @staticmethod
    def create_action(
        action_type: str,
        title: str,
        description: str = None,
        priority: str = 'MEDIUM',
        due_at: str = None,
        owner_id: str = None,
        confidence: float = 1.0,
        evidence: dict = None,
        customer_phone: str = None,
        customer_name: str = None,
        call_sids: list = None
    ) -> dict:
        """Create a new action and optionally link to calls"""
        import json

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()
        evidence_json = json.dumps(evidence) if evidence else None

        cursor.execute("""
            INSERT INTO actions
            (action_type, title, description, priority, status, due_at, owner_id,
             confidence, evidence, customer_phone, customer_name, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?)
        """, (action_type, title, description, priority, due_at, owner_id,
              confidence, evidence_json, customer_phone, customer_name, now, now))

        action_id = cursor.lastrowid

        # Link to calls if provided
        if call_sids:
            for call_sid in call_sids:
                try:
                    cursor.execute("""
                        INSERT INTO action_call_links (action_id, call_sid, created_at)
                        VALUES (?, ?, ?)
                    """, (action_id, call_sid, now))
                except sqlite3.IntegrityError:
                    pass  # Link already exists

        conn.commit()
        conn.close()

        return ActionDB.get_action(action_id)

    @staticmethod
    def get_action(action_id: int) -> dict:
        """Get action by ID with linked call IDs"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM actions WHERE id = ?", (action_id,))
        row = cursor.fetchone()

        if not row:
            conn.close()
            return None

        action = dict(row)

        # Parse evidence JSON
        if action.get('evidence'):
            try:
                action['evidence'] = json.loads(action['evidence'])
            except:
                pass

        # Get linked call IDs
        cursor.execute("""
            SELECT call_sid FROM action_call_links WHERE action_id = ?
        """, (action_id,))
        action['call_sids'] = [r[0] for r in cursor.fetchall()]

        conn.close()
        return action

    @staticmethod
    def list_actions(
        date: str = None,
        start_date: str = None,
        end_date: str = None,
        status: str = None,
        owner_id: str = None,
        action_type: str = None,
        priority: str = None,
        customer_phone: str = None,
        limit: int = 50,
        offset: int = 0,
        sort_by: str = 'created_at',
        sort_order: str = 'DESC'
    ) -> dict:
        """List actions with filters, pagination, and sorting"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Build WHERE clause
        conditions = []
        params = []

        # Date filtering
        if date == 'today':
            today = datetime.utcnow().date().isoformat()
            conditions.append("DATE(created_at) = ?")
            params.append(today)
        elif start_date and end_date:
            conditions.append("created_at >= ? AND created_at < ?")
            params.extend([start_date, end_date])
        elif start_date:
            conditions.append("created_at >= ?")
            params.append(start_date)
        elif end_date:
            conditions.append("created_at < ?")
            params.append(end_date)

        # Other filters
        if status:
            conditions.append("status = ?")
            params.append(status)
        if owner_id:
            conditions.append("owner_id = ?")
            params.append(owner_id)
        if action_type:
            conditions.append("action_type = ?")
            params.append(action_type)
        if priority:
            conditions.append("priority = ?")
            params.append(priority)
        if customer_phone:
            conditions.append("customer_phone = ?")
            params.append(customer_phone)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        # Validate sort_by
        valid_sort_fields = ['created_at', 'updated_at', 'due_at', 'priority', 'confidence', 'status']
        if sort_by not in valid_sort_fields:
            sort_by = 'created_at'
        sort_order = 'DESC' if sort_order.upper() == 'DESC' else 'ASC'

        # Get total count
        cursor.execute(f"SELECT COUNT(*) FROM actions WHERE {where_clause}", params)
        total = cursor.fetchone()[0]

        # Get paginated results
        query = f"""
            SELECT * FROM actions
            WHERE {where_clause}
            ORDER BY {sort_by} {sort_order}
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        actions = []
        for row in cursor.fetchall():
            action = dict(row)
            if action.get('evidence'):
                try:
                    action['evidence'] = json.loads(action['evidence'])
                except:
                    pass

            # Get linked call count (not full list for performance)
            cursor.execute("""
                SELECT COUNT(*) FROM action_call_links WHERE action_id = ?
            """, (action['id'],))
            action['call_count'] = cursor.fetchone()[0]

            actions.append(action)

        conn.close()

        return {
            "items": actions,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(actions) < total
        }

    @staticmethod
    def update_action(action_id: int, **kwargs) -> dict:
        """Update action fields"""
        import json

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        allowed_fields = ['status', 'owner_id', 'due_at', 'priority', 'notes', 'title', 'description']
        fields = []
        values = []

        for key, value in kwargs.items():
            if key in allowed_fields:
                fields.append(f"{key} = ?")
                values.append(value)

        if not fields:
            conn.close()
            return ActionDB.get_action(action_id)

        fields.append("updated_at = ?")
        values.append(datetime.utcnow().isoformat())
        values.append(action_id)

        query = f"UPDATE actions SET {', '.join(fields)} WHERE id = ?"
        cursor.execute(query, values)

        conn.commit()
        conn.close()

        return ActionDB.get_action(action_id)

    @staticmethod
    def delete_action(action_id: int) -> bool:
        """Delete an action"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("DELETE FROM actions WHERE id = ?", (action_id,))
        affected = cursor.rowcount

        conn.commit()
        conn.close()

        return affected > 0

    @staticmethod
    def link_call_to_action(action_id: int, call_sid: str) -> bool:
        """Link a call to an action"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        try:
            cursor.execute("""
                INSERT INTO action_call_links (action_id, call_sid, created_at)
                VALUES (?, ?, ?)
            """, (action_id, call_sid, datetime.utcnow().isoformat()))
            conn.commit()
            success = True
        except sqlite3.IntegrityError:
            success = False  # Link already exists or invalid FK

        conn.close()
        return success

    @staticmethod
    def get_calls_for_action(action_id: int) -> list:
        """Get all calls linked to an action with call details"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT c.*, acl.created_at as linked_at
            FROM calls c
            INNER JOIN action_call_links acl ON c.call_sid = acl.call_sid
            WHERE acl.action_id = ?
            ORDER BY c.start_time DESC
        """, (action_id,))

        calls = []
        for row in cursor.fetchall():
            call = dict(row)
            if call.get('metadata'):
                try:
                    call['metadata'] = json.loads(call['metadata'])
                except:
                    pass
            calls.append(call)

        conn.close()
        return calls

    @staticmethod
    def get_actions_for_call(call_sid: str) -> list:
        """Get all actions linked to a call"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT a.*
            FROM actions a
            INNER JOIN action_call_links acl ON a.id = acl.action_id
            WHERE acl.call_sid = ?
            ORDER BY a.created_at DESC
        """, (call_sid,))

        actions = []
        for row in cursor.fetchall():
            action = dict(row)
            if action.get('evidence'):
                try:
                    action['evidence'] = json.loads(action['evidence'])
                except:
                    pass
            actions.append(action)

        conn.close()
        return actions

    @staticmethod
    def find_similar_action(
        customer_phone: str,
        action_type: str,
        title_keywords: list = None,
        status: str = 'OPEN'
    ) -> dict:
        """Find similar open action for deduplication/merging"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Base query
        query = """
            SELECT * FROM actions
            WHERE customer_phone = ? AND action_type = ? AND status = ?
            ORDER BY created_at DESC
            LIMIT 1
        """
        cursor.execute(query, (customer_phone, action_type, status))
        row = cursor.fetchone()

        conn.close()

        if row:
            action = dict(row)
            if action.get('evidence'):
                try:
                    action['evidence'] = json.loads(action['evidence'])
                except:
                    pass
            return action
        return None

    # ========================================================================
    # ACTION EXECUTION METHODS
    # ========================================================================

    @staticmethod
    def create_execution(
        action_id: int,
        idempotency_key: str,
        executor_id: str = None,
        payload: dict = None
    ) -> dict:
        """Create an execution record (returns existing if idempotency_key matches)"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Check for existing execution with same idempotency key
        if idempotency_key:
            cursor.execute("""
                SELECT * FROM action_executions WHERE idempotency_key = ?
            """, (idempotency_key,))
            existing = cursor.fetchone()
            if existing:
                conn.close()
                exec_dict = dict(existing)
                if exec_dict.get('payload'):
                    try:
                        exec_dict['payload'] = json.loads(exec_dict['payload'])
                    except:
                        pass
                if exec_dict.get('result'):
                    try:
                        exec_dict['result'] = json.loads(exec_dict['result'])
                    except:
                        pass
                exec_dict['is_duplicate'] = True
                return exec_dict

        now = datetime.utcnow().isoformat()
        payload_json = json.dumps(payload) if payload else None

        cursor.execute("""
            INSERT INTO action_executions
            (action_id, idempotency_key, executor_id, payload, status, executed_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
        """, (action_id, idempotency_key, executor_id, payload_json, now))

        execution_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return ActionDB.get_execution(execution_id)

    @staticmethod
    def get_execution(execution_id: int) -> dict:
        """Get execution by ID"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM action_executions WHERE id = ?", (execution_id,))
        row = cursor.fetchone()

        conn.close()

        if row:
            exec_dict = dict(row)
            if exec_dict.get('payload'):
                try:
                    exec_dict['payload'] = json.loads(exec_dict['payload'])
                except:
                    pass
            if exec_dict.get('result'):
                try:
                    exec_dict['result'] = json.loads(exec_dict['result'])
                except:
                    pass
            return exec_dict
        return None

    @staticmethod
    def update_execution(
        execution_id: int,
        status: str,
        result: dict = None,
        error: str = None
    ) -> dict:
        """Update execution status and result"""
        import json

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        result_json = json.dumps(result) if result else None
        completed_at = datetime.utcnow().isoformat() if status in ['SUCCESS', 'FAILED'] else None

        cursor.execute("""
            UPDATE action_executions
            SET status = ?, result = ?, error = ?, completed_at = ?
            WHERE id = ?
        """, (status, result_json, error, completed_at, execution_id))

        conn.commit()
        conn.close()

        return ActionDB.get_execution(execution_id)

    @staticmethod
    def get_executions_for_action(action_id: int) -> list:
        """Get all executions for an action"""
        import json

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM action_executions
            WHERE action_id = ?
            ORDER BY executed_at DESC
        """, (action_id,))

        executions = []
        for row in cursor.fetchall():
            exec_dict = dict(row)
            if exec_dict.get('payload'):
                try:
                    exec_dict['payload'] = json.loads(exec_dict['payload'])
                except:
                    pass
            if exec_dict.get('result'):
                try:
                    exec_dict['result'] = json.loads(exec_dict['result'])
                except:
                    pass
            executions.append(exec_dict)

        conn.close()
        return executions

    @staticmethod
    def get_action_stats(date: str = None) -> dict:
        """Get action statistics with UI-friendly fields"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Date filter for main queries
        date_filter = ""
        params = []
        today_date = datetime.utcnow().date().isoformat()

        if date == 'today':
            date_filter = "WHERE DATE(created_at) = ?"
            params.append(today_date)

        # Total actions
        cursor.execute(f"SELECT COUNT(*) FROM actions {date_filter}", params)
        total = cursor.fetchone()[0]

        # By status
        cursor.execute(f"""
            SELECT status, COUNT(*) FROM actions {date_filter}
            GROUP BY status
        """, params)
        by_status = {row[0]: row[1] for row in cursor.fetchall()}

        # By type
        cursor.execute(f"""
            SELECT action_type, COUNT(*) FROM actions {date_filter}
            GROUP BY action_type
        """, params)
        by_type = {row[0]: row[1] for row in cursor.fetchall()}

        # By priority
        cursor.execute(f"""
            SELECT priority, COUNT(*) FROM actions {date_filter}
            GROUP BY priority
        """, params)
        by_priority = {row[0]: row[1] for row in cursor.fetchall()}

        # Overdue count
        now = datetime.utcnow().isoformat()
        cursor.execute("""
            SELECT COUNT(*) FROM actions
            WHERE due_at IS NOT NULL AND due_at < ? AND status IN ('OPEN', 'IN_PROGRESS')
        """, (now,))
        overdue = cursor.fetchone()[0]

        # High priority count (for UI stats cards)
        if date == 'today':
            cursor.execute("""
                SELECT COUNT(*) FROM actions
                WHERE priority = 'HIGH' AND DATE(created_at) = ?
            """, [today_date])
        else:
            cursor.execute("SELECT COUNT(*) FROM actions WHERE priority = 'HIGH'")
        high_priority = cursor.fetchone()[0]

        # Due today count
        cursor.execute("""
            SELECT COUNT(*) FROM actions
            WHERE DATE(due_at) = ? AND status IN ('OPEN', 'IN_PROGRESS')
        """, (today_date,))
        due_today = cursor.fetchone()[0]

        # Completed today count
        cursor.execute("""
            SELECT COUNT(*) FROM actions
            WHERE status = 'DONE' AND DATE(updated_at) = ?
        """, (today_date,))
        completed_today = cursor.fetchone()[0]

        conn.close()

        return {
            "total": total,
            "high_priority": high_priority,
            "due_today": due_today,
            "completed_today": completed_today,
            "overdue": overdue,
            "by_status": by_status,
            "by_type": by_type,
            "by_priority": by_priority
        }
