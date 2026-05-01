"""Audio mastering engine.

The heavy DSP dependencies are imported inside processing methods so the UI can
start and tests can inspect configuration even before the audio stack is
installed in a fresh environment.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import math
from typing import Callable, Iterable


ProgressCallback = Callable[[str, float], None]


@dataclass(frozen=True)
class FadeSettings:
    fade_in_seconds: float = 2.0
    fade_out_seconds: float = 5.0
    curve: str = "logarithmic"


@dataclass(frozen=True)
class MasteringOptions:
    genre: str
    fade: FadeSettings = FadeSettings()
    artifact_reduction: bool = True
    pitch_modulation: bool = False
    preview_seconds: float | None = None


@dataclass(frozen=True)
class MasteringResult:
    input_path: Path
    output_path: Path
    genre: str
    target_lufs: float
    measured_lufs: float
    sample_rate: int
    duration_seconds: float


class AudioEngine:
    """Applies genre mastering presets and writes 24-bit WAV outputs."""

    MAX_BATCH_TRACKS = 10

    def __init__(self, preset_path: Path | None = None) -> None:
        self.preset_path = preset_path or self.default_preset_path()
        self._presets = self._load_presets(self.preset_path)

    @staticmethod
    def default_preset_path() -> Path:
        return Path(__file__).resolve().parents[1] / "presets" / "genre_presets.json"

    @property
    def presets(self) -> dict:
        return self._presets

    def genres(self) -> list[str]:
        return list(self._presets.keys())

    def preset_for(self, genre: str) -> dict:
        try:
            return self._presets[genre]
        except KeyError as exc:
            available = ", ".join(self.genres())
            raise ValueError(f"Unknown genre '{genre}'. Available genres: {available}") from exc

    def process_batch(
        self,
        input_paths: Iterable[str | Path],
        output_dir: str | Path,
        options: MasteringOptions,
        progress: ProgressCallback | None = None,
    ) -> list[MasteringResult]:
        paths = [Path(path) for path in input_paths]
        if not paths:
            raise ValueError("At least one input audio file is required.")
        if len(paths) > self.MAX_BATCH_TRACKS:
            raise ValueError(f"AudioFinish can process up to {self.MAX_BATCH_TRACKS} songs at once.")

        output_root = Path(output_dir)
        output_root.mkdir(parents=True, exist_ok=True)
        results: list[MasteringResult] = []
        for index, path in enumerate(paths, start=1):
            if progress:
                progress(path.name, (index - 1) / len(paths))
            output_path = output_root / f"{path.stem}_mastered.wav"
            results.append(self.process_file(path, output_path, options))
            if progress:
                progress(path.name, index / len(paths))
        return results

    def process_file(
        self,
        input_path: str | Path,
        output_path: str | Path,
        options: MasteringOptions,
    ) -> MasteringResult:
        import librosa
        import numpy as np
        import pyloudnorm as pyln
        import soundfile as sf
        from pedalboard import Pedalboard

        input_path = Path(input_path)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        preset = self.preset_for(options.genre)

        audio, sample_rate = librosa.load(input_path, sr=None, mono=False, duration=options.preview_seconds)
        audio = self._to_samples_channels(audio).astype(np.float32)

        board = Pedalboard(self._build_plugins(preset, artifact_reduction=options.artifact_reduction))
        processed = self._from_pedalboard(board(self._to_pedalboard(audio), sample_rate))
        processed = self._apply_stereo_width(processed, float(preset.get("stereo_width", 1.0)))

        if options.pitch_modulation:
            processed = self._apply_pitch_modulation(processed, sample_rate)

        processed = self._normalize_lufs(processed, sample_rate, float(preset["target_lufs"]))
        processed = self._enforce_peak_ceiling(processed, float(preset.get("limiter_ceiling_db", -1.0)))
        processed = self.apply_fade(processed, sample_rate, options.fade)

        meter = pyln.Meter(sample_rate)
        measured_lufs = float(meter.integrated_loudness(processed))
        sf.write(output_path, processed, sample_rate, subtype="PCM_24")
        return MasteringResult(
            input_path=input_path,
            output_path=output_path,
            genre=options.genre,
            target_lufs=float(preset["target_lufs"]),
            measured_lufs=measured_lufs,
            sample_rate=sample_rate,
            duration_seconds=float(len(processed) / sample_rate),
        )

    def _build_plugins(self, preset: dict, artifact_reduction: bool) -> list:
        from pedalboard import Compressor, HighpassFilter, HighShelfFilter, Limiter, LowShelfFilter, PeakFilter

        plugins = [HighpassFilter(cutoff_frequency_hz=float(preset["highpass_hz"]))]
        for band in preset.get("eq", []):
            plugins.append(self._eq_plugin(band, LowShelfFilter, HighShelfFilter, PeakFilter))
        if artifact_reduction:
            for notch in preset.get("artifact_notches", []):
                plugins.append(
                    PeakFilter(
                        cutoff_frequency_hz=float(notch["frequency_hz"]),
                        gain_db=float(notch["gain_db"]),
                        q=float(notch["q"]),
                    )
                )

        compressor = preset["compressor"]
        plugins.append(
            Compressor(
                threshold_db=float(compressor["threshold_db"]),
                ratio=float(compressor["ratio"]),
                attack_ms=float(compressor["attack_ms"]),
                release_ms=float(compressor["release_ms"]),
            )
        )
        plugins.append(Limiter(threshold_db=float(preset.get("limiter_ceiling_db", -1.0))))
        return plugins

    @staticmethod
    def _eq_plugin(band: dict, low_shelf, high_shelf, peak):
        kind = band["type"]
        kwargs = {
            "cutoff_frequency_hz": float(band["frequency_hz"]),
            "gain_db": float(band["gain_db"]),
            "q": float(band.get("q", 0.707)),
        }
        if kind == "low_shelf":
            return low_shelf(**kwargs)
        if kind == "high_shelf":
            return high_shelf(**kwargs)
        if kind == "peak":
            return peak(**kwargs)
        raise ValueError(f"Unsupported EQ band type: {kind}")

    @staticmethod
    def apply_fade(audio, sample_rate: int, fade: FadeSettings):
        import numpy as np

        if fade.curve not in {"linear", "exponential", "logarithmic"}:
            raise ValueError("Fade curve must be linear, exponential, or logarithmic.")
        if audio.ndim == 1:
            audio = audio.reshape(-1, 1)

        length = len(audio)
        envelope = np.ones(length, dtype=np.float32)
        fade_in = min(length, max(0, int(fade.fade_in_seconds * sample_rate)))
        fade_out = min(length, max(0, int(fade.fade_out_seconds * sample_rate)))
        if fade_in:
            envelope[:fade_in] *= AudioEngine._fade_curve(fade_in, fade.curve, rising=True)
        if fade_out:
            envelope[-fade_out:] *= AudioEngine._fade_curve(fade_out, fade.curve, rising=False)
        return audio * envelope[:, None]

    @staticmethod
    def _fade_curve(length: int, curve: str, rising: bool):
        import numpy as np

        x = np.linspace(0.0, 1.0, length, dtype=np.float32)
        if curve == "linear":
            y = x
        elif curve == "exponential":
            y = x**2.0
        else:
            y = np.log10(1.0 + 9.0 * x)
        return y if rising else y[::-1]

    @staticmethod
    def _normalize_lufs(audio, sample_rate: int, target_lufs: float):
        import numpy as np
        import pyloudnorm as pyln

        meter = pyln.Meter(sample_rate)
        measured = meter.integrated_loudness(audio)
        if not math.isfinite(float(measured)):
            return audio
        normalized = pyln.normalize.loudness(audio, measured, target_lufs)
        return np.nan_to_num(normalized).astype(np.float32)

    @staticmethod
    def _enforce_peak_ceiling(audio, ceiling_db: float):
        import numpy as np

        ceiling = float(10 ** (ceiling_db / 20))
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak <= ceiling or peak <= 0:
            return audio
        return (audio * (ceiling / peak)).astype(np.float32)

    @staticmethod
    def _apply_stereo_width(audio, width: float):
        import numpy as np

        if audio.ndim == 1 or audio.shape[1] < 2 or abs(width - 1.0) < 0.001:
            return audio
        left = audio[:, 0]
        right = audio[:, 1]
        mid = (left + right) * 0.5
        side = (left - right) * 0.5 * width
        widened = audio.copy()
        widened[:, 0] = mid + side
        widened[:, 1] = mid - side
        if audio.shape[1] > 2:
            widened[:, 2:] = audio[:, 2:]
        return np.clip(widened, -1.0, 1.0).astype(np.float32)

    @staticmethod
    def _apply_pitch_modulation(audio, sample_rate: int):
        import numpy as np
        from pedalboard import Pedalboard, PitchShift

        block_size = max(sample_rate * 2, 1)
        output = np.empty_like(audio)
        rng = np.random.default_rng(2024)
        for start in range(0, len(audio), block_size):
            end = min(start + block_size, len(audio))
            semitones = float(rng.uniform(-0.05, 0.05))
            shifted = Pedalboard([PitchShift(semitones=semitones)])(AudioEngine._to_pedalboard(audio[start:end]), sample_rate)
            output[start:end] = AudioEngine._from_pedalboard(shifted)
        return output

    @staticmethod
    def _to_samples_channels(audio):
        import numpy as np

        array = np.asarray(audio)
        if array.ndim == 1:
            return array.reshape(-1, 1)
        return array.T

    @staticmethod
    def _to_pedalboard(audio):
        import numpy as np

        array = np.asarray(audio)
        if array.ndim == 1:
            return array.reshape(1, -1)
        return array.T

    @staticmethod
    def _from_pedalboard(audio):
        import numpy as np

        array = np.asarray(audio)
        if array.ndim == 1:
            return array.reshape(-1, 1)
        return array.T.astype(np.float32)

    @staticmethod
    def _load_presets(path: Path) -> dict:
        with path.open("r", encoding="utf-8") as handle:
            presets = json.load(handle)
        if len(presets) < 5:
            raise ValueError("At least five genre presets are required.")
        for name, preset in presets.items():
            for key in ("target_lufs", "highpass_hz", "compressor", "limiter_ceiling_db"):
                if key not in preset:
                    raise ValueError(f"Preset '{name}' is missing '{key}'.")
        return presets
