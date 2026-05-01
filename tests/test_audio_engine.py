from pathlib import Path

import pytest

from audiofinish.core.audio_engine import AudioEngine, FadeSettings
from audiofinish.core.audio_engine import MasteringOptions


def test_presets_load_with_required_genres():
    engine = AudioEngine()
    assert set(engine.genres()) == {"Sleep/Ambient", "Lo-fi", "Cinematic", "Acoustic", "Pop/Rock"}


def test_batch_limit_is_enforced(tmp_path: Path):
    engine = AudioEngine()
    paths = [tmp_path / f"track_{index}.wav" for index in range(11)]
    with pytest.raises(ValueError, match="up to 10"):
        engine.process_batch(paths, tmp_path, options=object())  # type: ignore[arg-type]


def test_artifact_notches_target_8_to_12_khz_band():
    engine = AudioEngine()
    for preset in engine.presets.values():
        freqs = [band["frequency_hz"] for band in preset["artifact_notches"]]
        assert all(8000 <= freq <= 12000 for freq in freqs)
        assert all(band["gain_db"] < 0 for band in preset["artifact_notches"])


def test_fade_curves_shape():
    np = pytest.importorskip("numpy")
    audio = np.ones((1000, 2), dtype=np.float32)
    faded = AudioEngine.apply_fade(audio, 100, FadeSettings(1, 1, "linear"))
    assert faded[0, 0] == pytest.approx(0.0)
    assert faded[500, 0] == pytest.approx(1.0)
    assert faded[-1, 0] == pytest.approx(0.0)


def test_synthetic_audio_hits_lufs_targets(tmp_path: Path):
    np = pytest.importorskip("numpy")
    sf = pytest.importorskip("soundfile")
    pytest.importorskip("pedalboard")
    pytest.importorskip("pyloudnorm")
    pytest.importorskip("librosa")

    sample_rate = 44100
    t = np.linspace(0, 8, sample_rate * 8, endpoint=False)
    tone = 0.08 * np.sin(2 * np.pi * 220 * t) + 0.03 * np.sin(2 * np.pi * 9500 * t)
    source = tmp_path / "synthetic.wav"
    sf.write(source, np.column_stack([tone, tone * 0.97]).astype("float32"), sample_rate, subtype="PCM_24")

    engine = AudioEngine()
    for genre in engine.genres():
        result = engine.process_file(
            source,
            tmp_path / f"{genre.replace('/', '_')}.wav",
            MasteringOptions(genre=genre, fade=FadeSettings(0, 0, "linear")),
        )
        assert result.measured_lufs == pytest.approx(result.target_lufs, abs=0.5)
