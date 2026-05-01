# AudioFinish

AudioFinish is a local PyQt6 desktop app for batch mastering AI-generated music
and rendering simple visualizer videos.

## Quick Start

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m audiofinish.main
```

`ffmpeg` must be available on `PATH`. The app automatically tries a tiny NVENC
encode and falls back to `libx264` when GPU encoding is not available.

## Current MVP

- Up to 10 songs per batch
- One fixed genre preset for the whole batch
- 5 mastering presets with LUFS targets
- Artifact reduction EQ for the 8-12 kHz band
- Fade in/out with linear, exponential, and logarithmic curves
- Bar Spectrum, Circular Wave, and Particle Flow visualizer modes
- Apple-inspired PyQt6 desktop UI
- MP4 render from a background image plus mastered WAV

## Test

```powershell
pytest tests
```

## Windows Build

```powershell
.\scripts\build_windows.ps1 -Clean
```

The build script installs pinned dependencies, runs tests, and creates
`dist\AudioFinish.exe` with PyInstaller. Preset JSON files are bundled into the
exe.

## Smoke Check

```powershell
python scripts\smoke_check.py
```

This checks preset loading, ffmpeg availability, encoder fallback, and
visualizer filtergraph generation.

Long 60-minute NVENC renders and listening quality checks are manual validation
items because they depend on local GPU hardware and source material.
