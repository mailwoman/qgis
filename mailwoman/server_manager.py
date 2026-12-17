# SPDX-License-Identifier: GPL-2.0-or-later
"""QProcess-backed lifecycle manager for a QGIS-managed local Mailwoman server.

Runs the user's installed ``mailwoman`` CLI (or ``npx --yes mailwoman``) as an
external localhost HTTP process, polls ``GET /health`` asynchronously, adopts any
already-running server on the configured port without killing it on exit, and
terminates child processes cleanly when the plugin unloads or QGIS exits.
"""

from __future__ import annotations

import logging
import os
import time
from collections import deque
from typing import Any

from qgis.core import QgsApplication, QgsTask
from qgis.PyQt.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal

from . import settings
from .client import MailwomanError, clear_capability_cache
from .compat import PROCESS_CHANNEL_MERGED, PROCESS_STATE_NOT_RUNNING, TASK_FLAG_CAN_CANCEL
from .errors import format_health_summary
from .server_discovery import (
    DetectedRuntime,
    build_data_pull_command,
    build_process_env,
    build_serve_command,
    detect_mailwoman_runtime,
    has_geocoding_data,
    strip_ansi,
)

_LOG = logging.getLogger(__name__)

STATE_STOPPED = "stopped"
STATE_STARTING = "starting"
STATE_RUNNING = "running"
STATE_EXTERNAL = "external"
STATE_STOPPING = "stopping"
STATE_NOT_INSTALLED = "not_installed"
STATE_ERROR = "error"

_POLL_INTERVAL_MS = 450
_STARTUP_TIMEOUT_S = 45.0
_MAX_LOG_LINES = 250


class _ProbeHealthTask(QgsTask):
    """Lightweight non-blocking health probe used by ``MailwomanServerManager``."""

    def __init__(self, endpoint: str, on_done: Any) -> None:
        super().__init__("Mailwoman: check local server health", TASK_FLAG_CAN_CANCEL)
        self.endpoint = endpoint
        self._on_done = on_done
        self.health_data: dict[str, Any] | None = None
        self.error_text: str | None = None

    def run(self) -> bool:
        if self.isCanceled():
            return False
        try:
            with settings.client(self.endpoint, timeout_override=2.0) as client:
                client.max_retries = 0
                self.health_data = client.health()
                return True
        except (ValueError, MailwomanError) as error:
            self.error_text = str(error)
            return False
        except Exception as error:  # pragma: no cover - defensive worker guard
            self.error_text = str(error)
            return False

    def finished(self, result: bool) -> None:
        if self._on_done is not None:
            self._on_done(bool(result), self.health_data, self.error_text)


class MailwomanServerManager(QObject):
    """Manages an optional local ``mailwoman serve`` child process inside QGIS."""

    stateChanged = pyqtSignal(str, str)
    logUpdated = pyqtSignal(str)
    healthUpdated = pyqtSignal(object)
    dataPullStateChanged = pyqtSignal(bool, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = STATE_STOPPED
        self._status_message = "Local server stopped"
        self._health: dict[str, Any] | None = None
        self._runtime: DetectedRuntime | None = None
        self._process: QProcess | None = None
        self._pull_process: QProcess | None = None
        self._active_probe: _ProbeHealthTask | None = None
        self._log_lines: deque[str] = deque(maxlen=_MAX_LOG_LINES)
        self._start_deadline = 0.0
        self._active_port = settings.local_port()
        self._stopping = False

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_health_tick)

    @property
    def state(self) -> str:
        return self._state

    @property
    def status_message(self) -> str:
        return self._status_message

    @property
    def health(self) -> dict[str, Any] | None:
        return self._health

    @property
    def endpoint(self) -> str:
        return settings.local_endpoint(self._active_port)

    @property
    def is_pulling_data(self) -> bool:
        return self._pull_process is not None and self._pull_process.state() != PROCESS_STATE_NOT_RUNNING

    def has_geocoding_data(self) -> bool:
        return has_geocoding_data(self._health)

    def log_text(self) -> str:
        return "\n".join(self._log_lines)

    def detect_runtime(self) -> DetectedRuntime | None:
        self._runtime = detect_mailwoman_runtime(settings.executable_path())
        return self._runtime

    def _set_state(self, new_state: str, message: str) -> None:
        self._state = new_state
        self._status_message = message
        self.stateChanged.emit(new_state, message)

    def _append_log(self, raw_text: str) -> None:
        cleaned = strip_ansi(raw_text)
        added: list[str] = []
        for line in cleaned.splitlines():
            stripped = line.rstrip()
            if stripped:
                self._log_lines.append(stripped)
                added.append(stripped)
        if added:
            self.logUpdated.emit("\n".join(added))

    def is_managed_running(self) -> bool:
        return self._process is not None and self._process.state() != PROCESS_STATE_NOT_RUNNING

    def ensure_started(self) -> None:
        """Start the local server if in managed mode, auto-start is enabled, and not yet running."""
        if settings.server_mode() != settings.SERVER_MODE_MANAGED:
            return
        if not settings.auto_start_server():
            return
        if self._state in (STATE_STARTING, STATE_RUNNING, STATE_EXTERNAL):
            return
        self.start()

    def start(self, *, force_restart: bool = False) -> None:
        """Adopt an already-running local server or launch a managed ``mailwoman serve`` process."""
        if force_restart and self.is_managed_running():
            self.stop(wait_ms=2000)

        if self._state == STATE_STARTING:
            return

        self._active_port = settings.local_port()
        target = self.endpoint
        self._stopping = False
        self._set_state(STATE_STARTING, f"Checking {target}…")

        if force_restart:
            self._spawn_managed_process()
            return

        # First check whether a Mailwoman server is already listening on this port.
        def _on_precheck(ok: bool, health: dict[str, Any] | None, _err: str | None) -> None:
            self._active_probe = None
            if self._stopping:
                return
            if ok:
                self._health = health
                self.healthUpdated.emit(health)
                clear_capability_cache(target)
                self._set_state(STATE_EXTERNAL, format_health_summary(target, health))
                return
            self._spawn_managed_process()

        probe = _ProbeHealthTask(target, _on_precheck)
        self._active_probe = probe
        QgsApplication.taskManager().addTask(probe)

    def _spawn_managed_process(self) -> None:
        runtime = self.detect_runtime()
        if runtime is None:
            custom = settings.executable_path()
            if custom:
                msg = f"Configured Mailwoman CLI not found or not executable: {custom}"
            else:
                msg = "Mailwoman CLI not found. Install Node.js and run `npm install -g mailwoman`, or switch to Remote server."
            self._set_state(STATE_NOT_INSTALLED, msg)
            return

        program, args = build_serve_command(runtime, port=self._active_port, cpus=1)
        env_dict = build_process_env(os.environ, executable=runtime.executable, data_root=settings.data_root())

        proc = QProcess(self)
        proc.setProcessChannelMode(PROCESS_CHANNEL_MERGED)
        qenv = QProcessEnvironment.systemEnvironment()
        for key, value in env_dict.items():
            qenv.insert(key, value)
        proc.setProcessEnvironment(qenv)
        proc.readyReadStandardOutput.connect(self._on_process_output)
        proc.errorOccurred.connect(self._on_process_error)
        proc.finished.connect(self._on_process_finished)

        self._process = proc
        self._start_deadline = time.monotonic() + _STARTUP_TIMEOUT_S
        self._append_log(f"[mailwoman-qgis] Starting: {program} {' '.join(args)}")
        self._set_state(STATE_STARTING, f"Starting local Mailwoman server on port {self._active_port}…")
        proc.start(program, args)
        self._poll_timer.start()

    def _on_process_output(self) -> None:
        if self._process is None:
            return
        raw = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if raw:
            self._append_log(raw)

    def _on_process_error(self, _error: Any) -> None:
        if self._stopping:
            return
        detail = self._process.errorString() if self._process is not None else "Process failed to start"
        self._append_log(f"[mailwoman-qgis] Process error: {detail}")
        self._poll_timer.stop()
        self._set_state(STATE_ERROR, f"Local server failed to start: {detail}")

    def _on_process_finished(self, exit_code: int, _exit_status: Any) -> None:
        self._poll_timer.stop()
        self._on_process_output()
        self._process = None
        self._health = None
        self.healthUpdated.emit(None)
        if self._stopping:
            self._stopping = False
            self._set_state(STATE_STOPPED, "Local server stopped")
            return
        tail = self._log_lines[-1] if self._log_lines else f"exit code {exit_code}"
        self._set_state(STATE_ERROR, f"Local server exited unexpectedly ({exit_code}): {tail}")

    def _poll_health_tick(self) -> None:
        if self._state != STATE_STARTING or self._stopping:
            self._poll_timer.stop()
            return
        if not self.is_managed_running():
            self._poll_timer.stop()
            return
        if time.monotonic() > self._start_deadline:
            self._poll_timer.stop()
            self._set_state(
                STATE_ERROR,
                f"Local server on port {self._active_port} did not become healthy within {int(_STARTUP_TIMEOUT_S)} s. Check the server log.",
            )
            return
        if self._active_probe is not None:
            return

        target = self.endpoint

        def _on_poll(ok: bool, health: dict[str, Any] | None, _err: str | None) -> None:
            self._active_probe = None
            if self._stopping or self._state != STATE_STARTING:
                return
            if ok:
                self._poll_timer.stop()
                self._health = health
                self.healthUpdated.emit(health)
                clear_capability_cache(target)
                self._set_state(STATE_RUNNING, format_health_summary(target, health))

        probe = _ProbeHealthTask(target, _on_poll)
        self._active_probe = probe
        QgsApplication.taskManager().addTask(probe)

    def refresh_health(self) -> None:
        """Probe ``GET /health`` on the current local port and update state."""
        if self._active_probe is not None:
            return
        target = self.endpoint

        def _on_done(ok: bool, health: dict[str, Any] | None, _err: str | None) -> None:
            self._active_probe = None
            if ok:
                self._health = health
                self.healthUpdated.emit(health)
                next_state = STATE_RUNNING if self.is_managed_running() else STATE_EXTERNAL
                self._set_state(next_state, format_health_summary(target, health))
            elif not self.is_managed_running():
                self._health = None
                self.healthUpdated.emit(None)
                if self.detect_runtime() is None:
                    self._set_state(
                        STATE_NOT_INSTALLED,
                        "Mailwoman CLI not found. Install Node.js and run `npm install -g mailwoman`, or switch to Remote server.",
                    )
                else:
                    self._set_state(STATE_STOPPED, f"Local server stopped (port {self._active_port})")

        probe = _ProbeHealthTask(target, _on_done)
        self._active_probe = probe
        QgsApplication.taskManager().addTask(probe)

    def stop(self, *, wait_ms: int = 2500) -> None:
        """Stop the QGIS-managed local server cleanly (never kills external servers)."""
        self._poll_timer.stop()
        if self._active_probe is not None:
            self._active_probe.cancel()
            self._active_probe = None

        if self._pull_process is not None and self._pull_process.state() != PROCESS_STATE_NOT_RUNNING:
            self._pull_process.terminate()
            if wait_ms > 0 and not self._pull_process.waitForFinished(min(1500, wait_ms)):
                self._pull_process.kill()
            self._pull_process = None

        if self._process is None or self._process.state() == PROCESS_STATE_NOT_RUNNING:
            self._process = None
            if self._state != STATE_EXTERNAL:
                self._health = None
                self.healthUpdated.emit(None)
                self._set_state(STATE_STOPPED, "Local server stopped")
            return

        self._stopping = True
        self._set_state(STATE_STOPPING, "Stopping local Mailwoman server…")
        self._append_log("[mailwoman-qgis] Stopping local server…")
        self._process.terminate()
        if wait_ms > 0 and not self._process.waitForFinished(wait_ms):
            self._append_log("[mailwoman-qgis] Server did not exit gracefully; killing process.")
            self._process.kill()
            self._process.waitForFinished(1000)
        self._process = None
        self._health = None
        self.healthUpdated.emit(None)
        self._stopping = False
        self._set_state(STATE_STOPPED, "Local server stopped")

    def pull_candidate_data(self) -> bool:
        """Run ``mailwoman data pull candidate`` asynchronously and restart the managed server when done."""
        if self.is_pulling_data:
            return False
        runtime = self.detect_runtime()
        if runtime is None:
            self.dataPullStateChanged.emit(False, "Mailwoman CLI not found.")
            return False

        program, args = build_data_pull_command(runtime, "candidate")
        env_dict = build_process_env(os.environ, executable=runtime.executable, data_root=settings.data_root())

        proc = QProcess(self)
        proc.setProcessChannelMode(PROCESS_CHANNEL_MERGED)
        qenv = QProcessEnvironment.systemEnvironment()
        for key, value in env_dict.items():
            qenv.insert(key, value)
        proc.setProcessEnvironment(qenv)
        proc.readyReadStandardOutput.connect(self._on_pull_output)
        proc.finished.connect(self._on_pull_finished)

        self._pull_process = proc
        self._append_log(f"[mailwoman-qgis] Pulling candidate data: {program} {' '.join(args)}")
        self.dataPullStateChanged.emit(True, "Downloading candidate gazetteer data…")
        proc.start(program, args)
        return True

    def _on_pull_output(self) -> None:
        if self._pull_process is None:
            return
        raw = bytes(self._pull_process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if raw:
            self._append_log(raw)

    def _on_pull_finished(self, exit_code: int, _exit_status: Any) -> None:
        self._on_pull_output()
        self._pull_process = None
        if exit_code == 0:
            self.dataPullStateChanged.emit(False, "Candidate data installed. Restarting local server…")
            if self.is_managed_running():
                self.start(force_restart=True)
            else:
                self.refresh_health()
        else:
            self.dataPullStateChanged.emit(False, f"Data pull failed (exit {exit_code}). Check the server log.")


_SHARED_MANAGER: MailwomanServerManager | None = None


def set_shared_server_manager(manager: MailwomanServerManager | None) -> None:
    """Register the active plugin's ``MailwomanServerManager`` so Options and Dock stay in sync."""
    global _SHARED_MANAGER
    _SHARED_MANAGER = manager


def get_shared_server_manager() -> MailwomanServerManager | None:
    """Return the active plugin's ``MailwomanServerManager``, if initialized."""
    return _SHARED_MANAGER
