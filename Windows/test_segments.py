"""Synthetic 16 kHz audio and fake input streams. Never open devices."""
import io
import threading
import time
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import soxr

from capture import Recorder, Segments, quiet_tail


def tone(ms, level=.08):
    t = np.arange(16 * ms) / 16000
    return (level * np.sin(2 * np.pi * 300 * t)).astype("float32")


def silence(ms):
    return np.zeros(ms * 16, dtype="float32")


def pcm(wav):
    with wave.open(io.BytesIO(wav)) as reader:
        assert reader.getparams()[:3] == (1, 2, 16000)
        return reader.readframes(reader.getnframes())


class Pauses(unittest.TestCase):
    def test_wait_for_a_pause_before_the_recognizer_limit(self):
        for duration, pause in ((2400, 220), (5000, 160), (9000, 120), (11000, 120)):
            with self.subTest(duration=duration):
                parts = Segments()
                parts.feed(tone(duration))
                parts.feed(silence(pause - 10))
                self.assertFalse(parts.split)
                parts.feed(silence(10))
                self.assertTrue(parts.split)
                self.assertEqual(len(pcm(parts.pop())), (duration + pause - 50) * 32)
                self.assertTrue(quiet_tail(parts.pop()))

    def test_unbroken_speech_cuts_at_energy_minima_and_retains_suffix(self):
        samples = tone(24000)
        # 100 ms dips are too short to trigger a natural split by themselves.
        for at in (10100, 20250):
            samples[at * 16:(at + 100) * 16] *= .1
        parts = Segments()
        parts.feed(samples)
        chunks = []
        while parts.split:
            chunks.append(pcm(parts.pop()))
        chunks.append(pcm(parts.pop()))
        self.assertEqual([len(chunk) // 32 for chunk in chunks], [10150, 10150, 3700])
        self.assertEqual(b"".join(chunks), (samples * 32767).astype("<i2").tobytes())

    def test_no_cut_on_startup_or_between_syllables(self):
        parts = Segments()
        parts.feed(np.concatenate([silence(3000), tone(140), silence(2500)]))
        self.assertFalse(parts.split)
        parts = Segments()
        parts.feed(np.tile(np.concatenate([tone(300), silence(90)]), 25))
        self.assertFalse(parts.split)
        parts.feed(silence(30))
        self.assertTrue(parts.split)

    def test_adapts_to_louder_background_and_then_a_quiet_speaker(self):
        parts = Segments()
        noise = np.random.default_rng(42).normal(0, .008, 16 * 230).astype("float32")
        parts.feed(np.concatenate([tone(2700, .1), noise]))
        self.assertTrue(parts.split)
        parts.pop()
        parts.feed(tone(2700, .008))
        self.assertFalse(parts.split)
        parts.feed(silence(220))
        self.assertTrue(parts.split)

    def test_boundaries_do_not_depend_on_resampler_block_size(self):
        samples = np.concatenate([tone(2700), silence(230), tone(2810), silence(270), tone(230)])
        expected = (samples * 32767).astype("<i2").tobytes()
        for block in (137, 328, 1024, len(samples)):
            with self.subTest(block=block):
                parts = Segments()
                wavs = []
                for start in range(0, len(samples), block):
                    parts.feed(samples[start:start + block])
                    while parts.split:
                        wavs.append(parts.pop())
                wavs.append(parts.pop())
                self.assertEqual(len(wavs), 3)
                self.assertEqual(len(pcm(wavs[0])), 2870 * 32)
                self.assertEqual(len(pcm(wavs[1])), 3040 * 32)
                self.assertEqual(b"".join(map(pcm, wavs)), expected)
                self.assertFalse(quiet_tail(wavs[-1]))

    def test_skip_noise_after_cut_but_preserve_a_short_quiet_word(self):
        soft = Segments()
        soft.feed(tone(500, .006))
        self.assertFalse(quiet_tail(soft.pop()))
        rng = np.random.default_rng(47)
        for word, skip in ((silence(500), True), (tone(10), True), (tone(90, .004), False)):
            parts = Segments()
            parts.feed(tone(2700))
            samples = np.concatenate([silence(240), word, silence(100)])
            parts.feed(samples + rng.normal(0, .0008, samples.size).astype("float32"))
            self.assertTrue(parts.split)
            parts.pop()
            tail = parts.pop()
            self.assertEqual(quiet_tail(tail), skip)
            self.assertEqual(len(pcm(tail)), (len(samples) - 170 * 16) * 2)

    def test_tail_ignores_pre_stop_silence_and_truncates_oversized_block(self):
        parts = Segments()
        parts.feed(silence(109))
        parts.finish({"silence_ms": 50, "tail_seconds": .2})
        parts.feed(silence(49))
        self.assertGreater(parts.remaining, 0)
        parts.feed(silence(60))
        self.assertEqual(parts.remaining, 0)
        self.assertEqual(len(pcm(parts.pop())), (109 + 50) * 32)


class Drafts(unittest.TestCase):
    def run_capture(self, live):
        cfg = {"sound": False, "mute": False, "silence_ms": 0, "tail_seconds": 0}
        take = SimpleNamespace(cfg=cfg, cancelled=threading.Event())
        rec = Recorder(take)
        self.assertIsNone(rec.draft)
        self.assertFalse(rec.live)
        rec.live = live
        previews, committed = [], []
        samples = [tone(1390), tone(10), tone(1590), tone(10), silence(220), tone(1400)]

        class Stream:
            @property
            def active(self):
                previews.append(rec.draft)
                if len(previews) > len(samples):
                    take.stopped = time.monotonic()
                    rec.stop.set()
                return True

            def close(self):
                pass

        def fake_open(name, callback):
            for block in samples:
                callback(block[:, None], len(block), None, SimpleNamespace(input_overflow=False))
            return Stream(), 16000

        with patch("capture._open", fake_open):
            last = rec.run(lambda: None, committed.append)
        self.assertIsNone(rec.draft)
        self.assertEqual(len(committed), 1)
        self.assertEqual(pcm(committed[0]) + pcm(last), (np.concatenate(samples) * 32767).astype("<i2").tobytes())
        return previews, last

    def test_opt_in_and_replace_only_the_uncommitted_audio(self):
        with patch("capture.Segments.draft", side_effect=AssertionError):
            self.assertFalse(any(self.run_capture(False)[0]))
        previews, last = self.run_capture(True)
        self.assertEqual(previews[:2], [None, None])
        self.assertIs(previews[2], previews[3])
        self.assertEqual(previews[2][0], 0)
        self.assertEqual(len(pcm(previews[2][1])), 1400 * 32)
        self.assertEqual(len(pcm(previews[4][1])), 3000 * 32)
        self.assertIsNone(previews[5])
        self.assertEqual(previews[6], (1, last))

    def test_no_draft_for_silence_or_oversized_input(self):
        for samples in (silence(1800), tone(1600, .006), np.concatenate([silence(11000), tone(1400)])):
            parts = Segments()
            parts.feed(samples)
            self.assertIsNone(parts.draft())


class StopTiming(unittest.TestCase):
    def capture(self, rate, tail, sound=False):
        cfg = {"sound": sound, "sound_volume": .1, "mute": False, "silence_ms": 0, "tail_seconds": tail}
        take = SimpleNamespace(cfg=cfg, cancelled=threading.Event())
        rec = Recorder(take)
        stream = Mock(active=True)
        clock = Mock()
        status = SimpleNamespace(input_overflow=False)
        # A non-round number of input blocks leaves data in the resampler.
        n = rate // 100
        samples = np.sin(2 * np.pi * 300 * np.arange(n * 97) / rate).astype("float32") * .08

        def fake_open(name, callback):
            clock.monotonic.return_value = 1.
            for block in samples.reshape(-1, n, 1):
                callback(block, n, None, status)
            take.stopped = 1.001
            rec.stop.set()
            clock.monotonic.return_value = 1.01
            for _ in range(20):
                callback(np.zeros((n, 1), dtype="float32"), n, None, status)
            return stream, rate

        with patch("capture._open", fake_open), patch("capture.time", clock):
            result = rec.run(lambda: None, self.fail)
        stream.close.assert_called_once()
        self.assertFalse(rec.active)
        return samples, pcm(result)

    def test_zero_tail_drains_all_pre_stop_input(self):
        for rate in (44100, 48000):
            with self.subTest(rate=rate):
                samples, data = self.capture(rate, 0)
                converter = soxr.ResampleStream(rate, 16000, 1, quality="LQ")
                output = converter.resample_chunk(samples, last=True)
                self.assertEqual(data, (output * 32767).astype("<i2").tobytes())

    def test_resampler_delay_does_not_consume_tail_budget(self):
        for rate in (44100, 48000):
            _, data = self.capture(rate, .05)
            self.assertEqual(len(data), (970 + 50) * 32)

    def test_slow_output_device_does_not_delay_final_segment(self):
        release = threading.Event()
        started = threading.Event()
        finished = threading.Event()

        def play(volume, start):
            started.set()
            release.wait(2)
            finished.set()

        with patch("capture._play", side_effect=play) as output:
            try:
                self.capture(48000, 0, sound=True)
                self.assertTrue(started.wait(1))
                self.assertFalse(finished.is_set())
                output.assert_called_once_with(.1, False)
            finally:
                release.set()
