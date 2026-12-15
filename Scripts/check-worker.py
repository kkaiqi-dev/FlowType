"""Measure the optional 1.7B text path using synthetic cases only, without an HTTP listener."""
import asyncio
from collections import Counter
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Service"))
import language
from local_worker import TextWorker
from local_model import CASES, normalized


async def check():
    worker = TextWorker(Path.home() / "Library/Application Support/FlowType")
    worker.script = Path(__file__).with_name("local_model.py").resolve()
    cfg = {"provider": "openai", "base_url": "http://127.0.0.1:49362/v1",
           "model": "local-qwen3", "fast_path": False}
    started = time.monotonic()
    worker.warm()
    try:
        if not worker.startup or not await worker.startup:
            raise SystemExit("Local model unavailable. Run bash Scripts/local-model.sh setup")
        load_ms = (time.monotonic() - started) * 1000
        outcomes = Counter()
        elapsed = []
        matches = 0
        for _, raw, expected in CASES:
            start = time.monotonic()
            text, status = await language.polish(raw, "dictate", {}, [], cfg, {}, "",
                                                 local_infer=worker.generate)
            elapsed.append((time.monotonic() - start) * 1000)
            outcomes[status] += 1
            matches += normalized(text) in map(normalized, expected)
        print(json.dumps({"profile": "policy + private worker", "samples": len(CASES), "passed": matches,
                          "statuses": outcomes, "load_ms": round(load_ms, 1),
                          "p50_ms": round(statistics.median(elapsed), 1), "max_ms": round(max(elapsed), 1)}))
        if not outcomes["ok"]:
            raise SystemExit("No accepted model responses")
    finally:
        await worker.stop()


if __name__ == "__main__":
    asyncio.run(check())
