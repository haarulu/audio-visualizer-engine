"""Queued nonblocking ffmpeg execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from queue import Queue
import re
import subprocess
import threading
import time
from typing import BinaryIO, Callable, Sequence


ProgressCallback = Callable[[float, str], None]
LogCallback = Callable[[str], None]
StdinWriter = Callable[[BinaryIO], None]


_TIME_RE = re.compile(r"time=(?P<h>\d+):(?P<m>\d+):(?P<s>\d+(?:\.\d+)?)")


@dataclass
class FFmpegJob:
    command: list[str]
    duration_seconds: float | None = None
    cwd: Path | None = None
    on_progress: ProgressCallback | None = None
    on_log: LogCallback | None = None
    stdin_writer: StdinWriter | None = None
    returncode: int | None = None
    error: Exception | None = None
    cancelled: bool = False
    started_at: float | None = None
    ended_at: float | None = None
    stderr_lines: list[str] = field(default_factory=list)
    _done: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _process: subprocess.Popen | None = field(default=None, init=False, repr=False)

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @property
    def elapsed_seconds(self) -> float:
        end = self.ended_at or time.time()
        return 0.0 if self.started_at is None else end - self.started_at

    def wait(self, timeout: float | None = None) -> int:
        if not self._done.wait(timeout):
            raise TimeoutError("ffmpeg job did not finish before timeout.")
        if self.error:
            raise self.error
        if self.cancelled:
            return int(self.returncode or 0)
        if self.returncode not in (0, None):
            tail = "\n".join(self.stderr_lines[-12:])
            raise RuntimeError(f"ffmpeg exited with code {self.returncode}\n{tail}")
        return int(self.returncode or 0)

    def cancel(self) -> None:
        self.cancelled = True
        if self._process and self.returncode is None:
            self._process.terminate()


class FFmpegQueue:
    """Single-worker ffmpeg queue using Popen plus stderr drain threads."""

    def __init__(self, ffmpeg_path: str = "ffmpeg") -> None:
        self.ffmpeg_path = ffmpeg_path
        self._queue: Queue[FFmpegJob | None] = Queue()
        self._thread = threading.Thread(target=self._loop, name="AudioFinishFFmpegQueue", daemon=True)
        self._thread.start()

    def submit(
        self,
        args: Sequence[str],
        duration_seconds: float | None = None,
        cwd: str | Path | None = None,
        on_progress: ProgressCallback | None = None,
        on_log: LogCallback | None = None,
        stdin_writer: StdinWriter | None = None,
    ) -> FFmpegJob:
        command = list(args)
        if not command or Path(command[0]).name.lower() not in {"ffmpeg", "ffmpeg.exe"}:
            command.insert(0, self.ffmpeg_path)
        job = FFmpegJob(
            command=command,
            duration_seconds=duration_seconds,
            cwd=Path(cwd) if cwd else None,
            on_progress=on_progress,
            on_log=on_log,
            stdin_writer=stdin_writer,
        )
        self._queue.put(job)
        return job

    def shutdown(self) -> None:
        self._queue.put(None)

    def _loop(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                return
            self._execute(job)

    def _execute(self, job: FFmpegJob) -> None:
        job.started_at = time.time()
        try:
            job._process = subprocess.Popen(
                job.command,
                cwd=str(job.cwd) if job.cwd else None,
                stdin=subprocess.PIPE if job.stdin_writer else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
            stdin_thread = None
            if job.stdin_writer and job._process.stdin:
                stdin_thread = threading.Thread(
                    target=self._write_stdin,
                    args=(job,),
                    name="AudioFinishFFmpegStdinWriter",
                    daemon=True,
                )
                stdin_thread.start()
            stderr_thread = threading.Thread(
                target=self._drain_stderr,
                args=(job,),
                name="AudioFinishFFmpegStderrDrain",
                daemon=True,
            )
            stderr_thread.start()
            job.returncode = job._process.wait()
            if stdin_thread:
                stdin_thread.join(timeout=2.0)
            stderr_thread.join(timeout=2.0)
        except Exception as exc:  # pragma: no cover - defensive thread boundary
            job.error = exc
        finally:
            job.ended_at = time.time()
            job._done.set()

    def _write_stdin(self, job: FFmpegJob) -> None:
        if not job._process or not job._process.stdin or not job.stdin_writer:
            return
        try:
            job.stdin_writer(job._process.stdin)
        except BrokenPipeError:
            pass
        except Exception as exc:  # pragma: no cover - defensive thread boundary
            job.error = exc
        finally:
            try:
                job._process.stdin.close()
            except Exception:
                pass

    def _drain_stderr(self, job: FFmpegJob) -> None:
        if not job._process or not job._process.stderr:
            return
        for line in job._process.stderr:
            if isinstance(line, bytes):
                clean = line.decode("utf-8", errors="replace").rstrip()
            else:
                clean = line.rstrip()
            job.stderr_lines.append(clean)
            if job.on_log:
                job.on_log(clean)
            progress = self._parse_progress(clean, job.duration_seconds)
            if progress is not None and job.on_progress:
                job.on_progress(progress, clean)

    @staticmethod
    def _parse_progress(line: str, duration_seconds: float | None) -> float | None:
        if not duration_seconds or duration_seconds <= 0:
            return None
        match = _TIME_RE.search(line)
        if not match:
            return None
        seconds = int(match.group("h")) * 3600 + int(match.group("m")) * 60 + float(match.group("s"))
        return max(0.0, min(1.0, seconds / duration_seconds))
