# services/conversation_agent.py - FIXED WITH FLEXIBLE Q&A
import os
from typing import Dict, List, Optional
from abc import ABC, abstractmethod
from enum import Enum
from openai import AsyncAzureOpenAI

class CallType(Enum):
    OUTBOUND = "outbound"
    INBOUND = "inbound"

class ConversationStage(Enum):
    """Track conversation stages for script compliance"""
    AWAITING_IDENTITY = "AWAITING_IDENTITY"
    IDENTITY_CONFIRMED = "IDENTITY_CONFIRMED"
    AWAITING_PERMISSION = "AWAITING_PERMISSION"
    QUALIFICATION = "QUALIFICATION"
    CONVERSION = "CONVERSION"
    CLOSING = "CLOSING"

class ConversationAgent(ABC):
    @abstractmethod
    async def get_response(self, user_text: str, conversation_history: List[Dict]) -> str:
        pass

class OutboundCallAgent(ConversationAgent):
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.current_stage = ConversationStage.AWAITING_IDENTITY
        self.current_question_index = 0
        self.qualification_questions = self.config.get("qualification_questions", [])
        self.collected_info = {}
        
        print(f"📋 Agent initialized with config: {list(self.config.keys())}")
        print(f"🎯 Starting stage: {self.current_stage.value}")
    
    def get_opening_message(self, customer_name, customer_phone) -> str:
        """Get opening message from config with template replacement"""
        opening = self.config.get("opening_message", "Hello, am I speaking with you?")
        
        customer_name = customer_name or "Customer"
        customer_phone = customer_phone or "Unknown"
        company = self.config.get("company", "Our Company")
        
        opening = opening.replace("{customer_name}", customer_name)
        opening = opening.replace("{customer_phone}", customer_phone)
        opening = opening.replace("{company}", company)
        
        print(f"📢 Opening message: {opening}")
        print(f"🎯 Current stage: {self.current_stage.value}")
        return opening
    
    def _is_question(self, text: str) -> bool:
        """Detect if user is asking a question - AGGRESSIVE MODE"""
        text_lower = text.lower().strip()
        
        print(f"🔍 Checking if question: '{text_lower}'")
        
        # Question mark = always a question
        if "?" in text:
            print(f"   ✓ Question mark found")
            return True
        
        # WH-words in short sentences
        wh_words = ["who", "what", "where", "when", "why", "how", "which", "ask", "tell", "explain", "describe"]
        words = text_lower.split()
        
        if len(words) <= 10:
            for wh in wh_words:
                if wh in words:
                    print(f"   ✓ WH-word '{wh}' in short sentence")
                    return True
        
        # Question starters
        question_starters = [
            "who", "what", "where", "when", "why", "how", "which",
            "can you", "could you", "would you", "will you",
            "do you", "does", "did", "is it", "is this", "are you", 
            "are there", "tell me", "explain", "describe",
            "please", "i want to", "i'd like to", "i wanna know",
            "let me know", "could i", "can i",
            "would i", "will i", "am i",
            "is there", "are there",
            "ask you", "asking you", "asking"

        ]
        
        for starter in question_starters:
            if text_lower.startswith(starter):
                print(f"   ✓ Starts with '{starter}'")
                return True
        
        # Question patterns (anywhere)
        question_patterns = [
            "who are you", "who is this", "what company", "which company",
            "what is", "what are", "what does", "what do",
            "how does", "how can", "how do", "how much", "how many",
            "why is", "why are", "why does",
            "tell me about", "tell me more", "explain",
            "can you tell", "could you explain",
            "i want to know", "i'd like to know", "i wanna know",
            "let me know", "do you offer", "do you provide",
            "is it true", "is this true", "are you able", "are there any",
            "do you have", "do you know",
            "ask you", "asking you", "asking"
        ]
        
        for pattern in question_patterns:
            if pattern in text_lower:
                print(f"   ✓ Pattern '{pattern}'")
                return True
        
        print(f"   ✗ Not a question")
        return False
    
    def _is_positive_response(self, text: str) -> bool:
        """Check if response is positive"""
        text_lower = text.lower().strip()
        positive_keywords = self.config.get("positive_responses", [
            "yes", "yeah", "yep", "sure", "okay", "ok", "go ahead", 
            "speaking", "this is he", "this is she", "correct", "right"
        ])
        
        for keyword in positive_keywords:
            if keyword in text_lower:
                return True
        
        if len(text_lower.split()) <= 2 and any(word in text_lower for word in ["yes", "yeah", "ok", "sure"]):
            return True
        
        return False
    
    def _is_negative_response(self, text: str) -> bool:
        """Check if response is negative"""
        text_lower = text.lower().strip()
        negative_keywords = self.config.get("negative_responses", [
            "no", "nope", "not interested", "busy", "later", 
            "wrong person", "wrong number"
        ])
        
        for keyword in negative_keywords:
            if keyword in text_lower:
                return True
        
        return False
    
    def _extract_interest_level(self, text: str) -> str:
        """Determine customer interest level from their response"""
        text_lower = text.lower()
        
        high_signals = self.config.get("interest_detection_rules", {}).get("high_interest_signals", [])
        medium_signals = self.config.get("interest_detection_rules", {}).get("medium_interest_signals", [])
        low_signals = self.config.get("interest_detection_rules", {}).get("low_interest_signals", [])
        
        for signal in low_signals:
            if signal in text_lower:
                return "low"
        
        for signal in high_signals:
            if signal in text_lower:
                return "high"
        
        for signal in medium_signals:
            if signal in text_lower:
                return "medium"
        
        return "medium"
    
    def _build_knowledge_base_context(self) -> str:
        """Build knowledge base context from config - optimized for LLM"""
        kb = self.config.get("knowledge_base", {})
        
        if not kb:
            return ""
        
        context = "\n\n=== KNOWLEDGE BASE ===\n"
        context += "Use this information to answer customer questions:\n\n"
        
        for category, info in kb.items():
            # Format category name nicely
            category_name = category.replace("_", " ").title()
            
            if isinstance(info, dict):
                context += f"{category_name}:\n"
                for key, value in info.items():
                    context += f"  - {key}: {value}\n"
            elif isinstance(info, list):
                context += f"{category_name}:\n"
                for item in info:
                    context += f"  - {item}\n"
            else:
                context += f"{category_name}: {info}\n"
            
            context += "\n"
        
        context += "=" * 50 + "\n"
        return context
    
    async def get_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        """Get response based on conversation stage and user input"""
        
        print(f"\n{'='*60}")
        print(f"🧠 AGENT PROCESSING")
        print(f"{'='*60}")
        print(f"📥 User said: {user_text}")
        print(f"🎯 Current stage: {self.current_stage.value}")
        print(f"📚 History length: {len(conversation_history) if conversation_history else 0}")
        
        # [OK] FIXED: Only answer questions AFTER identity is confirmed
        if self._is_question(user_text):
            if self.current_stage == ConversationStage.AWAITING_IDENTITY:
                print(f"[WARN] Question during identity check - handling normally")
            else:
                print(f"❓ QUESTION DETECTED - Answering from knowledge base")
                answer = await self._answer_question(user_text, conversation_history)
                
                if self.current_stage == ConversationStage.QUALIFICATION:
                    print(f"   📝 In QUALIFICATION - answering then continuing")
                    
                    if self.current_question_index < len(self.qualification_questions):
                        next_q = self.qualification_questions[self.current_question_index]
                        next_question = next_q.get('question', 'Tell me more.')
                        print(f"   ➡ Next question: {next_question}")
                        return f"{answer} Now, {next_question}"
                    else:
                        print(f"   [OK] All questions done - offering consultation")
                        self.current_stage = ConversationStage.CONVERSION
                        consultation = self.config.get('consultation_offer', 'Would you like a consultation?')
                        return f"{answer} {consultation}"
                
                elif self.current_stage == ConversationStage.AWAITING_PERMISSION:
                    print(f"   🔄 In AWAITING_PERMISSION - answering then re-asking")
                    return f"{answer} May I ask you a few quick questions?"
                
                elif self.current_stage == ConversationStage.CONVERSION:
                    print(f"   💼 In CONVERSION - answering then re-offering")
                    consultation = self.config.get('consultation_offer', 'Would you like a consultation?')
                    return f"{answer} {consultation}"
                
                else:
                    return_to_flow = self._get_return_to_flow_message()
                    if return_to_flow:
                        return f"{answer} {return_to_flow}"
                    return answer
        
        # ... rest of stage logic ...

        
        # STAGE 1: AWAITING IDENTITY CONFIRMATION
        if self.current_stage == ConversationStage.AWAITING_IDENTITY:
            print(f"🔍 Checking for identity confirmation...")
            
            # [OK] NEW: Handle "who are you" questions specially
            if self._is_question(user_text) and any(word in user_text.lower() for word in ["who", "what company", "which company"]):
                print(f"❓ Customer asking who we are")
                company = self.config.get("company", "Our Company")
                return f"This is {company}. Am I speaking with {self.config.get('customer_name', 'the right person')}?"
            
            if self._is_positive_response(user_text):
                print(f"[OK] Identity confirmed!")
                self.current_stage = ConversationStage.IDENTITY_CONFIRMED
                response = self.config.get("reason_for_call_message", 
                    "Thank you for confirming. You recently filled out our contact form. May I ask you a few quick questions?")
                self.current_stage = ConversationStage.AWAITING_PERMISSION
                return response
            
            elif self._is_negative_response(user_text):
                print(f"[ERROR] Wrong person")
                self.current_stage = ConversationStage.CLOSING
                return self.config.get("wrong_person_closing", "No worries at all. Thank you for your time!")
            
            else:
                print(f"[WARN] Unclear response, asking for clarification")
                return "I'm sorry, I didn't catch that. Am I speaking with the right person?"        
        # STAGE 2: AWAITING PERMISSION TO ASK QUESTIONS
        elif self.current_stage == ConversationStage.AWAITING_PERMISSION:
            print(f"🔍 Checking for permission...")
            
            if self._is_positive_response(user_text):
                print(f"[OK] Permission granted! Starting qualification")
                self.current_stage = ConversationStage.QUALIFICATION
                self.current_question_index = 0
                
                if self.qualification_questions:
                    first_q = self.qualification_questions[0]
                    question = first_q.get("question", "Which area interests you most?")
                    print(f"❓ Asking question #{self.current_question_index + 1}: {question}")
                    return question
                else:
                    return "Which area are you most interested in: Corporate Tax, VAT, Accounting, or Finance Advisory?"
            
            elif self._is_negative_response(user_text):
                print(f"[ERROR] Permission declined, offering email")
                response = self.config.get("permission_declined_message",
                    "That's perfectly fine. Would you prefer we send you an email with details instead?")
                self.current_stage = ConversationStage.CONVERSION
                return response
            
            else:
                print(f"[WARN] Unclear, re-asking for permission")
                return "May I ask you a few quick questions about your business needs?"
        
        # STAGE 3: QUALIFICATION QUESTIONS
        elif self.current_stage == ConversationStage.QUALIFICATION:
            print(f"🎯 In qualification stage, question #{self.current_question_index + 1}/{len(self.qualification_questions)}")
            
            # Check interest level
            interest_level = self._extract_interest_level(user_text)
            print(f"📊 Interest level detected: {interest_level}")
            
            if interest_level == "low":
                print(f"[ERROR] Low interest detected, moving to closing")
                self.current_stage = ConversationStage.CLOSING
                return self.config.get("not_interested_closing",
                    "No problem at all. If things change, we're here to help. Thank you for your time!")
            
            # Get LLM response (asks next question or offers consultation)
            response = await self._get_qualification_response(user_text, conversation_history)
            
            # Advance question index
            self.current_question_index += 1
            print(f"➡ Advanced to question index: {self.current_question_index}")
            
            # Check if completed all questions
            if self.current_question_index >= len(self.qualification_questions):
                print(f"[OK] All {len(self.qualification_questions)} questions completed")
                print(f"   Moving to CONVERSION stage")
                self.current_stage = ConversationStage.CONVERSION
            
            return response

        # STAGE 4: CONVERSION (Offering consultation)
        elif self.current_stage == ConversationStage.CONVERSION:
            print(f"💼 In conversion stage")
            
            user_lower = user_text.lower()
            
            # Check for time preference
            time_indicators = [
                "week", "monday", "tuesday", "wednesday", "thursday", "friday",
                "tomorrow", "today", "morning", "afternoon", "evening",
                "this week", "next week", "early", "late"
            ]
            
            has_time_reference = any(indicator in user_lower for indicator in time_indicators)
            
            # Positive responses or time mentions
            if self._is_positive_response(user_text) or has_time_reference:
                print(f"[OK] Customer interested in consultation")
                self.current_stage = ConversationStage.CLOSING
                return self.config.get("consultation_confirmed",
                    "Perfect. I've noted your preference. You'll receive a confirmation email shortly. Thank you!")
            
            # Email request
            elif "email" in user_lower or "send" in user_lower:
                print(f"📧 Customer wants email")
                self.current_stage = ConversationStage.CLOSING
                return self.config.get("email_offer_accepted",
                    "Perfect. I'll send you details by email. Thank you!")
            
            # Negative response
            elif self._is_negative_response(user_text):
                print(f"[ERROR] Customer declined")
                self.current_stage = ConversationStage.CLOSING
                return self.config.get("not_interested_closing",
                    "No problem at all. Thank you for your time!")
            
            # [OK] FIXED: Don't go to closing for unclear responses!
            else:
                print(f"[WARN] Unclear response - asking again")
                # Stay in CONVERSION, don't move to CLOSING
                return self.config.get("consultation_offer", 
                    "Would you like to schedule a free consultation?")

        # STAGE 5: CLOSING
        elif self.current_stage == ConversationStage.CLOSING:
            print(f"👋 In closing stage")
            customer_name = self.config.get("customer_name", "there")
            closing = self.config.get("final_closing", f"Thank you, {customer_name}. Have a great day!")
            return closing.replace("{customer_name}", customer_name)
        
        print(f"[WARN] Unknown stage, using LLM fallback")
        return await self._get_llm_response(user_text, conversation_history)
    
    async def _answer_question(self, user_text: str, conversation_history: List[Dict]) -> str:
        """
        Answer customer questions using LLM + Knowledge Base
        Examples: "What is VAT?", "What services do you offer?", "Who are you?"
        """
        try:
            api_key = os.getenv("AZURE_OPENAI_KEY","")
            azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "https://gulm-mi38q625-eastus2.cognitiveservices.azure.com")
            api_version = "2025-01-01-preview"
            gpt_deployment = os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini")

            client = AsyncAzureOpenAI(
                api_key=api_key,
                api_version=api_version,
                azure_endpoint=azure_endpoint
            )

            # Get company details
            company = self.config.get('company', 'our company')
            agent_name = self.config.get('agent_name', 'assistant')
            
            # Build comprehensive knowledge base
            kb_context = self._build_knowledge_base_context()

            # Create intelligent system prompt
            system_prompt = f"""You are {agent_name} from {company}.

    CUSTOMER QUESTION: "{user_text}"

    YOUR TASK: Answer this question BRIEFLY using the knowledge base below.

    {kb_context}

    CRITICAL RULES FOR ANSWERING:
    1. Answer in 1-2 SHORT sentences (maximum 20 words total)
    2. Be direct and helpful
    3. Use information from the KNOWLEDGE BASE above
    4. If question is about services/products, mention relevant ones
    5. If question is about company, give brief company info
    6. If question is definition (What is X?), give concise explanation
    7. DO NOT ask follow-up questions in your answer
    8. DO NOT add extra marketing details

    EXAMPLES:

    Q: "What is VAT?"
    A: "VAT is value-added tax on goods and services. We help with registration and filing."

    Q: "What services do you offer?"
    A: "We offer Corporate Tax, VAT, Accounting, and Finance Advisory services."

    Q: "Who are you?"
    A: "I'm {agent_name} from {company}, a financial advisory firm."

    Q: "What is accounting?"
    A: "Accounting is managing financial records. We handle bookkeeping, reconciliation, and reporting."

    Q: "What is corporate tax?"
    A: "Corporate tax is business income tax. We help with registration, compliance, and filing."

    Q: "Where are you located?"
    A: "We're based in the GCC region, supporting businesses since 2018."

    Q: "How much does it cost?"
    A: "Pricing is tailored to your needs. Our advisor will discuss this in your consultation."

    REMEMBER: Keep it UNDER 20 WORDS! Be helpful but extremely brief."""

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ]

            print(f"🤖 Calling LLM to answer: '{user_text}'")
            
            response = await client.chat.completions.create(
                model=gpt_deployment,
                messages=messages,
                max_tokens=40,  # Allow slightly more for explanations
                temperature=0.2  # Low for consistency
            )

            answer = response.choices[0].message.content.strip()
            
            # Enforce brevity
            if len(answer) > 100:
                # Take first 2 sentences max
                sentences = answer.split('.')
                if len(sentences) > 2:
                    answer = '. '.join(sentences[:2]).strip() + '.'
                else:
                    answer = answer[:97] + "..."
            
            print(f"[OK] Answer: '{answer}' ({len(answer)} chars)")
            
            return answer

        except Exception as e:
            print(f"[ERROR] Error answering question: {e}")
            import traceback
            traceback.print_exc()
            return "Let me continue with the questions."
    
    def _get_return_to_flow_message(self) -> str:
        """Get appropriate message to return to conversation flow"""
        
        # [OK] FIXED: Much shorter, clearer redirects
        stage_returns = {
            ConversationStage.AWAITING_IDENTITY: 
                "Am I speaking with the right person?",
            
            ConversationStage.AWAITING_PERMISSION: 
                "May I ask you a few quick questions?",
            
            ConversationStage.QUALIFICATION: 
                "Now back to my question.",
            
            ConversationStage.CONVERSION: 
                "Would you like a consultation?",
            
            ConversationStage.CLOSING: 
                "Thank you for your time!"
        }
        
        return stage_returns.get(self.current_stage, "")
    
    async def _get_qualification_response(self, user_text: str, conversation_history: List[Dict]) -> str:
        """Get LLM response during qualification stage"""
        
        use_llm = os.getenv("USE_LLM", "false").lower() == "true"
        if not use_llm:
            if self.current_question_index + 1 < len(self.qualification_questions):
                next_q = self.qualification_questions[self.current_question_index + 1]
                return f"Thank you. {next_q.get('question', 'Tell me more.')}"
            else:
                return self.config.get("consultation_offer", "Thank you. Would you be interested in a free consultation?")
        
        try:
            api_key = os.getenv("AZURE_OPENAI_KEY","")
            azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "https://gulm-mi38q625-eastus2.cognitiveservices.azure.com")
            api_version = "2025-01-01-preview"
            gpt_deployment = os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini")

            client = AsyncAzureOpenAI(api_key=api_key, api_version=api_version, azure_endpoint=azure_endpoint)

            system_prompt = self.config.get("system_prompt", "You are a helpful assistant.")
            
            current_q_num = self.current_question_index + 1
            total_questions = len(self.qualification_questions)
            
            # [OK] MODIFIED: Less restrictive context
            context = f"\n\nCONTEXT:\n"
            context += f"- You are on qualification question #{current_q_num} of {total_questions}\n"
            context += f"- Customer just answered: '{user_text}'\n"
            context += f"- You should acknowledge their answer briefly\n"
            
            if self.current_question_index + 1 < len(self.qualification_questions):
                next_q = self.qualification_questions[self.current_question_index + 1]
                next_question = next_q.get("question", "")
                context += f"- Then ask this question: '{next_question}'\n"
            else:
                context += f"- All questions asked. Offer consultation:\n"
                context += f"  '{self.config.get('consultation_offer', 'Would you like a consultation?')}'\n"
            
            context += f"\nYour response must be SHORT (1-2 sentences max)."
            
            full_prompt = system_prompt + context

            messages = [{"role": "system", "content": full_prompt}]
            
            if conversation_history:
                recent_history = conversation_history[-6:]
                for msg in recent_history:
                    if isinstance(msg, dict) and "role" in msg and "content" in msg:
                        messages.append({"role": msg["role"], "content": msg["content"]})
            
            messages.append({"role": "user", "content": user_text})

            response = await client.chat.completions.create(
                model=gpt_deployment,
                messages=messages,
                max_tokens=100,
                temperature=0.8
            )

            response_text = response.choices[0].message.content.strip()
            return response_text

        except Exception as e:
            print(f"[ERROR] LLM Error: {e}")
            if self.current_question_index + 1 < len(self.qualification_questions):
                next_q = self.qualification_questions[self.current_question_index + 1]
                return f"Thank you. {next_q.get('question', 'Tell me more.')}"
            else:
                return self.config.get("consultation_offer", "Would you like a consultation?")
    
    async def _get_llm_response(self, user_text: str, conversation_history: List[Dict]) -> str:
        """Fallback LLM response"""
        use_llm = os.getenv("USE_LLM", "false").lower() == "true"
        if not use_llm:
            return "I apologize, could you please repeat that?"
        
        try:
            api_key = os.getenv("AZURE_OPENAI_KEY", "")
            azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "https://gulm-mi38q625-eastus2.cognitiveservices.azure.com")
            api_version = "2025-01-01-preview"
            gpt_deployment = os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini")

            client = AsyncAzureOpenAI(api_key=api_key, api_version=api_version, azure_endpoint=azure_endpoint)

            system_prompt = self.config.get("system_prompt", "You are a helpful assistant.")
            system_prompt += self._build_knowledge_base_context()
            
            messages = [{"role": "system", "content": system_prompt}]
            
            if conversation_history:
                recent = conversation_history[-4:]
                for msg in recent:
                    if isinstance(msg, dict) and "role" in msg and "content" in msg:
                        messages.append({"role": msg["role"], "content": msg["content"]})
            
            messages.append({"role": "user", "content": user_text})

            response = await client.chat.completions.create(
                model=gpt_deployment,
                messages=messages,
                max_tokens=100,
                temperature=0.7
            )

            return response.choices[0].message.content.strip()

        except Exception as e:
            print(f"[ERROR] Fallback LLM Error: {e}")
            return "I apologize, could you please repeat that?"


class InboundCallAgent(ConversationAgent):
    def __init__(self, config: Dict = None):
        self.config = config or {}
    
    async def get_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        return "Thank you for your call."


class ConversationAgentFactory:
    @staticmethod
    def create_agent(call_type: CallType, config: Dict = None) -> ConversationAgent:
        if call_type == CallType.OUTBOUND:
            return OutboundCallAgent(config)
        else:
            return InboundCallAgent(config)