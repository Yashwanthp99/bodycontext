"""Web API tests with Google and OpenAI mocked out."""
import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from fastapi.testclient import TestClient
except ImportError:  # web extras not installed
    TestClient = None

from test_meal_sheet import COLUMNS, grid
from test_daily_log import meal, separator

H = {"X-BodyContext": "1"}


@unittest.skipIf(TestClient is None, "fastapi not installed")
class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        config = json.loads(Path("config.example.json").read_text())
        config.update(database=str(root / "live.sqlite"), private_dir=str(root / "private"))
        config["sheets"].update(spreadsheet_id="sheet123", nutrition_columns=COLUMNS)
        config["goal"] = {"mode": "recomposition", "protein_g_per_day": 140, "kcal_min": 2100, "kcal_max": 2300}
        (root / "config.json").write_text(json.dumps(config))
        cls.env = patch.dict(os.environ, {"BODYCONTEXT_CONFIG": str(root / "config.json"), "SESSION_SECRET": "x" * 40,
                                          "ALLOWED_EMAILS": "me@example.com", "STATE_BUCKET": ""})
        cls.env.start()
        import bodycontext.state
        importlib.reload(bodycontext.state)
        import bodycontext.web as web
        cls.web = importlib.reload(web)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()

    def client(self, signed_in=True):
        client = TestClient(self.web.app)
        if signed_in:
            # Sign in by writing the session the OAuth callback would create.
            @self.web.app.get("/_test_login")
            def _login(request: self.web.Request):
                request.session["user"] = "me@example.com"
                return {}
            client.get("/_test_login")
        return client

    def test_trend_ranges_months_and_fitbit_backfill(self):
        from datetime import timedelta
        web = self.web
        today = web.today()
        calls = []

        def fake_health(token, start, end, sleep=True):
            calls.append((start, end))
            return [{"date": start, "steps": 12000, "total_burn_kcal": 2500}]
        with patch.object(web, "sync", return_value=[]), patch.object(web, "fetch_health", side_effect=fake_health), \
             patch.object(web, "access_token", return_value="t"), patch.object(web.state, "push"):
            c = self.client()
            data = c.get("/api/dashboard?range=3m").json()
            self.assertEqual((data["view"]["days"], data["view"]["by"]), (91, "week"))
            self.assertEqual(calls, [((today - timedelta(days=91)).isoformat(), (today - timedelta(days=30)).isoformat())])
            c.get("/api/dashboard?range=28")
            c.get("/api/dashboard?range=3m")
            self.assertEqual(len(calls), 1)  # history is fetched once, then kept
            self.assertEqual(c.get("/api/dashboard?days=7").json()["view"]["by"], "day")
            month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
            view = c.get("/api/dashboard?month=" + month).json()["view"]
            self.assertEqual((view["start"][:7], view["by"]), (month, "day"))
            self.assertEqual(c.get("/api/dashboard?range=2y").status_code, 400)
            self.assertEqual(c.get("/api/dashboard?month=2999-01").status_code, 400)

    def test_requires_sign_in(self):
        self.assertEqual(self.client(False).get("/api/me").status_code, 401)
        self.assertEqual(self.client(False).get("/").status_code, 200)  # app shell is public

    def test_post_needs_custom_header(self):
        self.assertEqual(self.client().post("/api/sync").status_code, 403)

    def test_day_view_totals(self):
        sheet = grid(meal("2026-11-02", kcal=500, protein=30), meal("2026-11-02", status="Skipped", kcal=900))
        with patch.object(self.web, "access_token", return_value="t"), \
             patch("bodycontext.meal_sheet.sheet_grid", return_value=sheet):
            data = self.client().get("/api/day?day=2026-11-02").json()
        self.assertEqual(data["totals"]["kcal"], 500)
        self.assertEqual(len(data["entries"]), 2)
        self.assertEqual(data["goal"]["protein_g_per_day"], 140)

    def test_save_writes_and_rejects_future(self):
        sheet = grid(meal("2026-11-01"))
        sent = []
        with patch.object(self.web, "access_token", return_value="t"), \
             patch("bodycontext.meal_sheet.sheet_grid", return_value=sheet), \
             patch("bodycontext.meal_sheet.request_json", side_effect=lambda url, **kw: sent.append(kw["body"]) or {}), \
             patch.object(self.web, "sync", return_value=[]), \
             patch.object(self.web, "today", return_value=__import__("datetime").date(2026, 11, 2)):
            c = self.client()
            item = {"food": "Paneer", "kcal": 265, "protein_g": 18, "carbs_g": 1, "fat_g": 20}
            r = c.post("/api/log/save", headers=H, json={"date": "2026-11-02", "items": [item], "close_previous": True})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["closed_previous"], "2026-11-01")
            self.assertEqual(c.post("/api/log/save", headers=H, json={"date": "2026-11-03", "items": [item]}).status_code, 400)
        kinds = [next(iter(req)) for req in sent[0]["requests"]]
        self.assertEqual(kinds, ["repeatCell", "copyPaste", "updateCells"])

    def test_parse_uses_ai_and_chat_needs_consent(self):
        with patch.object(self.web.meal_ai, "extract", return_value=[{"food": "Milk"}]) as extract:
            r = self.client().post("/api/log/parse", headers=H, json={"text": "a glass of milk", "meals": ["Breakfast"]})
        self.assertEqual(r.json()["items"][0]["food"], "Milk")
        self.assertEqual(extract.call_args.args[2], ["Breakfast"])
        self.assertEqual(self.client().post("/api/chat", headers=H, json={"question": "hi"}).status_code, 400)

    def test_expired_google_login_asks_to_reconnect(self):
        from bodycontext.connectors import APIError
        with patch.object(self.web, "access_token", side_effect=APIError("Google token refresh failed; reconnect")):
            r = self.client().get("/api/day")
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()["reconnect"])


if __name__ == "__main__":
    unittest.main()
