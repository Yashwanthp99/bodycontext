"""Keep the SQLite database and Google tokens in a private Cloud Storage bucket.

Cloud Run containers lose their files when they stop, so the app downloads
these few files at startup and uploads them after each change. Without
STATE_BUCKET set (running on your laptop) this module does nothing.
"""
import os
from pathlib import Path

BUCKET = os.getenv("STATE_BUCKET")
PREFIX = "state/"


def _paths(config):
    private = Path(config["private_dir"])
    return [Path(config["database"]), private / "sheets_token.json", private / "health_token.json"]


def _bucket():
    from google.cloud import storage
    return storage.Client().bucket(BUCKET)


def pull(config):
    if not BUCKET:
        return
    bucket = _bucket()
    for path in _paths(config):
        blob = bucket.blob(PREFIX + path.as_posix())
        if blob.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            blob.download_to_filename(str(path))
            path.chmod(0o600)


def push(config):
    if not BUCKET:
        return
    bucket = _bucket()
    for path in _paths(config):
        if path.exists():
            bucket.blob(PREFIX + path.as_posix()).upload_from_filename(str(path))
