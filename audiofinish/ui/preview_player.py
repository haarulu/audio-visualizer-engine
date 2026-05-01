"""Tiny audio preview wrapper."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer


class PreviewPlayer:
    def __init__(self) -> None:
        self._player = QMediaPlayer()
        self._audio = QAudioOutput()
        self._audio.setVolume(0.85)
        self._player.setAudioOutput(self._audio)

    def play(self, path: str | Path) -> None:
        self._player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))
        self._player.play()

    def stop(self) -> None:
        self._player.stop()
