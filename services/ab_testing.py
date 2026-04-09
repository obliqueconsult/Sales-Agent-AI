# services/ab_testing.py
"""
Smart Script A/B Testing Service

Enables running controlled experiments to optimize call scripts:
- Create script variants with different messaging
- Automatically distribute calls across variants
- Track conversion metrics per variant
- Calculate statistical significance
- Auto-promote winning variants
"""

import os
import json
import math
import random
import logging
import sqlite3
from typing import Optional, Dict, List, Any, Tuple
from datetime import datetime
from pathlib import Path
from pydantic import BaseModel, Field
from enum import Enum

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "calls.db"


# ============================================================================
# SCHEMAS
# ============================================================================

class ExperimentStatus(str, Enum):
    """Status of an A/B test experiment"""
    DRAFT = "draft"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class VariantType(str, Enum):
    """Type of variant change"""
    OPENING_MESSAGE = "opening_message"
    OBJECTION_HANDLING = "objection_handling"
    CLOSING_TECHNIQUE = "closing_technique"
    TONE = "tone"
    FULL_SCRIPT = "full_script"


class Variant(BaseModel):
    """A single variant in an A/B test"""
    variant_id: str
    name: str  # "A", "B", "C", etc.
    description: str = ""
    variant_type: VariantType = VariantType.FULL_SCRIPT
    script_id: str  # Reference to the script file
    weight: float = 1.0  # Traffic allocation weight
    is_control: bool = False  # Is this the control/baseline variant?

    # Metrics (updated as calls complete)
    calls_count: int = 0
    conversions: int = 0
    conversion_rate: float = 0.0
    avg_duration: float = 0.0
    avg_sentiment: float = 0.0
    interested_count: int = 0
    not_interested_count: int = 0


class Experiment(BaseModel):
    """An A/B test experiment"""
    experiment_id: str
    name: str
    description: str = ""
    base_script_id: str  # Original script being tested
    variants: List[Variant] = Field(default_factory=list)
    status: ExperimentStatus = ExperimentStatus.DRAFT

    # Configuration
    min_calls_per_variant: int = 50  # Minimum calls before significance testing
    confidence_level: float = 0.95  # Statistical confidence (95%)
    auto_promote: bool = False  # Auto-promote winner when significant

    # Tracking
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    winning_variant_id: Optional[str] = None

    # Totals
    total_calls: int = 0


class ExperimentResult(BaseModel):
    """Results summary for an experiment"""
    experiment_id: str
    experiment_name: str
    status: str
    variants: List[Dict[str, Any]]
    total_calls: int
    is_significant: bool
    confidence: float
    winner: Optional[Dict[str, Any]] = None
    lift_vs_control: Optional[float] = None  # % improvement over control
    recommendation: str = ""


# ============================================================================
# DATABASE SETUP
# ============================================================================

def init_ab_testing_tables():
    """Create A/B testing tables if they don't exist"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Experiments table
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

    # Variants table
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

    # Call variant assignments table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ab_call_assignments (
            call_sid TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL,
            variant_id TEXT NOT NULL,
            assigned_at TEXT,
            outcome TEXT,
            interested INTEGER,
            duration INTEGER,
            sentiment REAL,
            FOREIGN KEY (experiment_id) REFERENCES ab_experiments(experiment_id),
            FOREIGN KEY (variant_id) REFERENCES ab_variants(variant_id)
        )
    """)

    conn.commit()
    conn.close()
    logger.info("A/B testing tables initialized")


# Initialize tables on module load
init_ab_testing_tables()


# ============================================================================
# A/B TESTING SERVICE
# ============================================================================

class ABTestingService:
    """
    Service for managing A/B tests on call scripts.

    Features:
    - Create and manage experiments
    - Assign calls to variants using weighted random selection
    - Track metrics and calculate statistical significance
    - Auto-promote winning variants
    """

    def __init__(self):
        self.db_path = DB_PATH

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # =========================================================================
    # EXPERIMENT MANAGEMENT
    # =========================================================================

    def create_experiment(
        self,
        name: str,
        base_script_id: str,
        description: str = "",
        min_calls: int = 50,
        confidence: float = 0.95,
        auto_promote: bool = False
    ) -> Experiment:
        """
        Create a new A/B test experiment.

        Args:
            name: Experiment name
            base_script_id: Script ID to test variations of
            description: Description of what's being tested
            min_calls: Minimum calls per variant before significance testing
            confidence: Statistical confidence level (0-1)
            auto_promote: Whether to auto-promote winning variant

        Returns:
            Created Experiment
        """
        import uuid

        experiment_id = f"exp_{uuid.uuid4().hex[:8]}"

        experiment = Experiment(
            experiment_id=experiment_id,
            name=name,
            description=description,
            base_script_id=base_script_id,
            min_calls_per_variant=min_calls,
            confidence_level=confidence,
            auto_promote=auto_promote
        )

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO ab_experiments (
                experiment_id, name, description, base_script_id,
                status, min_calls_per_variant, confidence_level,
                auto_promote, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            experiment.experiment_id,
            experiment.name,
            experiment.description,
            experiment.base_script_id,
            experiment.status.value,
            experiment.min_calls_per_variant,
            experiment.confidence_level,
            1 if experiment.auto_promote else 0,
            experiment.created_at
        ))

        conn.commit()
        conn.close()

        logger.info(f"Created experiment: {experiment_id} - {name}")
        return experiment

    def add_variant(
        self,
        experiment_id: str,
        name: str,
        script_id: str,
        description: str = "",
        variant_type: VariantType = VariantType.FULL_SCRIPT,
        weight: float = 1.0,
        is_control: bool = False
    ) -> Variant:
        """
        Add a variant to an experiment.

        Args:
            experiment_id: Experiment to add variant to
            name: Variant name (e.g., "A", "B", "Friendly Tone")
            script_id: Script file ID for this variant
            description: What's different about this variant
            variant_type: Type of change in this variant
            weight: Traffic allocation weight (higher = more traffic)
            is_control: Whether this is the control/baseline variant

        Returns:
            Created Variant
        """
        import uuid

        variant_id = f"var_{uuid.uuid4().hex[:8]}"

        variant = Variant(
            variant_id=variant_id,
            name=name,
            description=description,
            variant_type=variant_type,
            script_id=script_id,
            weight=weight,
            is_control=is_control
        )

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO ab_variants (
                variant_id, experiment_id, name, description,
                variant_type, script_id, weight, is_control
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            variant.variant_id,
            experiment_id,
            variant.name,
            variant.description,
            variant.variant_type.value,
            variant.script_id,
            variant.weight,
            1 if variant.is_control else 0
        ))

        conn.commit()
        conn.close()

        logger.info(f"Added variant {name} to experiment {experiment_id}")
        return variant

    def start_experiment(self, experiment_id: str) -> bool:
        """Start an experiment (begin assigning calls to variants)"""
        conn = self._get_conn()
        cursor = conn.cursor()

        # Check experiment has at least 2 variants
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM ab_variants WHERE experiment_id = ?",
            (experiment_id,)
        )
        count = cursor.fetchone()['cnt']

        if count < 2:
            conn.close()
            raise ValueError("Experiment needs at least 2 variants to start")

        cursor.execute("""
            UPDATE ab_experiments
            SET status = 'running', started_at = ?
            WHERE experiment_id = ? AND status = 'draft'
        """, (datetime.utcnow().isoformat(), experiment_id))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        if success:
            logger.info(f"Started experiment: {experiment_id}")
        return success

    def pause_experiment(self, experiment_id: str) -> bool:
        """Pause an experiment"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE ab_experiments
            SET status = 'paused'
            WHERE experiment_id = ? AND status = 'running'
        """, (experiment_id,))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return success

    def resume_experiment(self, experiment_id: str) -> bool:
        """Resume a paused experiment"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE ab_experiments
            SET status = 'running'
            WHERE experiment_id = ? AND status = 'paused'
        """, (experiment_id,))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return success

    def complete_experiment(self, experiment_id: str, winning_variant_id: str = None) -> bool:
        """Mark experiment as completed"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE ab_experiments
            SET status = 'completed', completed_at = ?, winning_variant_id = ?
            WHERE experiment_id = ?
        """, (datetime.utcnow().isoformat(), winning_variant_id, experiment_id))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        if success:
            logger.info(f"Completed experiment: {experiment_id}, winner: {winning_variant_id}")
        return success

    def get_experiment(self, experiment_id: str) -> Optional[Dict[str, Any]]:
        """Get experiment details with all variants"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT * FROM ab_experiments WHERE experiment_id = ?",
            (experiment_id,)
        )
        exp_row = cursor.fetchone()

        if not exp_row:
            conn.close()
            return None

        cursor.execute(
            "SELECT * FROM ab_variants WHERE experiment_id = ? ORDER BY name",
            (experiment_id,)
        )
        variants = [dict(row) for row in cursor.fetchall()]

        conn.close()

        result = dict(exp_row)
        result['variants'] = variants
        return result

    def list_experiments(self, status: str = None) -> List[Dict[str, Any]]:
        """List all experiments, optionally filtered by status"""
        conn = self._get_conn()
        cursor = conn.cursor()

        if status:
            cursor.execute(
                "SELECT * FROM ab_experiments WHERE status = ? ORDER BY created_at DESC",
                (status,)
            )
        else:
            cursor.execute("SELECT * FROM ab_experiments ORDER BY created_at DESC")

        experiments = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return experiments

    # =========================================================================
    # CALL ASSIGNMENT
    # =========================================================================

    def get_variant_for_script(self, base_script_id: str) -> Optional[Dict[str, Any]]:
        """
        Select a variant for a script WITHOUT recording the assignment.
        Used before call creation when we don't have call_sid yet.

        Returns:
            Dict with experiment_id, variant_id, variant_name, script_id
            or None if no active experiment
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Find running experiment for this script
        cursor.execute("""
            SELECT experiment_id FROM ab_experiments
            WHERE base_script_id = ? AND status = 'running'
            LIMIT 1
        """, (base_script_id,))

        exp_row = cursor.fetchone()
        if not exp_row:
            conn.close()
            return None

        experiment_id = exp_row['experiment_id']

        # Get variants with weights
        cursor.execute("""
            SELECT variant_id, name, script_id, weight
            FROM ab_variants
            WHERE experiment_id = ?
        """, (experiment_id,))

        variants = cursor.fetchall()
        conn.close()

        if not variants:
            return None

        # Weighted random selection
        total_weight = sum(v['weight'] for v in variants)
        r = random.uniform(0, total_weight)

        cumulative = 0
        selected = variants[0]  # Default to first
        for v in variants:
            cumulative += v['weight']
            if r <= cumulative:
                selected = v
                break

        return {
            'experiment_id': experiment_id,
            'variant_id': selected['variant_id'],
            'variant_name': selected['name'],
            'script_id': selected['script_id']
        }

    def record_call_assignment(
        self,
        call_sid: str,
        experiment_id: str,
        variant_id: str
    ) -> bool:
        """
        Record a call assignment after the call has been created.
        Also increments call count.
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        try:
            import uuid
            assignment_id = f"asgn_{uuid.uuid4().hex[:16]}"

            cursor.execute("""
                INSERT OR REPLACE INTO ab_call_assignments
                (assignment_id, call_sid, experiment_id, variant_id, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (assignment_id, call_sid, experiment_id, variant_id, datetime.utcnow().isoformat()))

            # Increment call count
            cursor.execute("""
                UPDATE ab_variants
                SET calls_count = calls_count + 1
                WHERE variant_id = ?
            """, (variant_id,))

            cursor.execute("""
                UPDATE ab_experiments
                SET total_calls = total_calls + 1
                WHERE experiment_id = ?
            """, (experiment_id,))

            conn.commit()
            logger.debug(f"Recorded A/B assignment: call {call_sid} -> variant {variant_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to record A/B assignment: {e}")
            return False
        finally:
            conn.close()

    def assign_call_to_variant(
        self,
        call_sid: str,
        base_script_id: str
    ) -> Optional[Tuple[str, str]]:
        """
        Assign a call to a variant using weighted random selection.

        Args:
            call_sid: Call to assign
            base_script_id: Script ID being used

        Returns:
            Tuple of (experiment_id, variant_id, script_id) or None if no active experiment
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Find running experiment for this script
        cursor.execute("""
            SELECT experiment_id FROM ab_experiments
            WHERE base_script_id = ? AND status = 'running'
            LIMIT 1
        """, (base_script_id,))

        exp_row = cursor.fetchone()
        if not exp_row:
            conn.close()
            return None

        experiment_id = exp_row['experiment_id']

        # Get variants with weights
        cursor.execute("""
            SELECT variant_id, script_id, weight
            FROM ab_variants
            WHERE experiment_id = ?
        """, (experiment_id,))

        variants = cursor.fetchall()
        if not variants:
            conn.close()
            return None

        # Weighted random selection
        total_weight = sum(v['weight'] for v in variants)
        r = random.uniform(0, total_weight)

        cumulative = 0
        selected = variants[0]  # Default to first
        for v in variants:
            cumulative += v['weight']
            if r <= cumulative:
                selected = v
                break

        variant_id = selected['variant_id']
        script_id = selected['script_id']

        # Record assignment
        import uuid
        assignment_id = f"asgn_{uuid.uuid4().hex[:16]}"
        cursor.execute("""
            INSERT OR REPLACE INTO ab_call_assignments
            (assignment_id, call_sid, experiment_id, variant_id, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (assignment_id, call_sid, experiment_id, variant_id, datetime.utcnow().isoformat()))

        # Increment call count
        cursor.execute("""
            UPDATE ab_variants
            SET calls_count = calls_count + 1
            WHERE variant_id = ?
        """, (variant_id,))

        cursor.execute("""
            UPDATE ab_experiments
            SET total_calls = total_calls + 1
            WHERE experiment_id = ?
        """, (experiment_id,))

        conn.commit()
        conn.close()

        logger.debug(f"Assigned call {call_sid} to variant {variant_id}")
        return (experiment_id, variant_id, script_id)

    def record_call_outcome(
        self,
        call_sid: str,
        outcome: str,
        interested: bool,
        duration: int,
        sentiment: float = None
    ):
        """
        Record the outcome of a call for A/B test analysis.

        Args:
            call_sid: Call that completed
            outcome: Call outcome (completed, no_answer, etc.)
            interested: Whether customer showed interest
            duration: Call duration in seconds
            sentiment: Sentiment score (-1 to 1)
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Get assignment
        cursor.execute("""
            SELECT experiment_id, variant_id
            FROM ab_call_assignments
            WHERE call_sid = ?
        """, (call_sid,))

        assignment = cursor.fetchone()
        if not assignment:
            conn.close()
            return

        experiment_id = assignment['experiment_id']
        variant_id = assignment['variant_id']

        # Update assignment with outcome
        cursor.execute("""
            UPDATE ab_call_assignments
            SET outcome = ?, is_conversion = ?, duration = ?, sentiment = ?
            WHERE call_sid = ?
        """, (outcome, 1 if interested else 0, duration, sentiment, call_sid))

        # Update variant metrics
        if interested:
            cursor.execute("""
                UPDATE ab_variants
                SET conversions = conversions + 1,
                    interested_count = interested_count + 1
                WHERE variant_id = ?
            """, (variant_id,))
        else:
            cursor.execute("""
                UPDATE ab_variants
                SET not_interested_count = not_interested_count + 1
                WHERE variant_id = ?
            """, (variant_id,))

        # Recalculate conversion rate
        cursor.execute("""
            UPDATE ab_variants
            SET conversion_rate = CAST(conversions AS REAL) / NULLIF(calls_count, 0)
            WHERE variant_id = ?
        """, (variant_id,))

        # Update average duration
        cursor.execute("""
            UPDATE ab_variants
            SET avg_duration = (
                SELECT AVG(duration) FROM ab_call_assignments
                WHERE variant_id = ? AND duration IS NOT NULL
            )
            WHERE variant_id = ?
        """, (variant_id, variant_id))

        # Update average sentiment if provided
        if sentiment is not None:
            cursor.execute("""
                UPDATE ab_variants
                SET avg_sentiment = (
                    SELECT AVG(sentiment) FROM ab_call_assignments
                    WHERE variant_id = ? AND sentiment IS NOT NULL
                )
                WHERE variant_id = ?
            """, (variant_id, variant_id))

        conn.commit()
        conn.close()

        # Check if experiment should be auto-completed
        self._check_auto_complete(experiment_id)

    # =========================================================================
    # STATISTICAL ANALYSIS
    # =========================================================================

    def _check_auto_complete(self, experiment_id: str):
        """Check if experiment has reached statistical significance and auto-complete if needed"""
        experiment = self.get_experiment(experiment_id)
        if not experiment or experiment['status'] != 'running':
            return

        if not experiment.get('auto_promote'):
            return

        result = self.get_experiment_results(experiment_id)
        if result and result.get('is_significant') and result.get('winner'):
            # Auto-complete with winner
            self.complete_experiment(experiment_id, result['winner']['variant_id'])
            logger.info(f"Auto-completed experiment {experiment_id} with winner {result['winner']['name']}")

    def calculate_significance(
        self,
        n1: int, conv1: int,
        n2: int, conv2: int,
        confidence_level: float = 0.95
    ) -> Tuple[bool, float]:
        """
        Calculate statistical significance using two-proportion z-test.

        Args:
            n1: Sample size for variant 1
            conv1: Conversions for variant 1
            n2: Sample size for variant 2
            conv2: Conversions for variant 2
            confidence_level: Confidence level (0-1)

        Returns:
            Tuple of (is_significant, p_value)
        """
        if n1 == 0 or n2 == 0:
            return False, 1.0

        p1 = conv1 / n1
        p2 = conv2 / n2

        # Pooled proportion
        p_pool = (conv1 + conv2) / (n1 + n2)

        # Prevent division by zero
        if p_pool == 0 or p_pool == 1:
            return False, 1.0

        # Standard error
        se = math.sqrt(p_pool * (1 - p_pool) * (1/n1 + 1/n2))

        if se == 0:
            return False, 1.0

        # Z-score
        z = (p1 - p2) / se

        # P-value (two-tailed)
        # Using normal approximation
        p_value = 2 * (1 - self._norm_cdf(abs(z)))

        # Z-critical for confidence level
        z_critical = {
            0.90: 1.645,
            0.95: 1.96,
            0.99: 2.576
        }.get(confidence_level, 1.96)

        is_significant = abs(z) > z_critical

        return is_significant, p_value

    def _norm_cdf(self, x: float) -> float:
        """Cumulative distribution function for standard normal distribution"""
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))

    def get_experiment_results(self, experiment_id: str) -> Optional[Dict[str, Any]]:
        """
        Get comprehensive results for an experiment.

        Returns:
            ExperimentResult with variant comparisons and significance testing
        """
        experiment = self.get_experiment(experiment_id)
        if not experiment:
            return None

        variants = experiment.get('variants', [])
        if len(variants) < 2:
            return {
                'experiment_id': experiment_id,
                'experiment_name': experiment['name'],
                'status': experiment['status'],
                'variants': variants,
                'total_calls': experiment['total_calls'],
                'is_significant': False,
                'confidence': 0,
                'recommendation': 'Need at least 2 variants to compare'
            }

        # Find control variant
        control = next((v for v in variants if v.get('is_control')), variants[0])

        # Check minimum sample size
        min_calls = experiment['min_calls_per_variant']
        all_have_min = all(v['calls_count'] >= min_calls for v in variants)

        # Find best performer
        best = max(variants, key=lambda v: v.get('conversion_rate', 0))

        # Calculate significance vs control
        is_significant = False
        p_value = 1.0

        if best['variant_id'] != control['variant_id'] and all_have_min:
            is_significant, p_value = self.calculate_significance(
                control['calls_count'], control['conversions'],
                best['calls_count'], best['conversions'],
                experiment['confidence_level']
            )

        # Calculate lift
        lift = None
        if control.get('conversion_rate', 0) > 0:
            lift = ((best.get('conversion_rate', 0) - control['conversion_rate']) /
                   control['conversion_rate'] * 100)

        # Generate recommendation
        if not all_have_min:
            calls_needed = min_calls - min(v['calls_count'] for v in variants)
            recommendation = f"Need {calls_needed} more calls to reach minimum sample size"
        elif is_significant:
            recommendation = f"Variant '{best['name']}' is the winner with {best['conversion_rate']*100:.1f}% conversion rate"
            if lift:
                recommendation += f" ({lift:+.1f}% vs control)"
        else:
            recommendation = "No statistically significant difference between variants yet"

        return {
            'experiment_id': experiment_id,
            'experiment_name': experiment['name'],
            'status': experiment['status'],
            'variants': [
                {
                    'variant_id': v['variant_id'],
                    'name': v['name'],
                    'is_control': bool(v.get('is_control')),
                    'calls_count': v['calls_count'],
                    'conversions': v['conversions'],
                    'conversion_rate': v.get('conversion_rate', 0),
                    'avg_duration': v.get('avg_duration', 0),
                    'avg_sentiment': v.get('avg_sentiment', 0)
                }
                for v in variants
            ],
            'total_calls': experiment['total_calls'],
            'min_calls_per_variant': min_calls,
            'is_significant': is_significant,
            'confidence': 1 - p_value if is_significant else 0,
            'p_value': p_value,
            'winner': {
                'variant_id': best['variant_id'],
                'name': best['name'],
                'conversion_rate': best.get('conversion_rate', 0)
            } if is_significant else None,
            'lift_vs_control': lift,
            'recommendation': recommendation
        }

    def get_active_experiments_for_script(self, script_id: str) -> List[Dict[str, Any]]:
        """Get active experiments that include a specific script"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT e.* FROM ab_experiments e
            LEFT JOIN ab_variants v ON e.experiment_id = v.experiment_id
            WHERE (e.base_script_id = ? OR v.script_id = ?)
            AND e.status = 'running'
        """, (script_id, script_id))

        experiments = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return experiments


# ============================================================================
# SINGLETON
# ============================================================================

_ab_service: Optional[ABTestingService] = None

def get_ab_service() -> ABTestingService:
    """Get or create ABTestingService singleton"""
    global _ab_service
    if _ab_service is None:
        _ab_service = ABTestingService()
    return _ab_service