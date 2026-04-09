# services/call_summary.py
"""
Post-Call AI Summary Generation Service

Automatically generates executive summaries after each call using GPT.
Extracts key points, next steps, objections, and actionable insights.
"""

import os
import json
import logging
from typing import Optional, Dict, List, Any
from datetime import datetime
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

# Load environment variables (override=True to always use .env file)
load_dotenv(override=True)

logger = logging.getLogger(__name__)


# ============================================================================
# SCHEMAS
# ============================================================================

class CallSummary(BaseModel):
    """Generated call summary"""
    call_sid: str
    summary: str = Field(..., description="Executive summary of the call (2-3 sentences)")
    key_points: List[str] = Field(default_factory=list, description="Main discussion points")
    customer_needs: List[str] = Field(default_factory=list, description="Identified customer needs/requirements")
    objections: List[str] = Field(default_factory=list, description="Objections or concerns raised")
    next_steps: List[str] = Field(default_factory=list, description="Recommended follow-up actions")
    sentiment_summary: str = Field(default="neutral", description="Overall sentiment: positive/neutral/negative")
    interest_level: str = Field(default="unknown", description="Interest level: hot/warm/cold/unknown")
    topics_discussed: List[str] = Field(default_factory=list, description="Main topics covered")
    customer_questions: List[str] = Field(default_factory=list, description="Questions asked by customer")
    commitments_made: List[str] = Field(default_factory=list, description="Any commitments made during call")
    generated_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

    class Config:
        from_attributes = True


class SummaryRequest(BaseModel):
    """Request for generating a summary"""
    call_sid: str
    transcript: List[Dict[str, str]]  # [{"speaker": "bot/customer", "text": "..."}]
    call_metadata: Optional[Dict[str, Any]] = None


# ============================================================================
# SUMMARY GENERATOR
# ============================================================================

class CallSummaryGenerator:
    """
    Generates AI-powered call summaries using GPT.
    """

    SUMMARY_PROMPT = """You are an expert call analyst. Analyze this call transcript and provide a structured summary.

CALL METADATA:
- Customer: {customer_name} ({customer_phone})
- Duration: {duration} seconds
- Outcome: {outcome}
- Sentiment: {sentiment}

TRANSCRIPT:
{transcript}

Provide a JSON response with the following structure:
{{
    "summary": "A concise 2-3 sentence executive summary of the call",
    "key_points": ["Main point 1", "Main point 2", ...],
    "customer_needs": ["Need 1", "Need 2", ...],
    "objections": ["Objection 1", ...] or [] if none,
    "next_steps": ["Action 1", "Action 2", ...],
    "sentiment_summary": "positive" or "neutral" or "negative",
    "interest_level": "hot" or "warm" or "cold" or "unknown",
    "topics_discussed": ["Topic 1", "Topic 2", ...],
    "customer_questions": ["Question 1", ...],
    "commitments_made": ["Commitment 1", ...] or [] if none
}}

Focus on actionable insights. Be specific and concise."""

    def __init__(self):
        self.client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.model = os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini")

    def generate_summary(self, request: SummaryRequest) -> CallSummary:
        """
        Generate a summary for a call transcript.

        Args:
            request: SummaryRequest with transcript and metadata

        Returns:
            CallSummary with all extracted information
        """
        # Format transcript
        transcript_text = self._format_transcript(request.transcript)

        # Get metadata
        metadata = request.call_metadata or {}
        customer_name = metadata.get("customer_name", "Unknown")
        customer_phone = metadata.get("customer_phone", "Unknown")
        duration = metadata.get("duration", 0)
        outcome = metadata.get("outcome", "unknown")
        sentiment = metadata.get("sentiment", "unknown")

        # Build prompt
        prompt = self.SUMMARY_PROMPT.format(
            customer_name=customer_name,
            customer_phone=customer_phone,
            duration=duration,
            outcome=outcome,
            sentiment=sentiment,
            transcript=transcript_text
        )

        try:
            # Call GPT
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are a call analysis expert. Always respond with valid JSON."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=1000,
                response_format={"type": "json_object"}
            )

            # Parse response
            content = response.choices[0].message.content
            data = json.loads(content)

            return CallSummary(
                call_sid=request.call_sid,
                summary=data.get("summary", "No summary generated"),
                key_points=data.get("key_points", []),
                customer_needs=data.get("customer_needs", []),
                objections=data.get("objections", []),
                next_steps=data.get("next_steps", []),
                sentiment_summary=data.get("sentiment_summary", "neutral"),
                interest_level=data.get("interest_level", "unknown"),
                topics_discussed=data.get("topics_discussed", []),
                customer_questions=data.get("customer_questions", []),
                commitments_made=data.get("commitments_made", [])
            )

        except Exception as e:
            logger.error(f"Error generating summary: {e}")
            # Return basic summary on error
            return CallSummary(
                call_sid=request.call_sid,
                summary=f"Call with {customer_name}. Outcome: {outcome}.",
                key_points=["Summary generation failed"],
                next_steps=["Review call manually"]
            )

    def _format_transcript(self, transcript: List[Dict[str, str]]) -> str:
        """Format transcript for prompt"""
        lines = []
        for msg in transcript:
            speaker = msg.get("speaker", "unknown").upper()
            text = msg.get("text", "")
            if speaker == "BOT":
                speaker = "AGENT"
            elif speaker == "CUSTOMER":
                speaker = "CUSTOMER"
            lines.append(f"{speaker}: {text}")
        return "\n".join(lines)


# ============================================================================
# SUMMARY SERVICE
# ============================================================================

class CallSummaryService:
    """
    Service for managing call summaries.
    """

    def __init__(self):
        self.generator = CallSummaryGenerator()

    def generate_and_save(self, call_sid: str) -> Optional[CallSummary]:
        """
        Generate summary for a call and save to database.

        Args:
            call_sid: The call to summarize

        Returns:
            Generated CallSummary or None if failed
        """
        from app.db.db import CallDB

        # Get call data
        call = CallDB.get_call(call_sid)
        if not call:
            logger.warning(f"Call not found: {call_sid}")
            return None

        # Get messages
        messages = CallDB.get_messages(call_sid)
        if not messages:
            logger.info(f"No messages for call: {call_sid}")
            return None

        # Build transcript
        transcript = [
            {"speaker": m["speaker"], "text": m["message_text"]}
            for m in messages
            if m.get("message_text")
        ]

        # Build metadata
        metadata = {
            "customer_name": call.get("customer_name"),
            "customer_phone": call.get("customer_phone"),
            "duration": call.get("duration"),
            "outcome": call.get("outcome"),
            "sentiment": call.get("sentiment"),
            "interested": call.get("interested")
        }

        # Generate summary
        request = SummaryRequest(
            call_sid=call_sid,
            transcript=transcript,
            call_metadata=metadata
        )

        summary = self.generator.generate_summary(request)

        # Save to database
        self._save_summary(call_sid, summary)

        logger.info(f"Generated summary for call {call_sid}")
        return summary

    def get_summary(self, call_sid: str) -> Optional[CallSummary]:
        """Get existing summary for a call"""
        from app.db.db import CallDB

        call = CallDB.get_call(call_sid)
        if not call:
            return None

        # Check if summary exists in metadata
        metadata = call.get("metadata")
        if metadata:
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except:
                    metadata = {}

            summary_data = metadata.get("summary")
            if summary_data:
                return CallSummary(call_sid=call_sid, **summary_data)

        return None

    def _save_summary(self, call_sid: str, summary: CallSummary):
        """Save summary to call metadata"""
        import sqlite3
        from app.db.db import DB_PATH

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get existing metadata
        cursor.execute("SELECT metadata FROM calls WHERE call_sid = ?", (call_sid,))
        row = cursor.fetchone()

        metadata = {}
        if row and row["metadata"]:
            try:
                metadata = json.loads(row["metadata"])
            except:
                metadata = {}

        # Add summary
        metadata["summary"] = {
            "summary": summary.summary,
            "key_points": summary.key_points,
            "customer_needs": summary.customer_needs,
            "objections": summary.objections,
            "next_steps": summary.next_steps,
            "sentiment_summary": summary.sentiment_summary,
            "interest_level": summary.interest_level,
            "topics_discussed": summary.topics_discussed,
            "customer_questions": summary.customer_questions,
            "commitments_made": summary.commitments_made,
            "generated_at": summary.generated_at
        }

        # Update
        cursor.execute(
            "UPDATE calls SET metadata = ? WHERE call_sid = ?",
            (json.dumps(metadata), call_sid)
        )
        conn.commit()
        conn.close()


# ============================================================================
# SINGLETON
# ============================================================================

_summary_service: Optional[CallSummaryService] = None

def get_summary_service() -> CallSummaryService:
    """Get or create CallSummaryService singleton"""
    global _summary_service
    if _summary_service is None:
        _summary_service = CallSummaryService()
    return _summary_service
