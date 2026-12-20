"""Compare opt-in remaining estimates on synthetic retrieval and resume calls."""
import json
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vec2context import call
from vec2context.budget import cost
from vec2context.profiles import ToolSurface
from vec2context.budget import encoded


def trial(tool, used, enabled):
    with TemporaryDirectory() as root, patch.dict(
        os.environ, VEC_HOME=root, VEC_PROJECT="remaining", VEC_E5_DIR="", VEC_TRACK_USAGE="0"
    ):
        for name in ("VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION"):
            os.environ.pop(name, None)
        fields = dict(title="Policy", content="Always check the release before deployment.",
                      source="fixture", evidence=["review"])
        call("memory_store", dict(fields, level=0), confirmed=True)
        checkpoint = call("context_checkpoint", dict(fields, operation="1"*32))
        args = {} if tool == "context_retrieve" else dict(id=checkpoint["items"][0]["id"])
        state = call("context_budget_sync", dict(capacity=8192, used=used, reserve=512))["budget_state"]
        if enabled:
            args["include_remaining"] = True
        response = call(tool, args)
        remaining = response.get("remaining_estimate")
        if remaining is not None and not 0 <= remaining <= state["remaining"] - cost(response):
            raise RuntimeError("Estimate exceeds post-response budget")
        return dict(ok=response["ok"], levels=[r["level"] for r in response["items"]],
                    complete=response.get("priority_complete"), cost=cost(response), estimate=remaining)


def run():
    samples = []
    for tool in ("context_retrieve", "context_resume"):
        for used in (0, 4096, 6000, 6500, 6750, 7100, 8192):
            base, extra = [trial(tool, used, enabled) for enabled in (False, True)]
            if any(base[k] != extra[k] for k in ("ok", "levels", "complete")):
                raise RuntimeError("Metadata displaced data")
            samples.append(dict(tool=tool, used=used, base=base, extra=extra))
    return dict(catalog_bytes={p: len(encoded(ToolSurface(p).catalog()))
                               for p in ("compact", "standard", "advanced")}, samples=samples)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
