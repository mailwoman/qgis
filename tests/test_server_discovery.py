# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python unit tests for managed local Mailwoman CLI discovery and command builders."""

from __future__ import annotations

import os
import pathlib
import stat
import tempfile
import unittest

from mailwoman.client import DEFAULT_PORT
from mailwoman.server_discovery import (
    DetectedRuntime,
    build_data_pull_command,
    build_process_env,
    build_serve_command,
    detect_mailwoman_runtime,
    has_geocoding_data,
    strip_ansi,
)


def _touch_executable(path: pathlib.Path) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class TestServerDiscovery(unittest.TestCase):
    def test_detects_custom_executable_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom = _touch_executable(pathlib.Path(tmp) / "custom-mw")
            rt = detect_mailwoman_runtime(str(custom), env={"PATH": ""}, home=pathlib.Path(tmp), platform="linux")
            self.assertIsNotNone(rt)
            assert rt is not None
            self.assertEqual(rt.kind, "custom")
            self.assertEqual(rt.executable, str(custom))
            self.assertEqual(rt.args_prefix, ())

            missing = detect_mailwoman_runtime(
                str(pathlib.Path(tmp) / "missing"), env={"PATH": ""}, home=pathlib.Path(tmp), platform="linux"
            )
            self.assertIsNone(missing)

    def test_detects_mailwoman_over_npx_and_finds_nvm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            nvm_bin = home / ".nvm" / "versions" / "node" / "v24.10.0" / "bin"
            npx_path = _touch_executable(nvm_bin / "npx")

            # Only npx installed -> falls back to npx --yes mailwoman
            rt_npx = detect_mailwoman_runtime("", env={"PATH": ""}, home=home, platform="linux")
            self.assertIsNotNone(rt_npx)
            assert rt_npx is not None
            self.assertEqual(rt_npx.kind, "npx")
            self.assertEqual(rt_npx.executable, str(npx_path))
            self.assertEqual(rt_npx.args_prefix, ("--yes", "mailwoman"))

            # When mailwoman is installed, prefers it directly over npx
            mw_path = _touch_executable(nvm_bin / "mailwoman")
            rt_mw = detect_mailwoman_runtime("", env={"PATH": ""}, home=home, platform="linux")
            self.assertIsNotNone(rt_mw)
            assert rt_mw is not None
            self.assertEqual(rt_mw.kind, "mailwoman")
            self.assertEqual(rt_mw.executable, str(mw_path))
            self.assertEqual(rt_mw.args_prefix, ())

    def test_build_serve_and_data_pull_commands(self) -> None:
        rt = DetectedRuntime("npx", "/usr/bin/npx", ("--yes", "mailwoman"), "/usr/bin/npx --yes mailwoman")
        prog, args = build_serve_command(rt)
        self.assertEqual(prog, "/usr/bin/npx")
        self.assertEqual(
            args, ["--yes", "mailwoman", "serve", "--host", "127.0.0.1", "--port", str(DEFAULT_PORT), "--cpus", "1"]
        )

        pull_prog, pull_args = build_data_pull_command(rt, "candidate")
        self.assertEqual(pull_prog, "/usr/bin/npx")
        self.assertEqual(pull_args, ["--yes", "mailwoman", "data", "pull", "candidate"])

    def test_build_process_env_prepends_exe_dir_and_sets_data_root(self) -> None:
        env = build_process_env({"PATH": "/usr/bin"}, executable="/opt/node/bin/mailwoman", data_root="/srv/mw-data")
        self.assertTrue(env["PATH"].startswith(f"/opt/node/bin{os.pathsep}"))
        self.assertEqual(env["NO_COLOR"], "1")
        self.assertEqual(env["CI"], "1")
        self.assertEqual(env["MAILWOMAN_DATA_ROOT"], "/srv/mw-data")

    def test_strip_ansi_and_has_geocoding_data(self) -> None:
        self.assertEqual(strip_ansi("\x1b[32mOnline\x1b[0m"), "Online")
        self.assertFalse(has_geocoding_data(None))
        self.assertFalse(has_geocoding_data({"status": "ok", "data": {"wof_dbs": []}}))
        self.assertTrue(has_geocoding_data({"status": "ok", "data": {"wof_dbs": ["admin.db"]}}))
        self.assertTrue(has_geocoding_data({"status": "ok", "dataVersions": {"wof": "2026-12"}}))


if __name__ == "__main__":
    unittest.main()
