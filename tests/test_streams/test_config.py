from elevenlabs import AudioFormat, CommitStrategy

from server.streams.config import TAB_AUDIO_OPTIONS, MIC_AUDIO_OPTIONS


def test_tab_options_uses_vad_commit_strategy():
    assert TAB_AUDIO_OPTIONS["commit_strategy"] == CommitStrategy.VAD


def test_tab_options_has_aggressive_settings():
    assert TAB_AUDIO_OPTIONS["vad_silence_threshold_secs"] == 0.5
    assert TAB_AUDIO_OPTIONS["vad_threshold"] == 0.4
    assert TAB_AUDIO_OPTIONS["min_speech_duration_ms"] == 100
    assert TAB_AUDIO_OPTIONS["min_silence_duration_ms"] == 100
    assert TAB_AUDIO_OPTIONS["audio_format"] == AudioFormat.PCM_16000


def test_mic_options_is_conservative():
    assert MIC_AUDIO_OPTIONS["commit_strategy"] == CommitStrategy.VAD
    assert MIC_AUDIO_OPTIONS["vad_silence_threshold_secs"] == 1.0
    assert MIC_AUDIO_OPTIONS["vad_threshold"] == 0.55
    assert MIC_AUDIO_OPTIONS["min_speech_duration_ms"] == 200
    assert MIC_AUDIO_OPTIONS["min_silence_duration_ms"] == 200


def test_tab_is_faster_than_mic():
    """Tab silence threshold must be strictly lower than mic."""
    assert TAB_AUDIO_OPTIONS["vad_silence_threshold_secs"] < MIC_AUDIO_OPTIONS["vad_silence_threshold_secs"]
