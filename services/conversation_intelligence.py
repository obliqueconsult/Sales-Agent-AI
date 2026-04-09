# services/conversation_intelligence.py
"""
AI-Powered Conversation Intelligence Analytics Service

Uses GPT to analyze conversations and generate insights:
- AI-driven objection detection and classification
- AI-generated coaching recommendations
- AI-powered performance analysis
- AI insights based on conversation patterns
"""

import os
import json
import logging
import sqlite3
from typing import Optional, Dict, List, Any
import re
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from openai import OpenAI
from app.db.db import DB_PATH as CALLS_DB_PATH

# Load environment variables (override=True to always use .env file)
load_dotenv(override=True)

logger = logging.getLogger(__name__)

DB_PATH = CALLS_DB_PATH

# Initialize OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


# ============================================================================
# SCHEMAS
# ============================================================================

class ConversationMetrics(BaseModel):
    """Metrics extracted from a single conversation"""
    call_sid: str
    total_turns: int = 0
    customer_turns: int = 0
    bot_turns: int = 0
    customer_word_count: int = 0
    bot_word_count: int = 0
    talk_ratio: float = 0.0
    questions_asked_by_customer: int = 0
    questions_asked_by_bot: int = 0
    objections_detected: List[Dict[str, Any]] = Field(default_factory=list)
    positive_signals: List[str] = Field(default_factory=list)
    negative_signals: List[str] = Field(default_factory=list)
    sentiment: Optional[str] = None
    sentiment_score: Optional[float] = None
    outcome: Optional[str] = None
    interested: Optional[bool] = None
    ai_analysis: Optional[Dict[str, Any]] = None


class AgentPerformance(BaseModel):
    """Agent performance metrics"""
    total_calls: int = 0
    avg_talk_ratio: float = 0.0
    conversion_rate: float = 0.0
    objection_handling_rate: float = 0.0
    questions_per_call: float = 0.0
    performance_score: int = 0
    top_objections: List[Dict[str, Any]] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)


class CoachingRecommendation(BaseModel):
    """A coaching recommendation"""
    priority: int
    category: str
    title: str
    current: float
    target: float
    tip: str


# ============================================================================
# AI PROMPTS
# ============================================================================

CONVERSATION_ANALYSIS_PROMPT = """Analyze this sales call transcript and extract detailed insights.

TRANSCRIPT:
{transcript}

CALL OUTCOME: {outcome}
CUSTOMER INTERESTED: {interested}

Craefully Analyze the conversation and look for clues then return a JSON object with:
{{
    "inferred_interested": true|false|null,
    "inferred_outcome": "interested|not_interested|wrong_person|callback_requested|completed|unknown",
    "sentiment": "positive|neutral|negative|frustrated",
    "sentiment_score": 0.0-1.0,
    "objections": [
        {{"type": "price|timing|competitor|need|authority|trust|other", "quote": "exact customer quote", "handled": true/false, "handling_quality": "good|poor|not_addressed"}}
    ],
    "positive_signals": ["list of positive things customer said or implied"],
    "negative_signals": ["list of negative things customer said or implied"],
    "sentiment_progression": "improving|declining|stable|mixed",
    "agent_strengths": ["what the agent did well"],
    "agent_weaknesses": ["what the agent could improve"],
    "missed_opportunities": ["opportunities the agent missed"],
    "key_moments": [
        {{"timestamp": "early|middle|late", "description": "what happened", "impact": "positive|negative"}}
    ],
    "talk_ratio_assessment": "too_much_talking|good_balance|too_little_talking",
    "question_quality": "excellent|good|needs_improvement|poor",
    "closing_attempt": "strong|weak|none",
    "rapport_building": "excellent|good|needs_improvement|poor",
    "overall_score": 1-100
}}

Return ONLY valid JSON, no other text."""

AGGREGATE_INSIGHTS_PROMPT = """You are an AI sales coach analyzing call center performance data.

PERFORMANCE DATA:
- Total calls analyzed: {total_calls}
- Successful calls (interested): {successful_calls}
- Failed calls: {failed_calls}
- Conversion rate: {conversion_rate}%
- Average talk ratio: {avg_talk_ratio}% (agent talking vs customer)
- Average questions per call: {avg_questions}
- Most common objections: {top_objections}
- Objection handling success rate: {objection_handling_rate}%

SUCCESSFUL CALL PATTERNS:
{successful_patterns}

FAILED CALL PATTERNS:
{failed_patterns}

Generate actionable insights as a JSON object:
{{
    "performance_score": 1-100,
    "strengths": ["3-5 specific strengths based on the data"],
    "improvements": ["3-5 specific areas needing improvement"],
    "insights": [
        {{"type": "success|warning|info", "title": "short title", "description": "detailed actionable insight"}}
    ],
    "talk_ratio": {{
        "overall": {avg_talk_ratio},
        "successful": extract from patterns,
        "failed": extract from patterns,
        "recommendation": "specific recommendation"
    }},
    "key_finding": "The single most important finding from this analysis"
}}

Return ONLY valid JSON."""

OBJECTION_ANALYSIS_PROMPT = """Analyze objection handling patterns from sales calls.

OBJECTION DATA:
{objection_data}

For each objection type, analyze:
1. How often it occurs
2. How well it's being handled
3. What response strategies work best

Return a JSON object:
{{
    "objections": [
        {{
            "type": "objection type",
            "count": number,
            "handled": number successfully handled,
            "handling_rate": percentage,
            "best_response_strategy": "what works",
            "common_mistakes": "what doesn't work"
        }}
    ],
    "recommendations": ["specific actionable recommendations for improving objection handling"],
    "priority_focus": "which objection type needs the most attention and why"
}}

Return ONLY valid JSON."""

COACHING_PROMPT = """You are an expert sales coach. Based on this performance data, create personalized coaching recommendations.

AGENT PERFORMANCE:
- Conversion rate: {conversion_rate}%
- Talk ratio: {talk_ratio}% (target: 40-45%)
- Questions per call: {questions_per_call} (target: 3-5)
- Objection handling rate: {objection_handling_rate}%
- Common objections faced: {top_objections}
- Strengths: {strengths}
- Weaknesses: {weaknesses}

Create 3-5 prioritized coaching recommendations as JSON:
{{
    "recommendations": [
        {{
            "priority": 1-5 (1 is highest),
            "category": "listening|objection_handling|closing|rapport|questioning|other",
            "title": "short actionable title",
            "current": current metric value,
            "target": target metric value,
            "tip": "specific, actionable advice with examples"
        }}
    ],
    "weekly_focus": "One thing to focus on this week",
    "practice_scenario": "A specific scenario to practice"
}}

Return ONLY valid JSON."""

PERFORMANCE_PATTERNS_PROMPT = """Analyze the patterns that differentiate successful from unsuccessful sales calls.

SUCCESSFUL CALLS DATA:
{successful_data}

FAILED CALLS DATA:
{failed_data}

Identify the key differences and patterns. Return JSON:
{{
    "successful_patterns": {{
        "avg_duration": seconds,
        "talk_ratio": percentage,
        "questions": average count,
        "key_behaviors": ["list of behaviors that lead to success"],
        "common_phrases": ["effective phrases used"]
    }},
    "failed_patterns": {{
        "avg_duration": seconds,
        "talk_ratio": percentage,
        "questions": average count,
        "key_behaviors": ["list of behaviors that lead to failure"],
        "warning_signs": ["early indicators of a failing call"]
    }},
    "key_differentiators": ["The most important differences between successful and failed calls"],
    "actionable_changes": ["Specific changes that would improve success rate"]
}}

Return ONLY valid JSON."""


# ============================================================================
# CONVERSATION INTELLIGENCE SERVICE
# ============================================================================

class ConversationIntelligenceService:
    """
    AI-Powered service for analyzing conversation patterns and generating insights.
    Uses GPT for all analysis, insights, and recommendations.
    """

    def __init__(self):
        self.db_path = DB_PATH
        self.model = "gpt-4o"  # Fast and cost-effective for analysis

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _call_gpt(self, prompt: str, max_tokens: int = 2000) -> Dict[str, Any]:
        """Call GPT and parse JSON response"""
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are an expert sales analyst. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=max_tokens,
                temperature=0.3
            )

            content = response.choices[0].message.content.strip()

            # Clean up response if needed
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]

            return json.loads(content.strip())
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse GPT response as JSON: {e}")
            return {"error": "Failed to parse AI response"}
        except Exception as e:
            logger.error(f"GPT call failed: {e}")
            return {"error": str(e)}

    def _heuristic_inference(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Fallback inference for interest/outcome/sentiment when AI output is missing/unknown."""
        customer_texts = [
            (msg.get("message_text") or "")
            for msg in messages
            if msg.get("speaker") == "customer"
        ]
        if not customer_texts:
            return {}

        all_customer = " ".join(customer_texts).lower()

        wrong_person_phrases = [
            "wrong person",
            "not the right person",
            "not me",
            "you have the wrong number",
        ]
        negative_phrases = [
            "not interested",
            "no thanks",
            "don't call",
            "do not call",
            "stop calling",
            "remove me",
        ]
        positive_phrases = [
            "i'm interested",
            "i am interested",
            "sounds good",
            "that works",
            "okay",
            "ok",
            "sure",
            "yes",
        ]
        schedule_phrases = [
            "this week",
            "next week",
            "this friday",
            "next friday",
            "call me",
            "call back",
            "callback",
            "schedule",
            "appointment",
            "meeting",
            "consultation",
        ]
        days = [
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
        ]

        def has_any(phrases: List[str]) -> bool:
            return any(p in all_customer for p in phrases)

        if has_any(wrong_person_phrases):
            return {
                "interested": False,
                "outcome": "wrong_person",
                "sentiment": "negative",
                "sentiment_score": 0.2,
            }

        if has_any(negative_phrases):
            return {
                "interested": False,
                "outcome": "not_interested",
                "sentiment": "negative",
                "sentiment_score": 0.2,
            }

        email_request_phrases = [
            "mail me", "email me", "send me the details", "send me details",
            "send me info", "send me information", "email the details", "email the info"
        ]
        email_match = re.search(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", all_customer, re.IGNORECASE)

        if email_match or has_any(email_request_phrases):
            return {
                "interested": True,
                "outcome": "callback_requested",
                "sentiment": "neutral",
                "sentiment_score": 0.6,
                "source": "email_request",
            }

        scheduled = has_any(schedule_phrases) or any(day in all_customer for day in days)
        if scheduled or re.search(r"\b\d{1,2}(st|nd|rd|th)\b", all_customer):
            return {
                "interested": True,
                "outcome": "callback_requested",
                "sentiment": "positive",
                "sentiment_score": 0.75,
            }

        if has_any(positive_phrases):
            return {
                "interested": True,
                "outcome": "interested",
                "sentiment": "positive",
                "sentiment_score": 0.7,
            }

        return {}

    def _get_transcript(self, call_sid: str) -> str:
        """Get formatted transcript for a call"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT speaker, message_text, timestamp
            FROM messages
            WHERE call_sid = ?
            ORDER BY timestamp
        """, (call_sid,))

        messages = cursor.fetchall()
        conn.close()

        if not messages:
            return ""

        transcript_lines = []
        for msg in messages:
            speaker = "AGENT" if msg['speaker'] != 'customer' else "CUSTOMER"
            transcript_lines.append(f"{speaker}: {msg['message_text']}")

        return "\n".join(transcript_lines)

    # =========================================================================
    # SINGLE CALL ANALYSIS (AI-Powered)
    # =========================================================================

    def analyze_call(self, call_sid: str) -> Optional[ConversationMetrics]:
        """
        Analyze a single call using AI.
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # Get call info
        cursor.execute("SELECT * FROM calls WHERE call_sid = ?", (call_sid,))
        call = cursor.fetchone()

        if not call:
            conn.close()
            return None

        # Get messages for basic metrics
        cursor.execute("""
            SELECT speaker, message_text, timestamp
            FROM messages
            WHERE call_sid = ?
            ORDER BY timestamp
        """, (call_sid,))
        messages = cursor.fetchall()
        conn.close()

        if not messages:
            return ConversationMetrics(call_sid=call_sid)

        # Calculate basic metrics
        metrics = ConversationMetrics(call_sid=call_sid)
        metrics.outcome = call['outcome']
        metrics.interested = bool(call['interested']) if call['interested'] is not None else None
        metrics.sentiment = call['sentiment']
        metrics.sentiment_score = call['sentiment_score']

        customer_words = 0
        bot_words = 0

        for msg in messages:
            speaker = msg['speaker']
            text = msg['message_text'] or ''
            word_count = len(text.split())

            metrics.total_turns += 1

            if speaker == 'customer':
                metrics.customer_turns += 1
                customer_words += word_count
                if '?' in text:
                    metrics.questions_asked_by_customer += text.count('?')
            else:
                metrics.bot_turns += 1
                bot_words += word_count
                if '?' in text:
                    metrics.questions_asked_by_bot += text.count('?')

        metrics.customer_word_count = customer_words
        metrics.bot_word_count = bot_words
        total_words = customer_words + bot_words
        metrics.talk_ratio = bot_words / total_words if total_words > 0 else 0

        # AI Analysis
        transcript = self._get_transcript(call_sid)
        if transcript and len(transcript) > 10:
            logger.info(f"Analyzing transcript for call {call_sid} (len={len(transcript)})")
            prompt = CONVERSATION_ANALYSIS_PROMPT.format(
                transcript=transcript[:8000],  # Limit transcript length
                outcome=call['outcome'] or 'unknown',
                interested='Yes' if call['interested'] else 'No' if call['interested'] is not None else 'Unknown'
            )

            ai_analysis = self._call_gpt(prompt)
            metrics.ai_analysis = ai_analysis

            # Extract AI-detected objections
            if 'objections' in ai_analysis:
                metrics.objections_detected = ai_analysis['objections']
            if 'positive_signals' in ai_analysis:
                metrics.positive_signals = ai_analysis['positive_signals']
            if 'negative_signals' in ai_analysis:
                metrics.negative_signals = ai_analysis['negative_signals']
            if 'inferred_interested' in ai_analysis and ai_analysis['inferred_interested'] is not None:
                metrics.interested = bool(ai_analysis['inferred_interested'])
            if 'inferred_outcome' in ai_analysis and ai_analysis['inferred_outcome']:
                if ai_analysis['inferred_outcome'] != "unknown":
                    metrics.outcome = ai_analysis['inferred_outcome']
            if 'sentiment' in ai_analysis and ai_analysis['sentiment']:
                metrics.sentiment = ai_analysis['sentiment']
            if 'sentiment_score' in ai_analysis and ai_analysis['sentiment_score'] is not None:
                try:
                    metrics.sentiment_score = float(ai_analysis['sentiment_score'])
                except (TypeError, ValueError):
                    pass
        else:
            logger.info(f"No transcript or too short for AI analysis (len={len(transcript) if transcript else 0})")

        heuristics = self._heuristic_inference([dict(m) for m in messages])
        if metrics.interested is None and "interested" in heuristics:
            metrics.interested = heuristics["interested"]
        if (
            (not metrics.outcome or metrics.outcome in ["unknown", "completed"]) or
            (metrics.outcome == "not_interested" and heuristics.get("source") == "email_request")
        ) and "outcome" in heuristics:
            metrics.outcome = heuristics["outcome"]
        if (
            (not metrics.sentiment or metrics.sentiment == "neutral") or
            (metrics.sentiment == "negative" and heuristics.get("source") == "email_request")
        ) and "sentiment" in heuristics:
            metrics.sentiment = heuristics["sentiment"]
        if metrics.sentiment_score is None and "sentiment_score" in heuristics:
            metrics.sentiment_score = heuristics["sentiment_score"]
        if metrics.interested is False and heuristics.get("source") == "email_request":
            metrics.interested = heuristics.get("interested", True)

        return metrics

    def analyze_calls_batch(self, call_sids: List[str]) -> List[ConversationMetrics]:
        """Analyze multiple calls (basic metrics only for speed)"""
        results = []
        for call_sid in call_sids:
            # For batch, use basic analysis without full AI call
            conn = self._get_conn()
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM calls WHERE call_sid = ?", (call_sid,))
            call = cursor.fetchone()

            if not call:
                conn.close()
                continue

            cursor.execute("""
                SELECT speaker, message_text
                FROM messages WHERE call_sid = ?
            """, (call_sid,))
            messages = cursor.fetchall()
            conn.close()

            metrics = ConversationMetrics(call_sid=call_sid)
            metrics.outcome = call['outcome']
            metrics.interested = bool(call['interested']) if call['interested'] is not None else None

            customer_words = 0
            bot_words = 0

            for msg in messages:
                text = msg['message_text'] or ''
                word_count = len(text.split())
                metrics.total_turns += 1

                if msg['speaker'] == 'customer':
                    metrics.customer_turns += 1
                    customer_words += word_count
                    if '?' in text:
                        metrics.questions_asked_by_customer += text.count('?')
                else:
                    metrics.bot_turns += 1
                    bot_words += word_count
                    if '?' in text:
                        metrics.questions_asked_by_bot += text.count('?')

            metrics.customer_word_count = customer_words
            metrics.bot_word_count = bot_words
            total = customer_words + bot_words
            metrics.talk_ratio = bot_words / total if total > 0 else 0

            results.append(metrics)

        return results

    # =========================================================================
    # AGGREGATE ANALYTICS (AI-Powered)
    # =========================================================================

    def get_aggregate_metrics(self, days: int = 30) -> Dict[str, Any]:
        """
        Get AI-powered aggregate metrics and insights.
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        start_date = (datetime.utcnow() - timedelta(days=days)).isoformat()

        cursor.execute("""
            SELECT call_sid FROM calls
            WHERE start_time >= ? AND outcome IS NOT NULL
        """, (start_date,))

        call_sids = [row['call_sid'] for row in cursor.fetchall()]
        conn.close()

        if not call_sids:
            return {
                "total_calls": 0,
                "message": "No calls found in the specified period",
                "conversion_rate": 0,
                "performance_score": 0
            }

        # Get basic metrics for all calls
        all_metrics = self.analyze_calls_batch(call_sids)

        successful = [m for m in all_metrics if m.interested]
        failed = [m for m in all_metrics if not m.interested]

        def safe_avg(lst, attr):
            vals = [getattr(m, attr) for m in lst if getattr(m, attr) is not None]
            return sum(vals) / len(vals) if vals else 0

        # Prepare data for AI analysis
        conversion_rate = len(successful) / len(all_metrics) * 100 if all_metrics else 0
        avg_talk_ratio = safe_avg(all_metrics, 'talk_ratio') * 100
        avg_questions = safe_avg(all_metrics, 'questions_asked_by_bot')

        # Get objection data
        objection_data = self.get_objection_analysis(days)
        top_objections = [o['type'] for o in objection_data.get('objections', [])[:3]]
        objection_handling_rate = objection_data.get('overall_handling_rate', 0)

        successful_patterns = {
            "count": len(successful),
            "avg_talk_ratio": round(safe_avg(successful, 'talk_ratio') * 100, 1),
            "avg_questions": round(safe_avg(successful, 'questions_asked_by_bot'), 1),
            "avg_turns": round(safe_avg(successful, 'total_turns'), 1)
        }

        failed_patterns = {
            "count": len(failed),
            "avg_talk_ratio": round(safe_avg(failed, 'talk_ratio') * 100, 1),
            "avg_questions": round(safe_avg(failed, 'questions_asked_by_bot'), 1),
            "avg_turns": round(safe_avg(failed, 'total_turns'), 1)
        }

        # Call AI for insights
        prompt = AGGREGATE_INSIGHTS_PROMPT.format(
            total_calls=len(all_metrics),
            successful_calls=len(successful),
            failed_calls=len(failed),
            conversion_rate=round(conversion_rate, 1),
            avg_talk_ratio=round(avg_talk_ratio, 1),
            avg_questions=round(avg_questions, 1),
            top_objections=", ".join(top_objections) if top_objections else "None detected",
            objection_handling_rate=round(objection_handling_rate, 1),
            successful_patterns=json.dumps(successful_patterns),
            failed_patterns=json.dumps(failed_patterns)
        )

        ai_insights = self._call_gpt(prompt)

        # Normalize talk_ratio values - GPT returns percentages (86.8), we need decimals (0.868)
        def normalize_ratio(value):
            """Ensure ratio is in decimal format (0-1), not percentage (0-100)"""
            if value is None:
                return 0.5
            # If value > 1, it's a percentage - convert to decimal
            if value > 1:
                return round(value / 100, 3)
            return round(value, 3)

        ai_talk_ratio = ai_insights.get("talk_ratio", {})
        if isinstance(ai_talk_ratio, dict):
            talk_ratio = {
                "overall": normalize_ratio(ai_talk_ratio.get("overall", avg_talk_ratio)),
                "successful": normalize_ratio(ai_talk_ratio.get("successful", successful_patterns["avg_talk_ratio"])),
                "failed": normalize_ratio(ai_talk_ratio.get("failed", failed_patterns["avg_talk_ratio"])),
                "recommendation": ai_talk_ratio.get("recommendation", "")
            }
        else:
            # Fallback if AI didn't return proper structure
            talk_ratio = {
                "overall": round(avg_talk_ratio / 100, 3),
                "successful": round(successful_patterns["avg_talk_ratio"] / 100, 3),
                "failed": round(failed_patterns["avg_talk_ratio"] / 100, 3)
            }

        return {
            "total_calls": len(all_metrics),
            "conversion_rate": round(conversion_rate / 100, 3),
            "objection_handling_rate": round(objection_handling_rate / 100, 3),
            "avg_questions_per_call": round(avg_questions, 1),
            "talk_ratio": talk_ratio,
            "performance_score": ai_insights.get("performance_score", 50),
            "strengths": ai_insights.get("strengths", []),
            "improvements": ai_insights.get("improvements", []),
            "insights": ai_insights.get("insights", []),
            "key_finding": ai_insights.get("key_finding", "")
        }

    # =========================================================================
    # OBJECTION ANALYSIS (AI-Powered)
    # =========================================================================

    def get_objection_analysis(self, days: int = 30) -> Dict[str, Any]:
        """
        AI-powered objection analysis.
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        start_date = (datetime.utcnow() - timedelta(days=days)).isoformat()

        # Get sample of calls with transcripts for AI analysis
        cursor.execute("""
            SELECT c.call_sid, c.interested, c.outcome
            FROM calls c
            WHERE c.start_time >= ? AND c.outcome IS NOT NULL
            LIMIT 50
        """, (start_date,))

        calls = cursor.fetchall()

        if not calls:
            conn.close()
            return {
                "objections": [],
                "recommendations": ["No call data available for analysis"],
                "overall_handling_rate": 0
            }

        # Collect objection data from sample calls
        objection_samples = []
        total_objections = 0
        handled_objections = 0

        for call in calls[:20]:  # Analyze up to 20 calls for objections
            cursor.execute("""
                SELECT speaker, message_text FROM messages
                WHERE call_sid = ? AND speaker = 'customer'
            """, (call['call_sid'],))

            messages = cursor.fetchall()
            customer_text = " ".join([m['message_text'] or '' for m in messages])

            if len(customer_text) > 50:
                objection_samples.append({
                    "call_sid": call['call_sid'],
                    "customer_text": customer_text[:500],
                    "outcome": call['outcome'],
                    "interested": call['interested']
                })

        conn.close()

        if not objection_samples:
            return {
                "objections": [],
                "recommendations": ["Insufficient conversation data for objection analysis"],
                "overall_handling_rate": 0
            }

        # AI analysis of objections
        prompt = OBJECTION_ANALYSIS_PROMPT.format(
            objection_data=json.dumps(objection_samples, indent=2)
        )

        ai_analysis = self._call_gpt(prompt)

        objections = ai_analysis.get("objections", [])

        # Calculate overall handling rate
        total = sum(o.get("count", 0) for o in objections)
        handled = sum(o.get("handled", 0) for o in objections)
        overall_rate = (handled / total * 100) if total > 0 else 0

        return {
            "period_days": days,
            "objections": objections,
            "recommendations": ai_analysis.get("recommendations", []),
            "priority_focus": ai_analysis.get("priority_focus", ""),
            "overall_handling_rate": round(overall_rate, 1),
            "total_objections": total,
            "successfully_handled": handled
        }

    # =========================================================================
    # PERFORMANCE SCORING (AI-Powered)
    # =========================================================================

    def get_performance_score(self, days: int = 30) -> Dict[str, Any]:
        """
        AI-powered performance scoring and pattern analysis.
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        start_date = (datetime.utcnow() - timedelta(days=days)).isoformat()

        # Get successful and failed calls
        cursor.execute("""
            SELECT call_sid, duration, interested FROM calls
            WHERE start_time >= ? AND outcome IS NOT NULL AND interested = 1
            LIMIT 25
        """, (start_date,))
        successful_calls = cursor.fetchall()

        cursor.execute("""
            SELECT call_sid, duration, interested FROM calls
            WHERE start_time >= ? AND outcome IS NOT NULL AND (interested = 0 OR interested IS NULL)
            LIMIT 25
        """, (start_date,))
        failed_calls = cursor.fetchall()

        # Collect transcript samples
        successful_data = []
        for call in successful_calls[:10]:
            cursor.execute("""
                SELECT speaker, message_text FROM messages
                WHERE call_sid = ? LIMIT 20
            """, (call['call_sid'],))
            messages = cursor.fetchall()
            transcript = "\n".join([f"{m['speaker']}: {m['message_text']}" for m in messages])
            successful_data.append({
                "duration": call['duration'],
                "transcript_sample": transcript[:1000]
            })

        failed_data = []
        for call in failed_calls[:10]:
            cursor.execute("""
                SELECT speaker, message_text FROM messages
                WHERE call_sid = ? LIMIT 20
            """, (call['call_sid'],))
            messages = cursor.fetchall()
            transcript = "\n".join([f"{m['speaker']}: {m['message_text']}" for m in messages])
            failed_data.append({
                "duration": call['duration'],
                "transcript_sample": transcript[:1000]
            })

        conn.close()

        if not successful_data and not failed_data:
            return {
                "successful_patterns": {},
                "failed_patterns": {},
                "key_differentiators": ["Insufficient data for pattern analysis"],
                "actionable_changes": []
            }

        # AI analysis
        prompt = PERFORMANCE_PATTERNS_PROMPT.format(
            successful_data=json.dumps(successful_data, indent=2),
            failed_data=json.dumps(failed_data, indent=2)
        )

        return self._call_gpt(prompt)

    # =========================================================================
    # COACHING RECOMMENDATIONS (AI-Powered)
    # =========================================================================

    def get_coaching_recommendations(self, days: int = 30) -> Dict[str, Any]:
        """
        AI-generated personalized coaching recommendations.
        """
        # Get aggregate data
        aggregate = self.get_aggregate_metrics(days)
        objections = self.get_objection_analysis(days)

        conversion_rate = aggregate.get("conversion_rate", 0) * 100
        talk_ratio = aggregate.get("talk_ratio", {}).get("overall", 0.5) * 100
        questions_per_call = aggregate.get("avg_questions_per_call", 0)
        objection_handling_rate = aggregate.get("objection_handling_rate", 0) * 100

        top_objections = [o.get("type", "unknown") for o in objections.get("objections", [])[:3]]
        strengths = aggregate.get("strengths", [])
        weaknesses = aggregate.get("improvements", [])

        prompt = COACHING_PROMPT.format(
            conversion_rate=round(conversion_rate, 1),
            talk_ratio=round(talk_ratio, 1),
            questions_per_call=round(questions_per_call, 1),
            objection_handling_rate=round(objection_handling_rate, 1),
            top_objections=", ".join(top_objections) if top_objections else "None detected",
            strengths=", ".join(strengths[:3]) if strengths else "Not enough data",
            weaknesses=", ".join(weaknesses[:3]) if weaknesses else "Not enough data"
        )

        ai_coaching = self._call_gpt(prompt)

        return {
            "recommendations": ai_coaching.get("recommendations", []),
            "weekly_focus": ai_coaching.get("weekly_focus", ""),
            "practice_scenario": ai_coaching.get("practice_scenario", "")
        }


# ============================================================================
# SINGLETON
# ============================================================================

_intelligence_service: Optional[ConversationIntelligenceService] = None

def get_intelligence_service() -> ConversationIntelligenceService:
    """Get or create ConversationIntelligenceService singleton"""
    global _intelligence_service
    if _intelligence_service is None:
        _intelligence_service = ConversationIntelligenceService()
    return _intelligence_service
