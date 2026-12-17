"""On-demand input, 10 ms RMS windows and ordered in-memory WAV segments."""
import io
import math
import queue
import threading
import time
import wave
from contextlib import contextmanager, suppress

import numpy as np
import sounddevice as sd
import soxr


def _inputs():
    # WASAPI shared mode exposes full endpoint names, including non-ASCII names.
    host = next(h for h in sd.query_hostapis() if h["name"] == "Windows WASAPI")
    return [sd.query_devices(i) for i in host["devices"] if sd.query_devices(i)["max_input_channels"]]


def microphones():
    try:
        return list(dict.fromkeys(d["name"] for d in _inputs()))
    except (sd.PortAudioError, StopIteration, ValueError):
        return []


def cue(volume, start=True):
    """Short, enveloped two-note sound. A missing speaker must never block input."""
    with suppress(sd.PortAudioError, ValueError, OSError):
        rate = int(sd.query_devices(kind="output")["default_samplerate"])
        t = np.arange(round(.07 * rate), dtype=np.float32) / rate
        notes = [np.sin(2 * np.pi * f * t) * np.sin(np.pi * t / .07) ** 2 for f in (660, 880)]
        sd.play(np.concatenate(notes if start else notes[::-1]) * (.2 * volume), rate)


@contextmanager
def _mute():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    endpoint = None
    comtypes.CoInitialize()
    try:
        with suppress(Exception):
            device = AudioUtilities.GetSpeakers().EndpointVolume
            if not device.GetMute():
                device.SetMute(1, None)
                endpoint = device
        yield
    finally:
        if endpoint is not None:
            with suppress(Exception):
                if endpoint.GetMute():
                    endpoint.SetMute(0, None)
        comtypes.CoUninitialize()


class Segments:
    def __init__(self):
        self.pcm = bytearray()
        self.quiet = self.level = 0
        self.voiced = False
        self.remaining = None
        self.partial = np.empty(0, dtype=np.float32)

    def finish(self, config):
        self.quiet = 0
        self.silence = min(1000, max(0, config["silence_ms"])) * 16
        self.remaining = int(min(3, max(0, config["tail_seconds"])) * 16000)

    def feed(self, samples):
        samples = np.clip(np.nan_to_num(samples), -1, 1)
        if self.remaining is not None:
            samples = samples[:self.remaining]
            self.remaining -= len(samples)
        self.pcm.extend((samples * 32767).astype("<i2").tobytes())
        joined = np.concatenate((self.partial, samples))
        end = len(joined) // 160 * 160
        self.partial = joined[end:].copy()
        for frame in joined[:end].reshape(-1, 160):
            rms = math.sqrt(float(frame @ frame) / 160)
            self.level = min(1., max(0., (20 * math.log10(max(rms, .00001)) + 55) / 45))
            if rms < .005:
                self.quiet += 160
                if self.remaining is not None and self.silence and self.quiet >= self.silence:
                    self.remaining = 0
            else:
                self.quiet = 0
                self.voiced = True

    @property
    def split(self):
        return self.remaining is None and self.voiced and len(self.pcm) >= 176000 and self.quiet >= 5600

    def pop(self):
        out = io.BytesIO()
        with wave.open(out, "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            stream.writeframes(self.pcm)
        self.__init__()
        return out.getvalue()


def _open(name, callback):
    try:
        inputs = _inputs()
    except (sd.PortAudioError, StopIteration):
        inputs = []
    devices = [d for d in inputs if d["name"] == name]
    # Let PortAudio try the default input if a previously chosen device disappeared.
    for selected in [*devices, None]:
        d = selected if selected is not None else sd.query_devices(kind="input")
        rate = int(d["default_samplerate"])
        try:
            stream = sd.InputStream(device=d["index"], samplerate=rate, channels=1,
                                    blocksize=rate // 100, dtype="float32", callback=callback)
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            return stream, rate
        except sd.PortAudioError:
            continue
    raise OSError("Microphone unavailable")


class Recorder:
    """One recorder per take. Run on a serial worker so streams never overlap."""
    def __init__(self, take):
        self.take = take
        self.stop = threading.Event()
        self.active = False
        self.level = 0.

    def run(self, ready, segment):
        cfg = self.take.cfg
        cancelled = self.take.cancelled
        frames = queue.Queue(maxsize=200)
        overflow = threading.Event()

        def audio(data, count, timing, status):
            try:
                if status.input_overflow:
                    overflow.set()
                frames.put_nowait(data[:, 0].copy())
            except queue.Full:
                overflow.set()

        if cancelled.is_set():
            return
        stream, rate = _open(cfg.get("microphone", ""), audio)
        self.active = True
        parts = Segments()
        mute = None
        first = None
        try:
            converter = soxr.ResampleStream(rate, 16000, 1, quality="LQ")
            while not cancelled.is_set():
                now = time.monotonic()
                if overflow.is_set() or not stream.active:
                    raise OSError("Input interrupted")
                if self.stop.is_set() and parts.remaining is None:
                    parts.finish(cfg)
                    deadline = self.take.stopped + cfg["tail_seconds"]
                if parts.remaining == 0 or (parts.remaining is not None and now >= deadline):
                    break
                data = frames.get(timeout=2)
                if cancelled.is_set():
                    return
                if first is None:
                    first = now
                    ready()
                    if cfg["sound"] and not self.stop.is_set():
                        cue(cfg["sound_volume"])
                if cfg["mute"] and mute is None and (not cfg["sound"] or now - first > .2):
                    context = _mute()
                    context.__enter__()
                    mute = context
                parts.feed(converter.resample_chunk(data))
                self.level = parts.level
                if parts.split:
                    segment(parts.pop())
            # Flush the resampler's delayed audio, including with a zero tail.
            parts.remaining = None
            parts.feed(converter.resample_chunk(np.empty(0, dtype=np.float32), last=True))
        finally:
            self.active = False
            if mute:
                mute.__exit__(None, None, None)
            stream.close()
        if not cancelled.is_set():
            if first is not None and cfg["sound"]:
                cue(cfg["sound_volume"], start=False)
            return parts.pop()
