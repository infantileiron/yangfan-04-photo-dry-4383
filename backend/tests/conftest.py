"""Set env before any src import so settings bind to a throwaway SQLite file."""

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="retest-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6390/0"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["ARTIFACTS_DIR"] = _tmp
os.environ["SEED_DEMO"] = "false"
