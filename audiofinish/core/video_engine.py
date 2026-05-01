"""Video rendering engine backed by the queued ffmpeg worker."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import BinaryIO, Callable

from audiofinish.core.visualizer_engine import VisualizerConfig, VisualizerEngine, VisualizerType
from audiofinish.workers.ffmpeg_worker import FFmpegJob, FFmpegQueue


@dataclass(frozen=True)
class VideoRenderOptions:
    background_image: Path
    audio_path: Path
    output_path: Path
    visualizer: VisualizerConfig
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration_seconds: float | None = None
    one_hour_loop: bool = False
    ken_burns: bool = False
    prefer_nvenc: bool = True


class VideoEngine:
    def __init__(
        self,
        ffmpeg_queue: FFmpegQueue | None = None,
        visualizer_engine: VisualizerEngine | None = None,
    ) -> None:
        self.ffmpeg_queue = ffmpeg_queue or FFmpegQueue()
        self.visualizer_engine = visualizer_engine or VisualizerEngine()
        self._encoder_cache: str | None = None

    def render(
        self,
        options: VideoRenderOptions,
        on_progress: Callable[[float, str], None] | None = None,
        on_log: Callable[[str], None] | None = None,
    ) -> FFmpegJob:
        options.output_path.parent.mkdir(parents=True, exist_ok=True)
        duration = 3600.0 if options.one_hour_loop else options.duration_seconds
        encoder = self.detect_encoder() if options.prefer_nvenc else "libx264"
        if options.visualizer.normalized().visualizer_type == VisualizerType.PARTICLE_FLOW:
            command = self.build_particle_command(options, encoder=encoder)
            return self.ffmpeg_queue.submit(
                command,
                duration_seconds=duration,
                on_progress=on_progress,
                on_log=on_log,
                stdin_writer=self._particle_stdin_writer(options),
            )
        command = self.build_command(options, encoder=encoder)
        return self.ffmpeg_queue.submit(command, duration_seconds=duration, on_progress=on_progress, on_log=on_log)

    def build_command(self, options: VideoRenderOptions, encoder: str = "libx264") -> list[str]:
        duration = 3600.0 if options.one_hour_loop else options.duration_seconds
        stream_loop_args = ["-stream_loop", "-1"] if options.one_hour_loop else []
        base = (
            f"[0:v]scale={options.width}:{options.height}:force_original_aspect_ratio=increase,"
            f"crop={options.width}:{options.height},fps={options.fps},format=rgba[base]"
        )
        viz = self.visualizer_engine.build_filtergraph(options.visualizer, audio_label="1:a", output_label="viz")
        overlay = self.visualizer_engine.overlay_filter(options.visualizer, base_label="base", viz_label="viz")
        filter_complex = f"{base};{viz};{overlay}"

        args = [
            "-y",
            "-loop",
            "1",
            "-i",
            str(options.background_image),
            *stream_loop_args,
            "-i",
            str(options.audio_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[outv]",
            "-map",
            "1:a",
            "-r",
            str(options.fps),
            "-c:v",
            encoder,
        ]
        if encoder == "h264_nvenc":
            args += ["-preset", "p5", "-cq", "19"]
        else:
            args += ["-preset", "medium", "-crf", "18"]
        args += ["-c:a", "aac", "-b:a", "320k", "-pix_fmt", "yuv420p", "-shortest"]
        if duration:
            args += ["-t", f"{duration:.3f}"]
        args.append(str(options.output_path))
        return args

    def build_particle_command(self, options: VideoRenderOptions, encoder: str = "libx264") -> list[str]:
        cfg = options.visualizer.normalized()
        duration = 3600.0 if options.one_hour_loop else options.duration_seconds
        stream_loop_args = ["-stream_loop", "-1"] if options.one_hour_loop else []
        base = (
            f"[0:v]scale={options.width}:{options.height}:force_original_aspect_ratio=increase,"
            f"crop={options.width}:{options.height},fps={options.fps},format=rgba[base]"
        )
        viz = f"[2:v]format=rgba,colorchannelmixer=aa={cfg.opacity:.3f}[viz]"
        overlay = self.visualizer_engine.overlay_filter(cfg, base_label="base", viz_label="viz")
        filter_complex = f"{base};{viz};{overlay}"

        args = [
            "-y",
            "-loop",
            "1",
            "-i",
            str(options.background_image),
            *stream_loop_args,
            "-i",
            str(options.audio_path),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{cfg.width}x{cfg.height}",
            "-r",
            str(options.fps),
            "-i",
            "pipe:0",
            "-filter_complex",
            filter_complex,
            "-map",
            "[outv]",
            "-map",
            "1:a",
            "-r",
            str(options.fps),
            "-c:v",
            encoder,
        ]
        if encoder == "h264_nvenc":
            args += ["-preset", "p5", "-cq", "19"]
        else:
            args += ["-preset", "medium", "-crf", "18"]
        args += ["-c:a", "aac", "-b:a", "320k", "-pix_fmt", "yuv420p", "-shortest"]
        if duration:
            args += ["-t", f"{duration:.3f}"]
        args.append(str(options.output_path))
        return args

    def _particle_stdin_writer(self, options: VideoRenderOptions) -> Callable[[BinaryIO], None]:
        cfg = options.visualizer.normalized()
        duration = 3600.0 if options.one_hour_loop else (options.duration_seconds or 0.0)

        def write_frames(pipe: BinaryIO) -> None:
            import numpy as np
            import soundfile as sf

            audio, sample_rate = sf.read(options.audio_path, always_2d=True, dtype="float32")
            mono = audio.mean(axis=1)
            if mono.size == 0:
                mono = np.zeros(sample_rate, dtype=np.float32)
            render_duration = duration or (len(mono) / sample_rate)
            frame_count = max(1, int(math.ceil(render_duration * options.fps)))
            samples_per_frame = max(1, int(sample_rate / options.fps))
            for frame_index in range(frame_count):
                offset = int((frame_index / options.fps * sample_rate) % len(mono))
                end = offset + samples_per_frame * 4
                if end <= len(mono):
                    window = mono[offset:end]
                else:
                    window = np.concatenate((mono[offset:], mono[: end % len(mono)]))
                rms = float(np.sqrt(np.mean(window * window))) if window.size else 0.0
                peak = float(np.max(np.abs(window))) if window.size else 0.0
                energy = min(1.0, rms * 8.0 + peak * 2.0)
                values = [
                    0.12 + energy * (0.28 + 0.55 * abs(math.sin(i * 0.37 + frame_index * 0.09)))
                    for i in range(96)
                ]
                frame = self.visualizer_engine.render_particle_frame(cfg, values, frame_index)
                pipe.write(frame.tobytes("raw", "RGBA"))

        return write_frames

    def detect_encoder(self) -> str:
        if self._encoder_cache:
            return self._encoder_cache
        job = self.ffmpeg_queue.submit(
            [
                "-hide_banner",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=16x16:d=0.1",
                "-frames:v",
                "1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ]
        )
        try:
            job.wait(timeout=10)
            self._encoder_cache = "h264_nvenc"
        except Exception:
            self._encoder_cache = "libx264"
        return self._encoder_cache
