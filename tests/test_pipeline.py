import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bodycontext.core import Store, parse_table, report
from bodycontext.connectors import APIError, civil, fetch_health, pages
from bodycontext.coach import ask, evidence_for_model


HEADER = ["date", "kcal", "protein_g", "carbs_g", "fat_g", "complete"]
MAPPING = {h: h for h in HEADER}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "test.sqlite"
        self.store = Store(self.path, "demo")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_reimport_corrects_without_duplication(self):
        self.store.replace("nutrition", [{"date": "2026-09-20", "kcal": 2000}], "test")
        self.store.replace("nutrition", [{"date": "2026-09-20", "kcal": 2200}], "test")
        rows = self.store.rows("nutrition", "2026-09-01", "2026-10-01")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows["2026-09-20"]["kcal"], 2200)

    def test_snapshot_deletion_and_range_preservation(self):
        self.store.replace("wearable", [{"date": "2026-09-01"}, {"date": "2026-09-20"}], "test")
        self.store.replace("wearable", [], "test", "2026-09-15", "2026-09-24")
        self.assertEqual(list(self.store.rows("wearable", "2026-09-01", "2026-10-01")), ["2026-09-01"])

    def test_no_demo_live_mixing(self):
        with self.assertRaises(ValueError):
            Store(self.path, "live")

    def test_unknown_is_not_zero(self):
        result = report(self.store, "2026-09-24", 7)
        self.assertIsNone(result["summary"]["mean_estimated_balance_kcal_on_paired_days"])
        self.assertEqual(result["coverage"]["paired_energy_days"], 0)

    def test_balance_uses_only_matched_complete_days(self):
        self.store.replace("nutrition", [
            {"date": "2026-09-20", "kcal": 2200, "protein_g": 140, "complete": True},
            {"date": "2026-09-21", "kcal": 500, "protein_g": 30, "complete": False},
            {"date": "2026-09-22", "kcal": 3000, "protein_g": 160, "complete": True},
        ], "test")
        self.store.replace("wearable", [
            {"date": "2026-09-20", "total_burn_kcal": 2500, "workout_kcal": 600},
            {"date": "2026-09-21", "total_burn_kcal": 2700},
        ], "test")
        result = report(self.store, "2026-09-24", 7)
        self.assertEqual(result["coverage"]["paired_energy_days"], 1)
        self.assertEqual(result["summary"]["mean_estimated_balance_kcal_on_paired_days"], -300)
        self.assertEqual(result["summary"]["mean_intake_kcal_on_complete_days"], 2600)

    def test_end_is_exclusive(self):
        self.store.replace("nutrition", [{"date": "2026-09-24", "kcal": 2200, "protein_g": 140, "complete": True}], "test")
        self.assertEqual(report(self.store, "2026-09-24", 7)["coverage"]["complete_food_days"], 0)

    def test_sparse_weights_do_not_trigger_trend(self):
        self.store.replace("body", [{"date": "2026-09-12", "weight_kg": 80}, {"date": "2026-09-21", "weight_kg": 79}], "test")
        self.assertIsNone(report(self.store, "2026-09-24")["summary"]["weekly_mean_weight_change_kg"])

    def test_weekly_weight_means(self):
        rows = [{"date": f"2026-09-{d}", "weight_kg": 80} for d in (11, 12, 13)]
        rows += [{"date": f"2026-09-{d}", "weight_kg": 81} for d in (20, 21, 22)]
        self.store.replace("body", rows, "test")
        self.assertEqual(report(self.store, "2026-09-24")["summary"]["weekly_mean_weight_change_kg"], 1)

    def test_duplicate_dates_rejected(self):
        row = ["2026-09-20", 2000, 140, 200, 60, "TRUE"]
        with self.assertRaises(ValueError):
            parse_table([HEADER, row, row], MAPPING, "nutrition")

    def test_bad_numbers_and_total_rows_rejected(self):
        for invalid in ("NaN", "Infinity", -50):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_table([HEADER, ["2026-09-20", invalid, 140, 200, 60, True]], MAPPING, "nutrition")
        with self.assertRaises(ValueError):
            parse_table([HEADER, ["Total", 2000, 140, 200, 60, True]], MAPPING, "nutrition")

    def test_partial_and_complete_missing_values(self):
        rows = parse_table([HEADER, ["2026-09-20", "", "", "", "", ""]], MAPPING, "nutrition")
        self.assertIsNone(rows[0]["kcal"])
        self.assertFalse(rows[0]["complete"])
        with self.assertRaises(ValueError):
            parse_table([HEADER, ["2026-09-20", "", "", "", "", True]], MAPPING, "nutrition")

    def test_failed_replace_keeps_previous_data(self):
        self.store.replace("nutrition", [{"date": "2026-09-20", "kcal": 2000}], "test")
        with self.assertRaises(ValueError):
            self.store.replace("nutrition", [{"date": "2026-09-20", "kcal": float("nan")}], "test")
        self.assertEqual(self.store.rows("nutrition", "2026-09-01", "2026-10-01")["2026-09-20"]["kcal"], 2000)

    def test_live_ai_requires_explicit_opt_in(self):
        with self.assertRaisesRegex(ValueError, "Enable sending"):
            ask({"mode": "live"}, "How am I doing?")

    def test_model_payload_is_minimized_and_not_stored(self):
        context = report(self.store, "2026-09-24", 7)
        context["source_status"] = [{"dataset": "nutrition", "fetched_at": "2026-09-24", "source": "private_sheet_id"}]
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "test-model"}), patch("bodycontext.coach.request_json") as request:
            request.return_value = {"output": [{"content": [{"type": "output_text", "text": "Example answer"}]}]}
            self.assertEqual(ask(context, "What is missing?"), "Example answer")
            body = request.call_args.kwargs["body"]
            self.assertFalse(body["store"])
            self.assertNotIn("private_sheet_id", json.dumps(body))


class ConnectorTests(unittest.TestCase):
    @patch("bodycontext.connectors.request_json")
    def test_rollup_chunk_limit_and_civil_midnights(self, request):
        request.return_value = {}
        self.assertEqual(fetch_health("test", "2026-09-01", "2026-09-30", False), [])
        self.assertEqual(request.call_count, 6)
        body = request.call_args_list[0].kwargs["body"]
        self.assertEqual(body["range"], {"start": civil("2026-09-01"), "end": civil("2026-09-15")})
        self.assertNotIn("timeZone", json.dumps(body))

    @patch("bodycontext.connectors.request_json")
    def test_sleep_wake_date_and_no_overlap_double_count(self, request):
        request.side_effect = [
            {"rollupDataPoints": [{"civilStartTime": civil("2026-09-20"), "steps": {"countSum": "0"}}]},
            {"rollupDataPoints": [{"civilStartTime": civil("2026-09-20"), "totalCalories": {"kcalSum": 2600}}]},
            {"dataPoints": [{"sleep": {"interval": {"civilEndTime": civil("2026-09-20")}, "summary": {"minutesAsleep": str(minutes)}}} for minutes in (420, 420, 30)]},
        ]
        rows = fetch_health("test", "2026-09-20", "2026-09-21")
        self.assertEqual(rows[0]["steps"], 0)
        self.assertEqual(rows[0]["longest_sleep_hours"], 7)
        query = parse_qs(urlsplit(request.call_args.args[0]).query)
        self.assertIn("sleep.interval.civil_end_time", query["filter"][0])
        self.assertEqual(query["pageSize"], ["25"])

    @patch("bodycontext.connectors.request_json")
    def test_pagination_and_repeated_page_guard(self, request):
        request.side_effect = [{"dataPoints": [{"x": 1}], "nextPageToken": "a"}, {"dataPoints": [{"x": 2}]}]
        self.assertEqual(list(pages("test", "https://example.test")), [{"x": 1}, {"x": 2}])
        self.assertIn("pageToken=a", request.call_args.args[0])
        request.side_effect = [{"nextPageToken": "a"}, {"nextPageToken": "a"}]
        with self.assertRaises(APIError):
            list(pages("test", "https://example.test"))

    @patch("bodycontext.connectors.request_json")
    def test_duplicate_rollups_rejected(self, request):
        point = {"civilStartTime": civil("2026-09-20"), "steps": {"countSum": "8000"}}
        request.return_value = {"rollupDataPoints": [point, point]}
        with self.assertRaises(APIError):
            fetch_health("test", "2026-09-20", "2026-09-21", False)


if __name__ == "__main__":
    unittest.main()


class HealthTokenAndSleepDateTests(unittest.TestCase):
    def test_sleep_date_uses_local_offset(self):
        from bodycontext.connectors import local_end_date
        # 16:01 UTC at UTC-8 is 08:01 local on the same date; 03:00 UTC at UTC-8 is the previous day.
        self.assertEqual(local_end_date({"endTime": "2026-12-19T16:01:00Z", "endUtcOffset": "-28800s"}), "2026-12-19")
        self.assertEqual(local_end_date({"endTime": "2026-12-19T03:00:00Z", "endUtcOffset": "-28800s"}), "2026-12-18")
        self.assertEqual(local_end_date({"civilEndTime": {"date": {"year": 2026, "month": 1, "day": 2}}}), "2026-01-02")

    def test_health_token_narrowed_from_shared_login(self):
        from bodycontext.connectors import ACTIVITY_SCOPE, SHEETS_SCOPE, access_token
        with tempfile.TemporaryDirectory() as tmp:
            info = {"token": "combined", "refresh_token": "r", "client_id": "c", "client_secret": "s",
                    "token_uri": "https://oauth2.googleapis.com/token", "scopes": [SHEETS_SCOPE, ACTIVITY_SCOPE, "openid"],
                    "expiry": "2999-01-01T00:00:00Z"}
            Path(tmp, "health_token.json").write_text(json.dumps(info))
            cfg = {"private_dir": tmp, "health": {"sleep_enabled": False}}

            def fake_refresh(creds, _request):
                creds.token = "narrow"
            with patch("google.oauth2.credentials.Credentials.refresh", autospec=True, side_effect=fake_refresh) as refresh:
                self.assertEqual(access_token(cfg, "health"), "narrow")
                self.assertEqual(access_token(cfg, "health"), "narrow")  # stored narrowed token is reused
                self.assertEqual(refresh.call_count, 1)
            self.assertEqual(json.loads(Path(tmp, "health_token.json").read_text())["scopes"], [ACTIVITY_SCOPE])
