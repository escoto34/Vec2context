"""Synthetic identifier probes, separate from the unchanged general corpus."""
from contextlib import closing
import json
import os
import sqlite3
from unittest.mock import patch

from vec2context.retrieval import Index

CASES = (
    ("src/auth/refreshTokenHandler.ts", "refresh token handler"),
    ("lib/HTTPServerConfig.py", "http server config"),
    ("tests/revoke_access_key.py", "revoke access key"),
    ("cache::InvalidationQueue", "invalidation queue"),
    ("policy.validateSessionTTL", "validate session ttl"),
    ("storage/S3BucketRegion", "bucket region"),
)


def run(enabled):
    with patch.dict(os.environ, VEC_CODE_TERMS=str(int(enabled)), VEC_E5_DIR=""), closing(
        sqlite3.connect(":memory:")
    ) as db:
        index = Index(db)
        for i, (name, _) in enumerate(CASES):
            index.put(dict(id=f"{i:032x}", level=2, confidence=.9, importance=.6,
                           validation="verified", title="Module", content=f"See {name}",
                           tags=[], entities=[], relations=[]))
        report = {}
        for mode in ("B", "F"):
            for column in (0, 1):
                hits = 0
                for i, case in enumerate(CASES):
                    rows = index.search(case[column], mode=mode, limit=1)
                    hits += bool(rows and rows[0]["id"] == f"{i:032x}")
                report[mode + ("_parts" if column else "_literal")] = hits
        return report


if __name__ == "__main__":
    print(json.dumps({"cases": len(CASES), "off": run(False), "on": run(True)}, indent=2))
