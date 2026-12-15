"""Private pipe lifecycle using a tiny synthetic responder. No MLX installation required."""
import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Service"))
from local_worker import TextWorker


class Isolation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        support = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.worker = TextWorker(support)
        self.worker.python = Path(sys.executable)
        self.worker.script.parent.mkdir()
        self.worker.script.write_text('''
import json, sys, time
print('{"ready":true}', flush=True)
for line in sys.stdin:
    value = json.loads(line)
    if value.get("wait"):
        time.sleep(2)
    print(json.dumps(value), flush=True)
''')
        self.addAsyncCleanup(self.worker.stop)

    async def test_cancel_never_delivers_prior_message(self):
        worker = self.worker
        worker.warm()
        self.assertTrue(await worker.startup)
        first = worker.process
        with self.assertRaises(TimeoutError):
            await asyncio.wait_for(worker.generate({"wait": True}), .05)
        self.assertIsNotNone(first.returncode)
        self.assertFalse(worker.ready)
        worker.warm()
        self.assertTrue(await worker.startup)
        self.assertEqual(await worker.generate({"id": 2}), {"id": 2})
        await worker.stop()
        self.assertFalse(worker.ready)

    async def test_concurrent_requests_and_oversize(self):
        worker = self.worker
        worker.warm()
        startup = worker.startup
        worker.warm()
        self.assertIs(worker.startup, startup)
        await startup
        items = [{"id": i, "text": "合成\n文本"} for i in range(10)]
        self.assertEqual(await asyncio.gather(*(worker.generate(item) for item in items)), items)
        with self.assertRaises(ValueError):
            await worker.generate({"text": "a" * 65536})

    async def test_missing_and_failed_startup(self):
        worker = self.worker
        worker.script.unlink()
        with self.assertRaises(RuntimeError):
            await worker.generate({})
        worker.script.write_text('print("not ready")')
        worker.warm()
        self.assertFalse(await worker.startup)
        self.assertFalse(worker.ready)
