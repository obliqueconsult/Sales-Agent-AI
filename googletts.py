from faster_whisper import WhisperModel

def transcribe_with_faster_whisper(mp3_file):
    """Faster Whisper with anti-hallucination settings"""
    
    print("Loading Faster Whisper model...")
    model = WhisperModel("medium", device="cpu", compute_type="int8")
    
    print("Transcribing...")
    segments, info = model.transcribe(
        mp3_file,
        language="ur",
        task="transcribe",
        
        # Anti-hallucination settings
        condition_on_previous_text=False,  # Critical!
        temperature=0.0,
        compression_ratio_threshold=2.4,
        log_prob_threshold=-1.0,
        no_speech_threshold=0.6,
        
        # VAD filter
        vad_filter=True,
        vad_parameters=dict(
            threshold=0.5,
            min_speech_duration_ms=250,
            min_silence_duration_ms=2000,
        ),
    )
    
    print(f"\nDetected language: {info.language} ({info.language_probability*100:.0f}%)")
    
    full_transcript = ""
    
    for segment in segments:
        # Filter by confidence (no_speech_prob)
        if segment.no_speech_prob < 0.8:  # Less than 80% silence probability
            print(f"[{segment.start:.2f}s -> {segment.end:.2f}s] {segment.text}")
            full_transcript += segment.text + " "
        else:
            print(f"[{segment.start:.2f}s -> {segment.end:.2f}s] (filtered - likely silence)")
    
    print("\n" + "="*70)
    print("FULL TRANSCRIPT:")
    print("="*70)
    print(full_transcript.strip())
    
    with open(r"F:\output_transcript.txt", "w", encoding="utf-8") as f:
        f.write(full_transcript.strip())
    
    print("\n✓ Done!")
    
    return full_transcript.strip()

mp3_file = r"F:\output.mp3"
transcribe_with_faster_whisper(mp3_file)