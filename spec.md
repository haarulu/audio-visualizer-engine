# AudioFinish - Project Specification

AudioFinish is a local Python desktop app for legally preparing AI-generated
music for distribution and YouTube upload. The app focuses on mastering, audio
quality improvement, and visualizer video generation.

This app must not implement features whose purpose is to hide AI origin, evade
platform detection, or bypass platform policies. Audio processing is limited to
quality improvement and standard mastering workflows.

## Core Requirements

- Python 3.11+
- PyQt6 GUI
- `pedalboard` DSP chain
- `pyloudnorm` LUFS measurement and normalization
- `soundfile`, `librosa`, `numpy` audio I/O
- `ffmpeg` through `subprocess.Popen` with a stderr drain thread
- Pillow image handling
- ffmpeg filtergraph first for visualizers; streaming pipes for custom final renders
- PyInstaller packaging target for Windows single exe

## Batch Rules

- Up to 10 songs may be selected at once.
- Multi-song quality improvement uses one fixed genre preset for all songs.
- All processing is local; no server or external API is required.

## Genres

- Sleep/Ambient: -18 LUFS
- Lo-fi: -14 LUFS
- Cinematic: -16 LUFS
- Acoustic: -14 LUFS
- Pop/Rock: -9 LUFS

## Verification

Automated checks should cover preset loading, LUFS normalization, nonblocking
ffmpeg worker behavior, visualizer configuration APIs, short end-to-end render
plumbing, and 8-12 kHz artifact reduction EQ configuration.

Manual checks include long 1920x1080 60-minute NVENC renders, GPU compatibility,
and actual listening evaluation.
