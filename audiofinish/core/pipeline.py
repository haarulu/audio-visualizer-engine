"""Workflow orchestration for AudioFinish."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from audiofinish.core.audio_engine import AudioEngine, FadeSettings, MasteringOptions, MasteringResult
from audiofinish.core.video_engine import VideoEngine, VideoRenderOptions
from audiofinish.core.visualizer_engine import VisualizerConfig


PipelineProgress = Callable[[str, float, str], None]


@dataclass(frozen=True)
class PipelineSettings:
    genre: str
    fade: FadeSettings = FadeSettings()
    artifact_reduction: bool = True
    pitch_modulation: bool = False
    output_dir: Path = Path("outputs")
    background_image: Path | None = None
    visualizer: VisualizerConfig = field(default_factory=VisualizerConfig)
    render_video: bool = True
    one_hour_loop: bool = False


@dataclass(frozen=True)
class PipelineItemResult:
    audio: MasteringResult
    video_path: Path | None = None


class AudioFinishPipeline:
    def __init__(self, audio_engine: AudioEngine | None = None, video_engine: VideoEngine | None = None) -> None:
        self.audio_engine = audio_engine or AudioEngine()
        self.video_engine = video_engine or VideoEngine()

    def run(
        self,
        input_paths: Iterable[str | Path],
        settings: PipelineSettings,
        progress: PipelineProgress | None = None,
    ) -> list[PipelineItemResult]:
        paths = [Path(path) for path in input_paths]
        if len(paths) > AudioEngine.MAX_BATCH_TRACKS:
            raise ValueError(f"Select at most {AudioEngine.MAX_BATCH_TRACKS} songs.")
        settings.output_dir.mkdir(parents=True, exist_ok=True)

        audio_options = MasteringOptions(
            genre=settings.genre,
            fade=settings.fade,
            artifact_reduction=settings.artifact_reduction,
            pitch_modulation=settings.pitch_modulation,
        )
        audio_results = self.audio_engine.process_batch(
            paths,
            settings.output_dir,
            audio_options,
            progress=lambda name, value: progress("audio", value, name) if progress else None,
        )

        results: list[PipelineItemResult] = []
        for index, audio_result in enumerate(audio_results, start=1):
            video_path: Path | None = None
            if settings.render_video and settings.background_image:
                video_path = settings.output_dir / f"{audio_result.input_path.stem}_visualizer.mp4"
                options = VideoRenderOptions(
                    background_image=settings.background_image,
                    audio_path=audio_result.output_path,
                    output_path=video_path,
                    visualizer=settings.visualizer,
                    duration_seconds=audio_result.duration_seconds,
                    one_hour_loop=settings.one_hour_loop,
                )
                job = self.video_engine.render(
                    options,
                    on_progress=lambda value, line, i=index: progress("video", value, f"track {i}") if progress else None,
                )
                # This waits for ffmpeg completion by design. The GUI calls
                # pipeline.run() inside PipelineWorker/QThread, not on the UI thread.
                job.wait()
            results.append(PipelineItemResult(audio=audio_result, video_path=video_path))
            if progress:
                progress("pipeline", index / len(audio_results), audio_result.input_path.name)
        return results

    def render_preview_audio(
        self,
        input_path: str | Path,
        settings: PipelineSettings,
        seconds: float = 30.0,
    ) -> MasteringResult:
        options = MasteringOptions(
            genre=settings.genre,
            fade=settings.fade,
            artifact_reduction=settings.artifact_reduction,
            pitch_modulation=settings.pitch_modulation,
            preview_seconds=seconds,
        )
        preview_dir = settings.output_dir / "previews"
        preview_dir.mkdir(parents=True, exist_ok=True)
        path = Path(input_path)
        return self.audio_engine.process_file(path, preview_dir / f"{path.stem}_preview.wav", options)
