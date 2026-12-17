# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python unit tests for actionable error formatting and health summaries."""

from __future__ import annotations

import unittest

from mailwoman.client import MailwomanError
from mailwoman.errors import format_health_summary, format_user_error


class TestErrorAndHealthFormatting(unittest.TestCase):
    def test_origin_not_allowed_explains_local_server(self) -> None:
        msg = format_user_error(
            MailwomanError("origin not allowed", status=403),
            endpoint="https://api.mailwoman.post",
        )
        self.assertIn("origin not allowed", msg)
        self.assertIn("npx mailwoman serve", msg)
        self.assertIn("127.0.0.1:3000", msg)

    def test_auth_error_points_to_settings(self) -> None:
        msg = format_user_error(MailwomanError("unauthorized", status=401), endpoint="https://geo.example.com")
        self.assertIn("HTTP 401", msg)
        self.assertIn("Settings -> Options -> Mailwoman", msg)

    def test_rate_limit_vs_daily_quota(self) -> None:
        quota_msg = format_user_error(MailwomanError("osm daily quota exceeded", status=429))
        self.assertIn("daily OpenStreetMap quota", quota_msg)
        rate_msg = format_user_error(MailwomanError("osm rate limit exceeded", status=429))
        self.assertIn("rate-limited", rate_msg)

    def test_503_missing_data_mentions_data_pull(self) -> None:
        msg = format_user_error(
            MailwomanError("reverse geocoder not available", status=503, detail="requires admin db"),
            endpoint="http://127.0.0.1:3000",
        )
        self.assertIn("mailwoman data pull", msg)
        self.assertIn("Parse and Format", msg)

    def test_connection_refused_mentions_port_3000(self) -> None:
        msg = format_user_error(
            MailwomanError("Could not reach the Mailwoman server at http://127.0.0.1:3000/health: Connection refused"),
            endpoint="http://127.0.0.1:3000",
        )
        self.assertIn("npx mailwoman serve", msg)
        self.assertIn("3000", msg)

    def test_health_summary_includes_model_and_data_counts(self) -> None:
        summary = format_health_summary(
            "http://127.0.0.1:3000",
            {
                "status": "ok",
                "model": {"name": "mw-v12", "version": "12.7.0"},
                "data": {
                    "wof_dbs": ["admin-global-priority.db"],
                    "situs_states": ["IL", "NY"],
                    "interpolation_states": ["IL"],
                },
                "dataVersions": {"wof": "2026-11"},
            },
        )
        self.assertIn("http://127.0.0.1:3000", summary)
        self.assertIn("mw-v12 12.7.0", summary)
        self.assertIn("1 WOF DB", summary)
        self.assertIn("2 situs", summary)
        self.assertIn("1 interpolation", summary)
        self.assertIn("packs: 1", summary)


if __name__ == "__main__":
    unittest.main()
