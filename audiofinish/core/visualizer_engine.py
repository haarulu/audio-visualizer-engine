"""Visualizer configuration and preview helpers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import math
import re
from typing import Iterable


class VisualizerType(StrEnum):
    BAR_SPECTRUM = "Bar Spectrum"
    CIRCULAR_WAVE = "Circular Wave"
    PARTICLE_FLOW = "Particle Flow"


@dataclass
class VisualizerConfig:
    visualizer_type: VisualizerType = VisualizerType.BAR_SPECTRUM
    x: int = 360
    y: int = 720
    width: int = 1200
    height: int = 220
    color_hex: str = "#0A84FF"
    opacity: float = 0.86

    def normalized(self) -> "VisualizerConfig":
        color = normalize_hex_color(self.color_hex)
        opacity = max(0.0, min(1.0, self.opacity))
        return VisualizerConfig(
            visualizer_type=VisualizerType(self.visualizer_type),
            x=max(0, int(self.x)),
            y=max(0, int(self.y)),
            width=max(32, int(self.width)),
            height=max(32, int(self.height)),
            color_hex=color,
            opacity=opacity,
        )


class VisualizerEngine:
    """Builds ffmpeg filtergraph snippets and small UI preview frames."""

    def build_filtergraph(
        self,
        config: VisualizerConfig,
        audio_label: str = "1:a",
        output_label: str = "viz",
    ) -> str:
        cfg = config.normalized()
        color = cfg.color_hex.replace("#", "0x")
        alpha = f"{cfg.opacity:.3f}"
        source = f"[{audio_label}]"

        if cfg.visualizer_type == VisualizerType.BAR_SPECTRUM:
            body = (
                f"showfreqs=s={cfg.width}x{cfg.height}:mode=bar:ascale=log:"
                f"fscale=log:colors={color},format=rgba"
            )
        elif cfg.visualizer_type == VisualizerType.CIRCULAR_WAVE:
            # ffmpeg has no true circular waveform primitive; this gives a
            # transparent waveform layer, while the UI preview shows the circle.
            body = f"showwaves=s={cfg.width}x{cfg.height}:mode=line:colors={color},format=rgba"
        else:
            raise ValueError("Particle Flow uses streamed RGBA frames, not an ffmpeg spectrum filter.")

        return f"{source}{body},colorchannelmixer=aa={alpha}[{output_label}]"

    def overlay_filter(self, config: VisualizerConfig, base_label: str = "base", viz_label: str = "viz") -> str:
        cfg = config.normalized()
        return f"[{base_label}][{viz_label}]overlay={cfg.x}:{cfg.y}:format=auto[outv]"

    def render_preview_frame(self, config: VisualizerConfig, values: Iterable[float] | None = None):
        from PIL import Image, ImageDraw

        cfg = config.normalized()
        frame = Image.new("RGBA", (cfg.width, cfg.height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(frame)
        rgba = hex_to_rgba(cfg.color_hex, cfg.opacity)
        samples = list(values or synthetic_values(96))
        if cfg.visualizer_type == VisualizerType.BAR_SPECTRUM:
            self._draw_bars(draw, cfg, samples, rgba)
        elif cfg.visualizer_type == VisualizerType.CIRCULAR_WAVE:
            self._draw_circular(draw, cfg, samples, rgba)
        else:
            self._draw_particles(draw, cfg, samples, rgba, frame_phase=0.0)
        return frame

    def render_particle_frame(
        self,
        config: VisualizerConfig,
        values: Iterable[float],
        frame_index: int,
    ):
        from PIL import Image, ImageDraw

        cfg = config.normalized()
        frame = Image.new("RGBA", (cfg.width, cfg.height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(frame)
        rgba = hex_to_rgba(cfg.color_hex, cfg.opacity)
        self._draw_particles(draw, cfg, list(values), rgba, frame_phase=frame_index * 0.018)
        return frame

    @staticmethod
    def _draw_bars(draw, cfg: VisualizerConfig, samples: list[float], rgba: tuple[int, int, int, int]) -> None:
        count = min(64, len(samples))
        gap = 3
        bar_w = max(2, (cfg.width - (count - 1) * gap) / count)
        mid_y = cfg.height - 4
        for index in range(count):
            value = max(0.02, min(1.0, abs(samples[index])))
            x0 = int(index * (bar_w + gap))
            x1 = int(x0 + bar_w)
            h = int(value * (cfg.height - 12))
            draw.rounded_rectangle((x0, mid_y - h, x1, mid_y), radius=3, fill=rgba)

    @staticmethod
    def _draw_circular(draw, cfg: VisualizerConfig, samples: list[float], rgba: tuple[int, int, int, int]) -> None:
        cx = cfg.width / 2
        cy = cfg.height / 2
        radius = min(cfg.width, cfg.height) * 0.28
        points = []
        for index, value in enumerate(samples):
            angle = 2 * math.pi * index / len(samples)
            r = radius + abs(value) * radius * 0.42
            points.append((cx + math.cos(angle) * r, cy + math.sin(angle) * r))
        draw.line(points + [points[0]], fill=rgba, width=max(2, int(min(cfg.width, cfg.height) * 0.012)))
        outline = (*rgba[:3], max(40, int(rgba[3] * 0.35)))
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=outline, width=2)

    @staticmethod
    def _draw_particles(
        draw,
        cfg: VisualizerConfig,
        samples: list[float],
        rgba: tuple[int, int, int, int],
        frame_phase: float = 0.0,
    ) -> None:
        for index, value in enumerate(samples[:80]):
            phase = (index / 80 + frame_phase) % 1.0
            x = int(phase * cfg.width)
            y = int(cfg.height * (0.5 + math.sin(phase * math.tau * 3) * 0.22))
            size = max(2, int(2 + abs(value) * 8))
            alpha = max(30, min(255, int(rgba[3] * (0.35 + abs(value) * 0.65))))
            draw.ellipse((x - size, y - size, x + size, y + size), fill=(*rgba[:3], alpha))


def normalize_hex_color(value: str) -> str:
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", value.strip()):
        raise ValueError("Color must be a HEX value such as #0A84FF.")
    clean = value.strip().upper()
    return clean if clean.startswith("#") else f"#{clean}"


def hex_to_rgba(value: str, opacity: float) -> tuple[int, int, int, int]:
    clean = normalize_hex_color(value).replace("#", "")
    return (
        int(clean[0:2], 16),
        int(clean[2:4], 16),
        int(clean[4:6], 16),
        int(max(0.0, min(1.0, opacity)) * 255),
    )


def synthetic_values(count: int) -> list[float]:
    return [0.25 + 0.55 * abs(math.sin(i * 0.29)) for i in range(count)]
