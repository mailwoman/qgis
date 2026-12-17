# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python discovery and command builders for a QGIS-managed local Mailwoman server.

This module does not import QGIS or PyQt so runtime detection, PATH augmentation,
and command construction can be unit-tested on any Python 3.10+ host.
"""

from __future__ import annotations

import os
import pathlib
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass

from .client import DEFAULT_PORT

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


@dataclass(frozen=True)
class DetectedRuntime:
    """An executable capable of launching a local Mailwoman server."""

    kind: str  # "custom", "mailwoman", or "npx"
    executable: str
    args_prefix: tuple[str, ...]
    display: str


def strip_ansi(text: str) -> str:
    """Remove terminal ANSI escape sequences from process log output."""
    return _ANSI_ESCAPE_RE.sub("", text)


def _version_sort_key(path: pathlib.Path) -> tuple[int, ...]:
    parts = re.findall(r"\d+", path.name)
    return tuple(int(p) for p in parts) if parts else (0,)


def candidate_search_dirs(
    *,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
    platform: str | None = None,
) -> list[pathlib.Path]:
    """Return ordered directories to search for ``mailwoman`` or ``npx``.

    Desktop QGIS launched from a GUI menu often inherits a minimal ``PATH`` that omits
    ``nvm``, ``volta``, ``fnm``, Homebrew, and user npm global directories.
    """
    env_map = env if env is not None else os.environ
    home_dir = home if home is not None else pathlib.Path.home()
    plat = platform if platform is not None else sys.platform

    dirs: list[pathlib.Path] = []
    seen: set[str] = set()

    def _add(p: pathlib.Path) -> None:
        key = str(p)
        if key and key not in seen:
            seen.add(key)
            dirs.append(p)

    raw_path = env_map.get("PATH", "")
    for segment in raw_path.split(os.pathsep):
        segment = segment.strip()
        if segment:
            _add(pathlib.Path(segment))

    if plat.startswith("win"):
        appdata = env_map.get("APPDATA")
        local_appdata = env_map.get("LOCALAPPDATA")
        program_files = env_map.get("ProgramFiles", r"C:\Program Files")
        if appdata:
            _add(pathlib.Path(appdata) / "npm")
        _add(pathlib.Path(program_files) / "nodejs")
        if local_appdata:
            _add(pathlib.Path(local_appdata) / "Volta" / "bin")
            _add(pathlib.Path(local_appdata) / "fnm_multishells")
        _add(home_dir / ".volta" / "bin")
        _add(home_dir / ".fnm" / "current")
    else:
        # Prefer newest nvm-installed Node binary if present.
        nvm_root = home_dir / ".nvm" / "versions" / "node"
        if nvm_root.is_dir():
            versions = sorted(
                (child for child in nvm_root.iterdir() if child.is_dir()),
                key=_version_sort_key,
                reverse=True,
            )
            for ver_dir in versions:
                _add(ver_dir / "bin")
        _add(home_dir / ".volta" / "bin")
        _add(home_dir / ".fnm" / "current" / "bin")
        _add(home_dir / ".npm-global" / "bin")
        _add(home_dir / ".local" / "bin")
        _add(pathlib.Path("/opt/homebrew/bin"))
        _add(pathlib.Path("/usr/local/bin"))
        _add(pathlib.Path("/usr/bin"))

    return dirs


def _is_executable_file(path: pathlib.Path, *, is_windows: bool) -> bool:
    if not path.is_file():
        return False
    if is_windows:
        return True
    return os.access(path, os.X_OK)


def _find_in_dirs(names: tuple[str, ...], dirs: list[pathlib.Path], *, is_windows: bool) -> pathlib.Path | None:
    for directory in dirs:
        if not directory.is_dir():
            continue
        for name in names:
            candidate = directory / name
            if _is_executable_file(candidate, is_windows=is_windows):
                return candidate
    return None


def detect_mailwoman_runtime(
    custom_path: str = "",
    *,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
    platform: str | None = None,
) -> DetectedRuntime | None:
    """Locate a local ``mailwoman`` CLI or ``npx`` executable."""
    plat = platform if platform is not None else sys.platform
    is_windows = plat.startswith("win")

    custom = custom_path.strip()
    if custom:
        candidate = pathlib.Path(custom).expanduser()
        if _is_executable_file(candidate, is_windows=is_windows):
            return DetectedRuntime(
                kind="custom",
                executable=str(candidate),
                args_prefix=(),
                display=str(candidate),
            )
        return None

    dirs = candidate_search_dirs(env=env, home=home, platform=plat)
    mw_names = ("mailwoman.cmd", "mailwoman.exe", "mailwoman") if is_windows else ("mailwoman",)
    mw_bin = _find_in_dirs(mw_names, dirs, is_windows=is_windows)
    if mw_bin is not None:
        return DetectedRuntime(
            kind="mailwoman",
            executable=str(mw_bin),
            args_prefix=(),
            display=str(mw_bin),
        )

    npx_names = ("npx.cmd", "npx.exe", "npx") if is_windows else ("npx",)
    npx_bin = _find_in_dirs(npx_names, dirs, is_windows=is_windows)
    if npx_bin is not None:
        return DetectedRuntime(
            kind="npx",
            executable=str(npx_bin),
            args_prefix=("--yes", "mailwoman"),
            display=f"{npx_bin} --yes mailwoman",
        )

    return None


def build_serve_command(
    runtime: DetectedRuntime,
    *,
    port: int = DEFAULT_PORT,
    cpus: int = 1,
) -> tuple[str, list[str]]:
    """Build ``(program, argv)`` for ``mailwoman serve`` bound to localhost."""
    args = [
        *runtime.args_prefix,
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(int(port)),
        "--cpus",
        str(max(1, int(cpus))),
    ]
    return runtime.executable, args


def build_data_pull_command(
    runtime: DetectedRuntime,
    bundle: str = "candidate",
) -> tuple[str, list[str]]:
    """Build ``(program, argv)`` for ``mailwoman data pull <bundle>``."""
    args = [*runtime.args_prefix, "data", "pull", bundle]
    return runtime.executable, args


def build_process_env(
    base_env: Mapping[str, str],
    *,
    executable: str,
    data_root: str = "",
) -> dict[str, str]:
    """Prepare environment variables for a QGIS-managed ``mailwoman`` child process."""
    out = dict(base_env)
    exe_dir = str(pathlib.Path(executable).resolve().parent)
    existing_path = out.get("PATH", "")
    path_parts = [p for p in existing_path.split(os.pathsep) if p] if existing_path else []
    if exe_dir and exe_dir not in path_parts:
        out["PATH"] = os.pathsep.join([exe_dir, *path_parts]) if path_parts else exe_dir
    out["NO_COLOR"] = "1"
    out["CI"] = "1"
    clean_data_root = data_root.strip()
    if clean_data_root:
        out["MAILWOMAN_DATA_ROOT"] = str(pathlib.Path(clean_data_root).expanduser())
    return out


def has_geocoding_data(health: Mapping[str, object] | None) -> bool:
    """Return True if ``GET /health`` reports loaded WOF or address-point data."""
    if not isinstance(health, Mapping):
        return False
    data_block = health.get("data")
    if isinstance(data_block, Mapping):
        for key in ("wof_dbs", "situs_states", "interpolation_states"):
            val = data_block.get(key)
            if isinstance(val, list) and len(val) > 0:
                return True
            if isinstance(val, int) and val > 0:
                return True
    data_versions = health.get("dataVersions")
    if isinstance(data_versions, Mapping) and len(data_versions) > 0:
        return True
    return False
