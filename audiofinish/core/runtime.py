"""Runtime dependency checks for local desktop execution."""

from __future__ import annotations

from dataclasses import dataclass
import shutil

from audiofinish.workers.ffmpeg_worker import FFmpegQueue


@dataclass(frozen=True)
class RuntimeStatus:
    ffmpeg_available: bool
    ffmpeg_path: str | None
    encoder: str
    message: str


def check_runtime(ffmpeg_path: str = "ffmpeg", timeout: float = 10.0) -> RuntimeStatus:
    """Checks ffmpeg availability without using blocking subprocess helpers."""

    resolved = shutil.which(ffmpeg_path)
    if not resolved:
        return RuntimeStatus(False, None, "unavailable", "ffmpeg was not found on PATH.")

    queue = FFmpegQueue(ffmpeg_path=resolved)
    try:
        version_job = queue.submit(["-hide_banner", "-version"])
        version_job.wait(timeout=timeout)
        encoder_job = queue.submit(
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
            encoder_job.wait(timeout=timeout)
            encoder = "h264_nvenc"
        except Exception:
            encoder = "libx264"
        return RuntimeStatus(True, resolved, encoder, f"ffmpeg ready. Encoder: {encoder}.")
    except Exception as exc:
        return RuntimeStatus(False, resolved, "unavailable", f"ffmpeg check failed: {exc}")
    finally:
        queue.shutdown()
