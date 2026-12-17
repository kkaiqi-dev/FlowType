"""Offscreen lifecycle and audio tests. Do not access the user's desktop or microphone."""
import io
import ctypes
import threading
import time
import unittest
import wave
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

import numpy as np
import win32con as vk
from PySide6.QtWidgets import QApplication

from backend import Take, join, limited
from capture import Recorder, Segments
from controller import Controller, review_due
from hotkeys import Gesture
import storage as store


class Contracts(unittest.TestCase):
    def test_atomic_save_retries_sharing_conflicts_and_cleans_up(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        store.write("keys.json", {"test": "old"})
        conflict = PermissionError()
        conflict.winerror = 5
        replace = store.os.replace

        def busy_once(src, dest):
            if rename.call_count == 1:
                raise conflict
            replace(src, dest)

        with patch("storage.os.replace", side_effect=busy_once) as rename:
            store.write("keys.json", {"test": "new"})
        self.assertEqual(rename.call_count, 2)
        with patch("storage.os.replace", side_effect=conflict), self.assertRaises(PermissionError):
            store.write("keys.json", {"test": "third"})
        self.assertEqual(store.read("keys.json"), {"test": "new"})
        self.assertEqual(list(root.iterdir()), [root / "keys.json"])

    def test_tap_chords_and_hold(self):
        gesture = Gesture()
        gesture.event("down", 1, False)
        gesture.event("shift", 1.1, False)
        self.assertEqual(gesture.event("up", 1.3, False), "translate")
        gesture.event("down", 2, False)
        gesture.event("interrupt", 2.1, False)
        self.assertIsNone(gesture.event("up", 2.3, False))
        gesture.event("down", 3, False)
        self.assertIsNone(gesture.event("up", 3.61, False))
        gesture.event("down", 4, True)
        self.assertIsNone(gesture.event("timer", 4.31, True))
        self.assertEqual(gesture.event("timer", 4.33, True), "toggle")
        gesture.event("interrupt", 4.5, True)
        self.assertEqual(gesture.event("up", 5, True), "release")
        self.assertIsNone(gesture.event("up", 6, True))

    def test_pause_and_tail(self):
        parts = Segments()
        parts.feed(np.full(83040, .1, dtype="float32"))
        parts.feed(np.zeros(2400, dtype="float32"))
        self.assertFalse(parts.split)
        parts.feed(np.zeros(160, dtype="float32"))
        self.assertTrue(parts.split)
        with wave.open(io.BytesIO(parts.pop())) as wav:
            # The next segment keeps a 50 ms lead-in from the pause.
            self.assertEqual(wav.getparams()[:4], (1, 2, 16000, 84800))
        parts.feed(np.zeros(1600, dtype="float32"))
        parts.finish(store.DEFAULTS)
        parts.feed(np.zeros(640, dtype="float32"))
        self.assertGreater(parts.remaining, 0)
        parts.feed(np.zeros(160, dtype="float32"))
        self.assertEqual(parts.remaining, 0)
        parts.finish({"silence_ms": 0, "tail_seconds": .2})
        parts.feed(np.zeros(1600, dtype="float32"))
        self.assertEqual(parts.remaining, 1600)

    def test_resample_and_close_on_cancel(self):
        take = Take(store.DEFAULTS | {"sound": False})
        rec = Recorder(take)
        stream = Mock(active=True)

        def fake_open(name, callback):
            for _ in range(10):
                callback(np.zeros((480, 1), dtype="float32"), 480, None, Mock(input_overflow=False))
            return stream, 48000
        with patch("capture._open", fake_open):
            rec.run(take.cancelled.set, self.fail)
        self.assertFalse(rec.active)
        stream.close.assert_called_once()

    def test_context_limit_and_join(self):
        self.assertEqual(join(["明天", " review ", "API.", "", "OK"]), "明天review API. OK")
        text = "a" * 800 + "b"
        ctx = dict(style="developer", before=text, app=text, title=text, ocr=text, unknown=text)
        self.assertEqual(limited(ctx, store.DEFAULTS, False),
                         dict(style="developer", app=text[:60], title=text[:120], before=text[-480:]))
        self.assertEqual(limited(ctx, store.DEFAULTS | {"polish_level": "raw"}, False),
                         {"style": "general"})

    def test_review_at_0315_and_catchup(self):
        now = datetime(2026, 12, 12, 3, 14)
        self.assertFalse(review_due(now, now.timestamp()))
        self.assertTrue(review_due(now.replace(minute=15), now.timestamp()))
        self.assertTrue(review_due(now.replace(hour=21), now.timestamp()))


class Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test-controller", "-platform", "offscreen"])

    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.multiple(store, ROOT=root, SUPPORT=root))
        store.setup()
        store.write("config.json", store.DEFAULTS | {"provider": "off", "sound": False})
        self.enterContext(patch("backend.ASR.warm"))
        self.decode = self.enterContext(patch("backend.ASR.decode", return_value=("Good morning", 12)))
        self.copy = self.enterContext(patch("controller.copy_text", return_value=True))
        self.target = self.enterContext(patch("controller.Target.capture")).return_value
        self.target.context.return_value = {"style": "chat"}

        def deliver(text, cfg):
            self.target.inserted_at = time.monotonic()
            return "inserted"

        def audio(rec, ready, segment):
            ready()
            segment(b"1" * 32044)
            rec.stop.wait(2)
            return b"2" * 32044
        self.target.paste.side_effect = deliver
        self.capture_run = Recorder.run
        self.enterContext(patch("capture._open", side_effect=AssertionError("Unexpected device access")))
        self.enterContext(patch.object(Recorder, "run", audio))
        self.controller = Controller(self.app, desktop=False)
        self.addCleanup(self.controller.close)
        self.wait(lambda: self.controller.ready and self.controller.last_health)

    def wait(self, condition):
        until = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), until, self.controller.phase)
            self.app.processEvents()
            time.sleep(.005)

    def history(self):
        with store.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM history")]

    def start_stream(self, device="cuda"):
        # Exercise Recorder and the real segmented capture path. Only the device
        # callback and ASR worker are synthetic. A resolved target avoids races
        # between UI Automation and the first, artificially fast ASR result.
        self.stream = None

        def fake_open(name, callback):
            self.stream = callback
            return Mock(active=True), 16000

        self.enterContext(patch("capture._open", fake_open))
        self.enterContext(patch.object(Recorder, "run", self.capture_run))
        c = self.controller
        self.preview = self.enterContext(patch.object(c.pill, "preview", wraps=c.pill.preview))
        c.cfg["tail_seconds"] = 0
        c.asr.device = device
        c.start()
        self.wait(lambda: self.stream and c.take.target.done())
        return c

    def feed(self, ms, level=.1):
        samples = np.full((16 * ms, 1), level, dtype="float32")
        self.stream(samples, len(samples), None, Mock(input_overflow=False))

    def blocked_preview(self):
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def decode(wav, abort, *, draft=False):
            if draft:
                started.set()
                # Simulate a worker which replies even after interruption.
                release.wait(5)
                return "obsolete", 300
            return "final", 9

        self.decode.side_effect = decode
        self.feed(1500)
        self.wait(started.is_set)
        return self.controller.draft_abort, release

    def test_preview_is_cumulative_without_delivery_or_persistence(self):
        c = self.start_stream()
        self.decode.side_effect = [("guess", 80), ("Good", 8), ("moon", 90), ("morning", 12)]
        self.feed(1500)
        self.wait(lambda: c.pill.draft.text() == "guess")
        self.assertTrue(c.pill.draft.isVisible())
        self.assertFalse(c.take.wavs or c.take.results)
        self.feed(1000)
        self.feed(250, 0)
        self.wait(lambda: c.pill.draft.text() == "Good")
        self.feed(1500)
        self.wait(lambda: c.pill.draft.text() == "Good moon")
        self.assertEqual(c.phase, "recording")
        self.assertEqual(len(c.take.wavs), 1)
        self.assertFalse(self.history() or Take.saved())
        self.target.context.assert_not_called()
        self.target.paste.assert_not_called()
        self.copy.assert_not_called()
        c.action("toggle")
        self.assertTrue(c.pill.draft.isHidden())
        self.wait(lambda: c.phase == "idle")
        row, = self.history()
        self.assertEqual((row["raw"], row["asr_ms"], row["audio_ms"]), ("Good morning", 20, 4250))
        self.assertEqual(self.target.paste.call_count, 1)
        self.assertEqual(self.target.paste.call_args.args[0], "Good morning")
        self.assertEqual([call.kwargs.get("draft", False) for call in self.decode.call_args_list],
                         [True, False, True, False])

    def test_cpu_previews_only_completed_segments(self):
        c = self.start_stream(device="cpu")
        self.assertFalse(c.recorder.live)
        self.feed(2500)
        self.feed(250, 0)
        self.wait(lambda: c.pill.draft.text() == "Good morning")
        self.assertEqual(self.decode.call_count, 1)
        self.assertFalse(self.decode.call_args.kwargs.get("draft"))
        self.assertFalse(self.history())
        self.target.paste.assert_not_called()
        c.cancel()

    def test_stop_preempts_preview_and_ignores_late_reply(self):
        c = self.start_stream()
        abort, release = self.blocked_preview()
        c.action("toggle")
        self.assertTrue(abort.is_set())
        self.assertFalse(c.take.cancelled.is_set())
        release.set()
        self.wait(lambda: c.phase == "idle")
        self.preview.assert_not_called()
        row, = self.history()
        self.assertEqual((row["raw"], row["asr_ms"]), ("final", 9))

    def test_pause_preempts_preview_and_displays_only_recognized_segment(self):
        c = self.start_stream()
        abort, release = self.blocked_preview()
        self.feed(1000)
        self.feed(250, 0)
        self.wait(lambda: c.take.results)
        self.assertTrue(abort.is_set())
        release.set()
        self.wait(lambda: c.pill.draft.text() == "final")
        self.preview.assert_called_once_with("final")
        self.assertFalse(self.history())
        c.cancel()
        self.assertEqual(c.pill.draft.text(), "")

    def test_cancelled_preview_cannot_appear_in_next_take(self):
        c = self.start_stream()
        abort, release = self.blocked_preview()
        c.action("escape")
        self.assertTrue(abort.is_set())
        self.stream = None
        c.start()
        self.wait(lambda: self.stream and c.take.target.done())
        release.set()
        c.recognition.submit(lambda: None).result(timeout=3)
        self.app.processEvents()
        self.assertEqual(c.phase, "recording")
        self.preview.assert_not_called()
        self.assertFalse(self.history() or Take.saved())
        c.cancel()

    def test_disable_preview_keeps_background_segments(self):
        self.controller.cfg["live_preview"] = False
        c = self.start_stream()
        self.assertFalse(c.recorder.live)
        self.feed(2500)
        self.feed(250, 0)
        self.wait(lambda: c.take.results and c.take.results[0].done())
        self.app.processEvents()
        self.preview.assert_not_called()
        self.assertEqual(self.decode.call_count, 1)
        c.cancel()

    def test_missing_initial_field_hides_both_drafts_and_segments(self):
        self.target.field = None
        c = self.start_stream()
        self.feed(1500)
        self.wait(lambda: self.decode.called and c.draft_abort is None)
        self.feed(1000)
        self.feed(250, 0)
        self.wait(lambda: c.take.results and c.take.results[0].done())
        c.recognition.submit(lambda: None).result(timeout=3)
        self.app.processEvents()
        self.preview.assert_not_called()
        self.assertFalse(c.pill.draft.isVisible())
        self.assertFalse(self.history())
        self.target.paste.assert_not_called()
        c.cancel()

    def test_shortcut_hook_passes_through_chords_and_filters_repeats(self):
        # Feed simulated structures directly to the callback. Nothing is installed.
        c = self.controller
        h = c.keys
        def send(key, flags=0):
            event = (ctypes.c_uint32 * 5)(key, 0, flags, 0, 0)
            return h._keyboard(0, 0, ctypes.addressof(event))
        with patch("hotkeys._user.CallNextHookEx", return_value=0), patch("hotkeys._down", return_value=False):
            self.assertEqual(send(vk.VK_RCONTROL), 0)
            self.assertEqual(send(ord("C")), 0)
            self.assertEqual(send(vk.VK_RCONTROL, 0x80), 0)
            self.assertIsNone(c.take)
            h.configure(c.cfg | {"trigger_key": "f8"})
            self.assertEqual(send(vk.VK_F8, 0x10), 0)
            self.assertEqual(send(vk.VK_F8), 1)
            self.assertEqual(send(vk.VK_F8), 1)
            self.assertEqual(send(vk.VK_F8, 0x80), 1)
            self.assertEqual(c.phase, "recording")
            self.assertEqual(send(vk.VK_ESCAPE), 1)
            self.assertEqual(send(vk.VK_ESCAPE, 0x80), 1)
            self.assertIsNone(c.take)

    def test_two_segments_finish_once_observe_and_repasting(self):
        c = self.controller
        self.decode.side_effect = [("Good", 8), ("morning", 12)]
        c.action("toggle")
        c.action("toggle")
        self.wait(lambda: c.phase == "idle")
        self.wait(lambda: self.history()[0]["ax_confirmed"] == 1)
        self.assertEqual(self.target.paste.call_count, 1)
        row, = self.history()
        self.assertEqual((row["raw"], row["asr_ms"], row["audio_ms"]), ("Good morning", 20, 2000))
        self.target.observe.return_value = "Good evening"
        c.before_return()
        self.wait(lambda: self.history()[0]["final"] == "Good evening")
        self.assertIsNone(c.watch)
        c.populate()
        c.action("repaste")
        self.wait(lambda: c.phase == "idle")
        self.assertEqual(self.target.paste.call_count, 2)
        self.assertEqual(len(self.history()), 1)

    def test_cancel_during_inference_discards_late_result(self):
        c = self.controller
        gate = threading.Event()
        self.decode.side_effect = lambda wav, abort: (gate.wait(2) and "Stale", 12)
        c.start()
        c.stop()
        self.wait(lambda: c.phase == "recognizing")
        c.action("escape")
        gate.set()
        c.recognition.submit(lambda: None).result()
        self.app.processEvents()
        self.assertEqual(c.phase, "idle")
        self.assertFalse(self.history())
        self.target.paste.assert_not_called()

    def test_failed_asr_preserves_audio_and_recovers_to_clipboard(self):
        c = self.controller
        self.decode.side_effect = OSError()
        c.start(True)
        c.stop()
        self.wait(lambda: c.phase == "idle")
        directory, = Take.saved()
        self.assertTrue((directory / "translate").exists())
        self.assertEqual(len(list(directory.glob("*.wav"))), 2)
        self.decode.side_effect = [("Hello", 1), ("world", 2)]
        c.recover()
        self.wait(lambda: c.phase == "idle")
        self.copy.assert_called_once_with("Hello world")
        self.assertFalse(Take.saved())
        self.target.paste.assert_not_called()
        self.assertEqual(self.history()[0]["mode"], "translate")
