# test_with_audio.py - Test with real MP3/WAV file
"""
Process real audio file through the call session
Tests Whisper transcription and bot response
"""

import asyncio
import base64
import audioop
import wave
import os
from pathlib import Path
from unittest.mock import AsyncMock
from pydub import AudioSegment
from call_session import CallSession
from services.call_processor import CallProcessor
from services.conversation_agent import CallType
from services.script_manager import ScriptManager


def convert_audio_to_8k_mono(input_file):
    """
    Convert any audio file (MP3, WAV, etc) to 8kHz mono WAV
    Returns path to converted file
    """
    print(f"🔄 Converting {input_file}...")
    
    # Load audio
    audio = AudioSegment.from_file(input_file)
    
    # Convert to 8kHz mono
    audio = audio.set_frame_rate(8000).set_channels(1)
    
    # Export as WAV
    output_file = "temp_converted_8k.wav"
    audio.export(output_file, format="wav")
    
    print(f"[OK] Converted to {output_file} (8kHz mono)")
    print(f"   Duration: {len(audio) / 1000:.1f}s\n")
    
    return output_file


async def send_wav_to_session(session, wav_file):
    """
    Send WAV file to session as if it came from Twilio
    Chunks it into 20ms packets
    """
    print(f"📡 Sending audio to session...\n")
    
    with wave.open(wav_file, 'rb') as wav:
        sample_rate = wav.getframerate()
        
        if sample_rate != 8000:
            print(f"[WARN]  Warning: Sample rate is {sample_rate}Hz, expected 8000Hz")
            print(f"   Use convert_audio_to_8k_mono() first\n")
            return
        
        # Read 20ms chunks (160 samples at 8kHz)
        chunk_size = 160
        chunk_count = 0
        
        while True:
            # Read PCM16 data
            pcm16_bytes = wav.readframes(chunk_size)
            if len(pcm16_bytes) < chunk_size * 2:  # 2 bytes per sample
                break
            
            # Convert to mulaw (like Twilio sends)
            mulaw_bytes = audioop.lin2ulaw(pcm16_bytes, 2)
            
            # Base64 encode (like Twilio payload)
            payload = base64.b64encode(mulaw_bytes).decode('utf-8')
            
            # Send to session - THIS CALLS handle_media()
            await session.handle_media(payload)
            
            # Real-time simulation
            await asyncio.sleep(0.02)  # 20ms per chunk
            
            chunk_count += 1
            if chunk_count % 50 == 0:  # Log every second
                elapsed = chunk_count * 0.02
                print(f"   📦 {elapsed:.1f}s sent...")
        
        total_duration = chunk_count * 0.02
        print(f"\n[OK] Sent {chunk_count} chunks ({total_duration:.1f}s total)\n")


async def test_with_audio_file(audio_file):
    """
    Main test function
    Processes audio file through call session
    """
    
    print("\n" + "="*70)
    print(f"🎤 TESTING WITH AUDIO FILE: {audio_file}")
    print("="*70 + "\n")
    
    # Check if file exists
    if not os.path.exists(audio_file):
        print(f"[ERROR] File not found: {audio_file}")
        print(f"   Current directory: {os.getcwd()}")
        return
    
    # Convert to 8kHz mono WAV if needed
    file_ext = Path(audio_file).suffix.lower()
    if file_ext in ['.mp3', '.m4a', '.ogg', '.flac']:
        wav_file = convert_audio_to_8k_mono(audio_file)
    elif file_ext == '.wav':
        # Check if already 8kHz
        with wave.open(audio_file, 'rb') as w:
            if w.getframerate() != 8000 or w.getnchannels() != 1:
                wav_file = convert_audio_to_8k_mono(audio_file)
            else:
                wav_file = audio_file
    else:
        print(f"[ERROR] Unsupported file type: {file_ext}")
        return
    
    # Setup session
    print("🔧 Setting up call session...")
    mock_ws = AsyncMock()
    script = ScriptManager().get_script("banking_agent")
    processor = CallProcessor(CallType.OUTBOUND, script)
    
    session = CallSession(
        ws=mock_ws,
        stream_sid="TEST_AUDIO_123",
        call_sid="TEST_AUDIO_456",
        processor=processor
    )
    
    print("[OK] Session created\n")
    
    # Bot is NOT speaking (so customer audio will be processed)
    session.bot_speaking = False
    print(f"🤖 Bot state: bot_speaking = {session.bot_speaking}")
    print(f"   (Customer audio will be processed)\n")
    
    # Send audio
    print("👤 Processing customer audio...\n")
    await send_wav_to_session(session, wav_file)
    
    # Wait for Whisper to process
    print("⏳ Waiting for Whisper transcription...")
    await asyncio.sleep(5)
    
    # Show results
    print("\n" + "="*70)
    print("📊 RESULTS:")
    print("="*70)
    
    if len(session.processor.conversation_history) > 0:
        for msg in session.processor.conversation_history:
            role = msg['role']
            content = msg['content']
            emoji = "👤" if role == "user" else "🤖"
            print(f"{emoji} {role.upper()}: {content}")
    else:
        print("[WARN]  No messages in conversation history")
        print(f"   Buffer size: {len(session.buffer)} bytes")
    
    print("="*70 + "\n")
    
    # Cleanup
    await session.close()
    
    # Delete temp file
    if wav_file == "temp_converted_8k.wav" and os.path.exists(wav_file):
        os.remove(wav_file)
        print("🧹 Cleaned up temp file\n")


async def main():
    """
    Run test with audio file
    Usage: python test_with_audio.py
    Then it will ask for file path
    """
    
    # Option 1: Hardcode your audio file
    audio_file = r"F:\output.mp3"  # Change this to your file
    
    # Option 2: Ask user for file
    if not os.path.exists(audio_file):
        print("\n📁 Enter path to audio file (MP3, WAV, etc):")
        audio_file = input("   > ").strip().strip('"')
    
    if os.path.exists(audio_file):
        await test_with_audio_file(audio_file)
    else:
        print(f"\n[ERROR] File not found: {audio_file}")
        print(f"   Current directory: {os.getcwd()}")
        print(f"\n💡 Put your audio file in the same directory or provide full path\n")


if __name__ == "__main__":
    print("""
╔════════════════════════════════════════════════════════════════╗
║                   AUDIO FILE TEST SCRIPT                       ║
║                                                                ║
║  This script will:                                             ║
║  1. Load your audio file (MP3, WAV, etc)                       ║
║  2. Convert to 8kHz mono                                       ║
║  3. Send to call session in 20ms chunks                        ║
║  4. Run through Whisper transcription                          ║
║  5. Get bot response                                           ║
║  6. Show conversation                                          ║
╚════════════════════════════════════════════════════════════════╝
    """)
    
    asyncio.run(main())