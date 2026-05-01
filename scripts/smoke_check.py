"""Fast smoke check for packaged or source execution."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audiofinish.core.audio_engine import AudioEngine
from audiofinish.core.runtime import check_runtime
from audiofinish.core.video_engine import VideoEngine, VideoRenderOptions
from audiofinish.core.visualizer_engine import VisualizerConfig, VisualizerEngine, VisualizerType


def main() -> int:
    audio = AudioEngine()
    print(f"presets={len(audio.genres())}:{','.join(audio.genres())}")
    runtime = check_runtime(timeout=8)
    print(f"ffmpeg={runtime.ffmpeg_available} encoder={runtime.encoder} path={runtime.ffmpeg_path}")
    viz = VisualizerEngine()
    for kind in VisualizerType:
        config = VisualizerConfig(visualizer_type=kind)
        if kind == VisualizerType.PARTICLE_FLOW:
            video = VideoEngine()
            command = video.build_particle_command(
                VideoRenderOptions(
                    background_image=Path("background.png"),
                    audio_path=Path("audio.wav"),
                    output_path=Path("out.mp4"),
                    visualizer=config,
                    duration_seconds=1.0,
                )
            )
            video.ffmpeg_queue.shutdown()
            print(f"visualizer={kind.value} streaming={'pipe:0' in command}")
        else:
            graph = viz.build_filtergraph(config)
            print(f"visualizer={kind.value} graph={len(graph)}")
    return 0 if runtime.ffmpeg_available else 2


if __name__ == "__main__":
    raise SystemExit(main())
