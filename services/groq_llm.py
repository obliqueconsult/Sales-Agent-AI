# services/groq_llm.py - Ultra-fast LLM using Groq (llama-4)
"""
Groq LLM Service - Ultra-low latency language model (~300-500ms)

Compared to OpenAI GPT-4o (~2000ms), Groq offers 5-7x faster inference
using their custom LPU (Language Processing Unit) hardware.

Environment Variables:
    GROQ_API_KEY: Your Groq API key
    LLM_PROVIDER=groq: Enable Groq (default: openai)
    GROQ_MODEL: Model to use (default: llama-3.3-70b-versatile)
"""

import os
import asyncio
import time
import logging
from typing import List, Dict, Optional, AsyncGenerator

logger = logging.getLogger(__name__)


class GroqLLMService:
    """
    Ultra-fast LLM using Groq's LPU

    Key Features:
    - 5-7x faster than OpenAI GPT-4o
    - Streaming support for even lower perceived latency
    - Compatible with OpenAI API format
    """

    def __init__(self, model: str = None):
        """
        Initialize Groq client

        Args:
            model: Groq model to use (default: llama-3.3-70b-versatile)
        """
        self.api_key = os.getenv("GROQ_API_KEY") or ""

        if not self.api_key:
            raise ValueError("Missing GROQ_API_KEY environment variable")

        self.model = model or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.client = None
        self._init_client()

        print("=" * 60)
        print("🚀 GROQ LLM SERVICE INITIALIZED")
        print(f"   ⚡ Model: {self.model}")
        print(f"   🎯 Expected latency: 300-500ms (5-7x faster than GPT)")
        print("=" * 60)

    def _init_client(self):
        """Initialize Groq client with detailed error handling"""
        try:
            print("\n🔧 Initializing Groq client...")
            print(f"   Attempting to import from 'groq' package...")
            
            from groq import AsyncGroq
            print(f"   ✅ AsyncGroq imported successfully")
            
            print(f"   Creating AsyncGroq instance...")
            print(f"   API Key: {self.api_key[:20]}...{self.api_key[-4:]}")
            
            self.client = AsyncGroq(api_key=self.api_key)
            print(f"   ✅ Groq client created")
            print(f"   Model: {self.model}")
            
        except ImportError as e:
            print(f"   ❌ ImportError: {e}")
            print(f"   Install groq: pip install groq")
            raise
        except Exception as e:
            print(f"   ❌ Unexpected error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            raise

    async def get_response(
        self,
        messages: List[Dict],
        max_tokens: int = 100,
        temperature: float = 0.7
    ) -> str:
        """
        Get response from Groq (async)

        Args:
            messages: List of {"role": "...", "content": "..."} messages
            max_tokens: Maximum tokens in response
            temperature: Response creativity (0.0-1.0)

        Returns:
            Response text
        """
        start_time = time.time()

        print(f"\n{'='*60}")
        print(f"🚀 GROQ LLM REQUEST")
        print(f"{'='*60}")
        print(f"📊 Messages: {len(messages)}")
        print(f"🔧 Model: {self.model}, max_tokens={max_tokens}")

        try:
            # Use async client directly
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )

            result = response.choices[0].message.content.strip()
            elapsed = (time.time() - start_time) * 1000

            print(f"⏱️ Groq latency: {elapsed:.0f}ms")
            print(f"📤 Response: '{result[:100]}...'")
            print(f"{'='*60}\n")

            return result

        except Exception as e:
            print(f"❌ Groq error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            raise
    # services/groq_llm.py
    """
    PATCH 1: Add streaming support to GroqLLMService

    ADD these methods to the existing GroqLLMService class:
    """

    # ADD after the existing get_response method:

    # async def stream_response(
    #     self, 
    #     messages: List[Dict], 
    #     max_tokens: int = 100, 
    #     temperature: float = 0.7
    # ) -> AsyncGenerator[str, None]:
    #     """
    #     Stream LLM response token by token.
        
    #     Yields text chunks as they're generated.
    #     """
    #     try:
    #         model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
            
    #         response = await self.client.chat.completions.create(
    #             model=model,
    #             messages=messages,
    #             max_tokens=max_tokens,
    #             temperature=temperature,
    #             stream=True  # Enable streaming
    #         )
            
    #         async for chunk in response:
    #             if chunk.choices[0].delta.content:
    #                 yield chunk.choices[0].delta.content
                    
    #     except Exception as e:
    #         logger.error(f"Groq streaming error: {e}")
    #         yield ""

    async def get_response_with_streaming(
        self,
        messages: List[Dict],
        max_tokens: int = 100,
        temperature: float = 0.7
    ) -> tuple[str, List[str]]:
        """
        Get full response + stream chunks for early TTS start.
        
        Returns:
            (full_response, chunks_list)
        """
        chunks = []
        async for chunk in self.stream_response(messages, max_tokens, temperature):
            chunks.append(chunk)
        
        return ("".join(chunks), chunks)

    async def get_response_streaming(
    self,
    messages: List[Dict],
    max_tokens: int = 100,
    temperature: float = 0.7
) -> AsyncGenerator[str, None]:
        """
        STREAMING: Get response chunks as they are generated

        Yields: text chunks as they arrive

        This provides even lower perceived latency as the first few words
        appear in ~100-200ms instead of waiting for full response.
        """
        start_time = time.time()
        first_chunk_time = None
        full_response = []

        print(f"\n{'='*60}")
        print(f"🚀 GROQ LLM STREAMING REQUEST")
        print(f"{'='*60}")
        print(f"📊 Messages: {len(messages)}")

        try:
            # Use async streaming directly (no executor needed)
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=True
            )

            # Use async for to iterate
            async for chunk in stream:
                if chunk.choices[0].delta.content:
                    content = chunk.choices[0].delta.content

                    if first_chunk_time is None:
                        first_chunk_time = time.time()
                        ttfb = (first_chunk_time - start_time) * 1000
                        print(f"⚡ Groq TTFB: {ttfb:.0f}ms (first token)")

                    full_response.append(content)
                    yield content

            total_time = (time.time() - start_time) * 1000
            ttfb = (first_chunk_time - start_time) * 1000 if first_chunk_time else 0

            print(f"✅ Groq stream complete: TTFB={ttfb:.0f}ms, Total={total_time:.0f}ms")
            print(f"📤 Full response: '{''.join(full_response)[:100]}...'")
            print(f"{'='*60}\n")

        except Exception as e:
            print(f"❌ Groq streaming error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            raise
    
    # Alias for compatibility
    stream_response = get_response_streaming

class LLMService:
    """
    Unified LLM service that selects between Groq (fast) and OpenAI

    Environment Variables:
        LLM_PROVIDER=groq: Use Groq (~300-500ms)
        LLM_PROVIDER=openai: Use OpenAI GPT (~2000ms)
    """

    def __init__(self):
        """Initialize the appropriate LLM backend"""
        self.provider = os.getenv("LLM_PROVIDER", "groq").lower()

        print(f"🎯 LLM Provider selected: {self.provider.upper()}")

        if self.provider == "groq":
            try:
                self.service = GroqLLMService()
                print("✅ Using Groq LLM (ultra-fast)")
            except Exception as e:
                print(f"⚠️ Groq failed: {e}")
                print("🔄 Falling back to OpenAI...")
                self.provider = "openai"
                self.service = None
        else:
            self.service = None  # Will use OpenAI via conversation_agent

    def is_groq(self) -> bool:
        """Check if using Groq"""
        return self.provider == "groq" and self.service is not None

    async def get_response(
        self,
        messages: List[Dict],
        max_tokens: int = 100,
        temperature: float = 0.7
    ) -> str:
        """Get LLM response using configured provider"""
        if self.is_groq():
            return await self.service.get_response(messages, max_tokens, temperature)
        else:
            raise NotImplementedError("Use OpenAI client directly for non-Groq")

    async def get_response_streaming(
        self,
        messages: List[Dict],
        max_tokens: int = 100,
        temperature: float = 0.7
    ) -> AsyncGenerator[str, None]:
        """Get streaming LLM response"""
        if self.is_groq():
            async for chunk in self.service.get_response_streaming(messages, max_tokens, temperature):
                yield chunk
        else:
            raise NotImplementedError("Use OpenAI client directly for non-Groq")


# =============================================================================
# QUICK TEST
# =============================================================================

if __name__ == "__main__":
    async def test():
        print("\n🧪 Testing Groq LLM Service...")

        try:
            service = GroqLLMService()

            messages = [
                {"role": "system", "content": "You are a helpful assistant. Respond in 1-2 sentences."},
                {"role": "user", "content": "What is 2+2?"}
            ]

            # Test non-streaming
            print("\n📥 Testing non-streaming...")
            result = await service.get_response(messages)
            print(f"Result: {result}")

            # Test streaming
            print("\n📥 Testing streaming...")
            full_response = []
            async for chunk in service.get_response_streaming(messages):
                full_response.append(chunk)
                print(chunk, end="", flush=True)
            print(f"\nFull: {''.join(full_response)}")

            print("\n✅ Groq LLM test completed!")

        except Exception as e:
            print(f"❌ Test failed: {e}")
            import traceback
            traceback.print_exc()

    asyncio.run(test())
