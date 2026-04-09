import os
from google.cloud import speech
from pydub import AudioSegment
import io

os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = r'F:\sistemsai\v_agent\call_agent\gts\pure-episode-464818-m0-f47aec835271.json'

def transcribe_large_file(mp3_file):
    """Transcribe large audio by splitting into chunks with anti-hallucination settings"""
    
    print("Loading audio file...")
    audio = AudioSegment.from_mp3(mp3_file)
    
    # Normalize audio to prevent quiet sections
    audio = audio.normalize()
    
    # Convert to optimal format
    audio = audio.set_channels(1).set_frame_rate(16000)
    
    # Remove silence to prevent hallucination
    # Only process chunks that have actual audio
    from pydub.silence import detect_nonsilent
    
    print("Detecting speech segments...")
    nonsilent_ranges = detect_nonsilent(
        audio,
        min_silence_len=1000,  # 1 second of silence
        silence_thresh=audio.dBFS - 14  # Adjust based on your audio
    )
    
    if not nonsilent_ranges:
        print("No speech detected in audio!")
        return ""
    
    print(f"Found {len(nonsilent_ranges)} speech segments")
    
    client = speech.SpeechClient()
    
    # Better config to reduce hallucination
    config = speech.RecognitionConfig(
        encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
        sample_rate_hertz=16000,
        language_code="ur-PK",
        alternative_language_codes=["en-US"],
        enable_automatic_punctuation=True,
        profanity_filter=False,
        use_enhanced=True,  # Better model, less hallucination
        model="default",
        
        # These help reduce hallucination
        speech_contexts=[
            speech.SpeechContext(
                phrases=[
                    # Add your banking/business terms here
                    "account", "balance", "card", "credit", "debit",
                    "payment", "transaction", "bank", "service"
                ],
                boost=10.0
            )
        ],
    )
    
    full_transcript = ""
    
    # Split into 45-second chunks (safer than 60 seconds)
    chunk_length_ms = 45000
    
    for i, (start, end) in enumerate(nonsilent_ranges, 1):
        print(f"\nProcessing segment {i}/{len(nonsilent_ranges)}...")
        
        segment = audio[start:end]
        
        # Skip very short segments (likely noise)
        if len(segment) < 500:  # Less than 0.5 seconds
            print(f"  Skipping (too short)")
            continue
        
        # Further split long segments into chunks
        for chunk_start in range(0, len(segment), chunk_length_ms):
            chunk = segment[chunk_start:chunk_start + chunk_length_ms]
            
            # Skip if chunk is too quiet (likely silence/noise)
            if chunk.dBFS < -40:
                print(f"  Skipping chunk (too quiet: {chunk.dBFS:.1f} dBFS)")
                continue
            
            print(f"  Transcribing chunk ({len(chunk)/1000:.1f}s, {chunk.dBFS:.1f} dBFS)...")
            
            # Export chunk to bytes
            buffer = io.BytesIO()
            chunk.export(buffer, format="wav")
            content = buffer.getvalue()
            
            # Skip if content is too small (likely empty)
            if len(content) < 1000:
                continue
            
            audio_data = speech.RecognitionAudio(content=content)
            
            try:
                response = client.recognize(config=config, audio=audio_data)
                
                if response.results:
                    for result in response.results:
                        transcript = result.alternatives[0].transcript
                        confidence = result.alternatives[0].confidence
                        
                        # Filter out low confidence results (likely hallucinations)
                        if confidence > 0.5:  # Adjust threshold as needed
                            print(f"  ✓ [{confidence*100:.0f}%]: {transcript}")
                            full_transcript += transcript + " "
                        else:
                            print(f"  ✗ Low confidence ({confidence*100:.0f}%): {transcript}")
                else:
                    print(f"  (no speech detected)")
                    
            except Exception as e:
                print(f"  Error: {e}")
                continue
    
    print("\n" + "="*70)
    print("FULL TRANSCRIPT:")
    print("="*70)
    print(full_transcript.strip())
    
    # Save to file
    with open(r"F:\output_transcript.txt", "w", encoding="utf-8") as f:
        f.write(full_transcript.strip())
    
    print("\n✓ Transcript saved!")
    
    return full_transcript.strip()


if __name__ == "__main__":
    mp3_file = r"F:\output.mp3"
    transcribe_large_file(mp3_file)