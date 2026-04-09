# services/tts_service.py
from google.cloud import texttospeech

class TTSService:
    def __init__(self, lang="en-US", voice="en-US-Wavenet-D", sample_rate=8000):
        self.client = texttospeech.TextToSpeechClient()
        self.lang = lang
        self.voice = voice
        self.sample_rate = sample_rate

    def synthesize(self, text: str) -> bytes:
        synthesis_input = texttospeech.SynthesisInput(ssml=f"<speak>{text}</speak>")
        voice = texttospeech.VoiceSelectionParams(language_code=self.lang, name=self.voice)
        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=self.sample_rate
        )
        response = self.client.synthesize_speech(
            input=synthesis_input, voice=voice, audio_config=audio_config
        )
        return response.audio_content  # PCM16 @ sample_rate Hz
