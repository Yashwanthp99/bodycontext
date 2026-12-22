import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .coach import ask
from .connectors import APIError, access_token, authorize, fetch_health, fetch_sheets
from .core import Store, parse_table, read_csv, report

ROOT = Path(__file__).resolve().parents[1]


def load_config(path):
    cfg = json.loads(Path(path).read_text())
    ZoneInfo(cfg["timezone"])
    return cfg


def load_demo(store):
    root = ROOT / "examples"
    for kind in ("nutrition", "body"):
        values = read_csv(root / f"{kind}_daily.csv")
        store.replace(kind, parse_table(values, {h: h for h in values[0]}, kind), "synthetic_example")
    store.replace("wearable", json.loads((root / "wearable_daily.json").read_text()), "synthetic_example")


def main(argv=None):
    parser = argparse.ArgumentParser(description="BodyContext local prototype")
    parser.add_argument("--config", default="config.json")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run synthetic data analytics without accounts or dependencies")
    demo.add_argument("--db", default="data/demo.sqlite")
    auth = commands.add_parser("authorize")
    auth.add_argument("provider", choices=("sheets", "health"))
    commands.add_parser("sync-sheets")
    sync = commands.add_parser("sync-health")
    sync.add_argument("--days", type=int, default=14)
    for name in ("report", "ask"):
        sub = commands.add_parser(name)
        sub.add_argument("--demo", action="store_true")
        sub.add_argument("--days", type=int, default=14)
        sub.add_argument("--end", help="Exclusive end date, YYYY-MM-DD")
        if name == "ask":
            sub.add_argument("question")
            sub.add_argument("--allow-sensitive", action="store_true", help="Send displayed daily summaries and question to OpenAI")
    args = parser.parse_args(argv)
    store = None
    try:
        if args.command == "demo":
            store = Store(args.db, "demo")
            load_demo(store)
            print(json.dumps(report(store, "2026-09-24", 14, {"mode": "recomposition", "protein_g_per_day": 140, "note": "synthetic example target only"}), indent=2))
            return 0
        config = load_config(args.config)
        if args.command == "authorize":
            authorize(config, args.provider)
            print(f"Connected {args.provider}; credentials saved privately")
            return 0
        mode = "demo" if getattr(args, "demo", False) else "live"
        store = Store("data/demo.sqlite" if mode == "demo" else config["database"], mode)
        today = datetime.now(ZoneInfo(config["timezone"])).date()
        if args.command == "sync-sheets":
            snapshots = fetch_sheets(config, access_token(config, "sheets"))
            # All ranges are validated before the first database mutation.
            for warning in snapshots.pop("_warnings", []):
                print("Warning:", warning, file=sys.stderr)
            for kind, rows in snapshots.items():
                store.replace(kind, rows, "google_sheets:" + config["sheets"][kind + "_range"])
            print("Read-only Sheets sync finished; upstream sheet unchanged")
        elif args.command == "sync-health":
            if not 1 <= args.days <= 90:
                raise ValueError("Choose 1–90 sync days")
            start, end = (today - timedelta(days=args.days)).isoformat(), today.isoformat()
            rows = fetch_health(access_token(config, "health"), start, end, config["health"].get("sleep_enabled", True))
            store.replace("wearable", rows, "google_health_v4_civil_daily", start, end)
            print(f"Read-only Health sync finished: {len(rows)} observed days (missing days stay missing)")
        else:
            end = args.end or ("2026-09-24" if mode == "demo" else today.isoformat())
            if mode == "live" and date.fromisoformat(end) > today:
                raise ValueError("Live trend reports must exclude today's unfinished day")
            context = report(store, end, args.days, config.get("goal") if mode == "live" else {"mode": "synthetic example"})
            if args.command == "report":
                print(json.dumps(context, indent=2))
            else:
                print(ask(context, args.question, allow_sensitive=args.allow_sensitive))
        return 0
    except (APIError, ValueError, KeyError, OSError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if store is not None:
            store.close()


if __name__ == "__main__":
    raise SystemExit(main())
