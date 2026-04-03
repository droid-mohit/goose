import os

from elevenlabs import AudioFormat, CommitStrategy, RealtimeAudioOptions

# Tab (prospect) — aggressive: fast commits, sensitive detection
TAB_AUDIO_OPTIONS = RealtimeAudioOptions(
    model_id="scribe_v2_realtime",
    audio_format=AudioFormat.PCM_16000,
    sample_rate=16000,
    commit_strategy=CommitStrategy.VAD,
    vad_silence_threshold_secs=float(os.environ.get("TAB_VAD_SILENCE_THRESHOLD", "0.5")),
    vad_threshold=float(os.environ.get("TAB_VAD_THRESHOLD", "0.4")),
    min_speech_duration_ms=int(os.environ.get("TAB_MIN_SPEECH_DURATION_MS", "100")),
    min_silence_duration_ms=int(os.environ.get("TAB_MIN_SILENCE_DURATION_MS", "100")),
    language_code="en",
)

# Mic (user) — conservative: avoid false commits that clear suggestions
MIC_AUDIO_OPTIONS = RealtimeAudioOptions(
    model_id="scribe_v2_realtime",
    audio_format=AudioFormat.PCM_16000,
    sample_rate=16000,
    commit_strategy=CommitStrategy.VAD,
    vad_silence_threshold_secs=float(os.environ.get("MIC_VAD_SILENCE_THRESHOLD", "1.0")),
    vad_threshold=float(os.environ.get("MIC_VAD_THRESHOLD", "0.55")),
    min_speech_duration_ms=int(os.environ.get("MIC_MIN_SPEECH_DURATION_MS", "200")),
    min_silence_duration_ms=int(os.environ.get("MIC_MIN_SILENCE_DURATION_MS", "200")),
    language_code="en",
)
