import inspect
from pathlib import Path

from audiofinish.core.pipeline import PipelineSettings
from audiofinish.core import runtime
from audiofinish.core.video_engine import VideoEngine, VideoRenderOptions
from audiofinish.core.visualizer_engine import VisualizerConfig, VisualizerType
from audiofinish.workers import ffmpeg_worker
from audiofinish.workers.ffmpeg_worker import FFmpegJob, FFmpegQueue


def test_pipeline_settings_has_independent_visualizer_defaults():
    first = PipelineSettings(genre="Lo-fi")
    second = PipelineSettings(genre="Lo-fi")
    assert isinstance(first.visualizer, VisualizerConfig)
    assert first.visualizer is not second.visualizer


def test_ffmpeg_worker_uses_popen_and_avoids_subprocess_run():
    source = inspect.getsource(ffmpeg_worker)
    assert "subprocess.Popen" in source
    assert "subprocess.run" not in source


def test_runtime_check_avoids_blocking_subprocess_helpers():
    source = inspect.getsource(runtime)
    assert "subprocess.run" not in source
    assert "check_call" not in source
    assert "check_output" not in source


def test_ffmpeg_progress_parser():
    assert FFmpegQueue._parse_progress("frame=1 time=00:00:05.00 bitrate=0", 10) == 0.5


def test_cancelled_ffmpeg_job_does_not_raise_for_nonzero_returncode():
    job = FFmpegJob(command=["ffmpeg"], returncode=1, cancelled=True)
    job._done.set()
    assert job.wait() == 1


def test_particle_video_command_uses_rawvideo_pipe():
    engine = VideoEngine()
    options = VideoRenderOptions(
        background_image=Path("background.png"),
        audio_path=Path("audio.wav"),
        output_path=Path("out.mp4"),
        visualizer=VisualizerConfig(visualizer_type=VisualizerType.PARTICLE_FLOW, width=320, height=120),
        duration_seconds=1.0,
    )
    command = engine.build_particle_command(options)
    assert "rawvideo" in command
    assert "pipe:0" in command
    assert "showspectrum" not in " ".join(command)


def test_pyinstaller_spec_includes_presets():
    with open("audiofinish.spec", "r", encoding="utf-8") as handle:
        spec = handle.read()
    assert "presets/*.json" in spec
    assert 'name="AudioFinish"' in spec
