# test_elevenlabs_voice.py
import os
from elevenlabs.client import ElevenLabs
from elevenlabs import VoiceSettings

# Configuration
API_KEY = ""
VOICE_ID = "56bWURjYFHyYyVf490Dp"
MODEL = "eleven_turbo_v2_5"

# Test texts for different scenarios
TEST_TEXTS = {
    "greeting": "Hello, this is the Oblique Consult team. Am I speaking with Gul Mohammad?",
    "confirmation": "Thank you for confirming. You recently filled out an interest form for an investment consultation.",
    "question": "May I take a few minutes to discuss your investment goals and how we can help?",
    "closing": "Thank you for your time. Have a great day!",
    "numbers": "Your account balance is twenty three thousand four hundred and fifty six rupees.",
    "long_sentence": "We specialize in providing comprehensive financial consulting services, including investment planning, portfolio management, and retirement strategies tailored to your specific needs and goals."
}

# Expression presets to test
EXPRESSION_PRESETS = {
    "ultra_professional": {
        "stability": 0.85,
        "similarity_boost": 0.75,
        "style": 0.0,
        "use_speaker_boost": True,
        "description": "🏦 Ultra Professional - Most stable, formal banking tone"
    },
    "professional": {
        "stability": 0.75,
        "similarity_boost": 0.75,
        "style": 0.0,
        "use_speaker_boost": True,
        "description": "🎙️ Professional - Stable, consistent, formal"
    },
    "balanced": {
        "stability": 0.65,
        "similarity_boost": 0.75,
        "style": 0.15,
        "use_speaker_boost": True,
        "description": "⚖️ Balanced - Mix of professional and friendly"
    },
    "conversational": {
        "stability": 0.50,
        "similarity_boost": 0.75,
        "style": 0.25,
        "use_speaker_boost": True,
        "description": "💬 Conversational - Natural, friendly, engaging"
    },
    "expressive": {
        "stability": 0.35,
        "similarity_boost": 0.75,
        "style": 0.50,
        "use_speaker_boost": True,
        "description": "🎭 Expressive - Emotional, dynamic, engaging"
    },
    "very_expressive": {
        "stability": 0.20,
        "similarity_boost": 0.80,
        "style": 0.75,
        "use_speaker_boost": True,
        "description": "🎪 Very Expressive - Highly emotional, dramatic"
    },
    "calm": {
        "stability": 0.90,
        "similarity_boost": 0.70,
        "style": 0.0,
        "use_speaker_boost": False,
        "description": "😌 Calm - Soothing, gentle, relaxed"
    }
}

def test_single_expression(client, preset_name, preset_config, test_text, filename):
    """Test a single expression preset"""
    print(f"\n{'='*70}")
    print(f"Testing: {preset_config['description']}")
    print(f"{'='*70}")
    print(f"Settings:")
    print(f"  Stability: {preset_config['stability']}")
    print(f"  Similarity Boost: {preset_config['similarity_boost']}")
    print(f"  Style: {preset_config['style']}")
    print(f"  Speaker Boost: {preset_config['use_speaker_boost']}")
    print(f"\nText: '{test_text}'")
    
    try:
        voice_settings = VoiceSettings(
            stability=preset_config['stability'],
            similarity_boost=preset_config['similarity_boost'],
            style=preset_config['style'],
            use_speaker_boost=preset_config['use_speaker_boost']
        )
        
        audio_generator = client.text_to_speech.convert(
            voice_id=VOICE_ID,
            text=test_text,
            model_id=MODEL,
            output_format="mp3_44100_128",  # MP3 for easy playback
            voice_settings=voice_settings
        )
        
        audio_bytes = b"".join(audio_generator)
        
        with open(filename, "wb") as f:
            f.write(audio_bytes)
        
        print(f"✅ Generated: {filename} ({len(audio_bytes)} bytes)")
        return True
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_all_presets():
    """Test all expression presets with the greeting text"""
    print("\n" + "="*70)
    print("🧪 TESTING ALL EXPRESSION PRESETS")
    print("="*70)
    
    client = ElevenLabs(api_key=API_KEY)
    test_text = TEST_TEXTS["greeting"]
    
    results = {}
    for preset_name, preset_config in EXPRESSION_PRESETS.items():
        filename = f"test_{preset_name}.mp3"
        success = test_single_expression(
            client, preset_name, preset_config, test_text, filename
        )
        results[preset_name] = success
    
    # Summary
    print("\n" + "="*70)
    print("📊 TEST SUMMARY")
    print("="*70)
    for preset_name, success in results.items():
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"{preset_name:20s} {status}")
    
    passed = sum(results.values())
    total = len(results)
    print(f"\nTotal: {passed}/{total} passed")

def test_all_texts_single_preset(preset_name="professional"):
    """Test all text samples with a single preset"""
    print("\n" + "="*70)
    print(f"🧪 TESTING ALL TEXT SAMPLES - {preset_name.upper()} PRESET")
    print("="*70)
    
    client = ElevenLabs(api_key=API_KEY)
    preset_config = EXPRESSION_PRESETS[preset_name]
    
    for text_name, text_content in TEST_TEXTS.items():
        filename = f"test_{preset_name}_{text_name}.mp3"
        print(f"\n📝 Testing: {text_name}")
        test_single_expression(
            client, preset_name, preset_config, text_content, filename
        )

def test_custom_settings(stability=0.75, similarity_boost=0.75, style=0.0, use_speaker_boost=True):
    """Test with custom settings"""
    print("\n" + "="*70)
    print("🧪 TESTING CUSTOM SETTINGS")
    print("="*70)
    print(f"Settings:")
    print(f"  Stability: {stability}")
    print(f"  Similarity Boost: {similarity_boost}")
    print(f"  Style: {style}")
    print(f"  Speaker Boost: {use_speaker_boost}")
    
    client = ElevenLabs(api_key=API_KEY)
    test_text = TEST_TEXTS["greeting"]
    
    custom_config = {
        "stability": stability,
        "similarity_boost": similarity_boost,
        "style": style,
        "use_speaker_boost": use_speaker_boost,
        "description": "Custom Settings"
    }
    
    filename = f"test_custom_s{int(stability*100)}_st{int(style*100)}.mp3"
    test_single_expression(client, "custom", custom_config, test_text, filename)

def test_parameter_ranges():
    """Test different parameter values to find optimal settings"""
    print("\n" + "="*70)
    print("🧪 TESTING PARAMETER RANGES")
    print("="*70)
    
    client = ElevenLabs(api_key=API_KEY)
    test_text = TEST_TEXTS["greeting"]
    
    # Test different stability values (most important for banking)
    print("\n📊 Testing Stability Range (0.5 to 1.0):")
    for stability in [0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90]:
        filename = f"test_stability_{int(stability*100)}.mp3"
        config = {
            "stability": stability,
            "similarity_boost": 0.75,
            "style": 0.0,
            "use_speaker_boost": True,
            "description": f"Stability {stability}"
        }
        print(f"\n  Testing stability={stability}")
        test_single_expression(client, f"stability_{stability}", config, test_text, filename)
    
    # Test different style values
    print("\n\n📊 Testing Style Range (0.0 to 0.5):")
    for style in [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]:
        filename = f"test_style_{int(style*100)}.mp3"
        config = {
            "stability": 0.75,
            "similarity_boost": 0.75,
            "style": style,
            "use_speaker_boost": True,
            "description": f"Style {style}"
        }
        print(f"\n  Testing style={style}")
        test_single_expression(client, f"style_{style}", config, test_text, filename)

def compare_models():
    """Compare different ElevenLabs models"""
    print("\n" + "="*70)
    print("🧪 COMPARING MODELS")
    print("="*70)
    
    client = ElevenLabs(api_key=API_KEY)
    test_text = TEST_TEXTS["greeting"]
    
    models = [
        
           # Fastest, newest
        "eleven_turbo_v2",         # Fast
        "eleven_multilingual_v2",  # Multilingual
        "eleven_monolingual_v1"    # Original
    ]
    
    voice_settings = VoiceSettings(
        stability=0.75,
        similarity_boost=0.75,
        style=0.0,
        use_speaker_boost=True
    )
    
    for model in models:
        print(f"\n📊 Testing model: {model}")
        try:
            audio_generator = client.text_to_speech.convert(
                voice_id=VOICE_ID,
                text=test_text,
                model_id=model,
                output_format="mp3_44100_128",
                voice_settings=voice_settings
            )
            
            audio_bytes = b"".join(audio_generator)
            filename = f"test_model_{model}.mp3"
            
            with open(filename, "wb") as f:
                f.write(audio_bytes)
            
            print(f"✅ Generated: {filename} ({len(audio_bytes)} bytes)")
            
        except Exception as e:
            print(f"❌ Model {model} failed: {e}")

def interactive_test():
    """Interactive testing mode"""
    print("\n" + "="*70)
    print("🎮 INTERACTIVE TESTING MODE")
    print("="*70)
    
    client = ElevenLabs(api_key=API_KEY)
    
    while True:
        print("\n" + "-"*70)
        print("Enter settings (or 'q' to quit):")
        
        try:
            stability = input("Stability (0.0-1.0) [0.75]: ").strip()
            if stability.lower() == 'q':
                break
            stability = float(stability) if stability else 0.75
            
            similarity_boost = input("Similarity Boost (0.0-1.0) [0.75]: ").strip()
            similarity_boost = float(similarity_boost) if similarity_boost else 0.75
            
            style = input("Style (0.0-1.0) [0.0]: ").strip()
            style = float(style) if style else 0.0
            
            speaker_boost = input("Speaker Boost (y/n) [y]: ").strip().lower()
            speaker_boost = speaker_boost != 'n'
            
            text = input("Text [default greeting]: ").strip()
            text = text if text else TEST_TEXTS["greeting"]
            
            # Generate
            print("\n🎤 Generating audio...")
            voice_settings = VoiceSettings(
                stability=stability,
                similarity_boost=similarity_boost,
                style=style,
                use_speaker_boost=speaker_boost
            )
            
            audio_generator = client.text_to_speech.convert(
                voice_id=VOICE_ID,
                text=text,
                model_id=MODEL,
                output_format="mp3_44100_128",
                voice_settings=voice_settings
            )
            
            audio_bytes = b"".join(audio_generator)
            filename = f"test_interactive_{int(stability*100)}_{int(style*100)}.mp3"
            
            with open(filename, "wb") as f:
                f.write(audio_bytes)
            
            print(f"✅ Generated: {filename}")
            print(f"   Size: {len(audio_bytes)} bytes")
            
        except ValueError as e:
            print(f"❌ Invalid input: {e}")
        except Exception as e:
            print(f"❌ Error: {e}")

def main():
    """Main menu"""
    print("="*70)
    print("🎤 ELEVENLABS VOICE TESTING & TWEAKING SUITE")
    print("="*70)
    print(f"\n📋 Configuration:")
    print(f"   Voice ID: {VOICE_ID}")
    print(f"   Model: {MODEL}")
    print(f"   API Key: {API_KEY[:20]}...{API_KEY[-10:]}")
    
    while True:
        print("\n" + "="*70)
        print("SELECT TEST MODE:")
        print("="*70)
        print("1. Test All Expression Presets (7 presets)")
        print("2. Test All Text Samples (single preset)")
        print("3. Test Custom Settings")
        print("4. Test Parameter Ranges (stability & style)")
        print("5. Compare Models")
        print("6. Interactive Testing Mode")
        print("7. Quick Test (professional preset only)")
        print("q. Quit")
        
        choice = input("\nEnter choice: ").strip().lower()
        
        if choice == '1':
            test_all_presets()
        elif choice == '2':
            preset = input("Enter preset name [professional]: ").strip() or "professional"
            test_all_texts_single_preset(preset)
        elif choice == '3':
            try:
                stability = float(input("Stability (0.0-1.0) [0.75]: ").strip() or 0.75)
                similarity = float(input("Similarity Boost (0.0-1.0) [0.75]: ").strip() or 0.75)
                style = float(input("Style (0.0-1.0) [0.0]: ").strip() or 0.0)
                boost = input("Speaker Boost (y/n) [y]: ").strip().lower() != 'n'
                test_custom_settings(stability, similarity, style, boost)
            except ValueError:
                print("❌ Invalid input")
        elif choice == '4':
            test_parameter_ranges()
        elif choice == '5':
            compare_models()
        elif choice == '6':
            interactive_test()
        elif choice == '7':
            client = ElevenLabs(api_key=API_KEY)
            preset_config = EXPRESSION_PRESETS["professional"]
            test_single_expression(
                client, "professional", preset_config, 
                TEST_TEXTS["greeting"], "test_quick.mp3"
            )
        elif choice == 'q':
            print("\n👋 Goodbye!")
            break
        else:
            print("❌ Invalid choice")

if __name__ == "__main__":
    main()