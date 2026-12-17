"""On-demand input, 10 ms RMS windows and ordered in-memory WAV segments."""
import io
import math
import queue
import threading
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress

import numpy as np
import sounddevice as sd
import soxr


_tones = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tones")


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
    # sd.play returns before playback finishes, but opening the output device
    # can still stall input processing or the hand-off of the last ASR segment.
    _tones.submit(_play, volume, start)


def _play(volume, start):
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


def _wav(pcm):
    out = io.BytesIO()
    with wave.open(out, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        stream.writeframes(pcm)
    return out.getvalue()


class Segments:
    def __init__(self):
        self.pcm = bytearray()
        self.quiet = self.level = 0
        self._age = self._voiced = 0
        self._envelope = 0.
        self._emitted = 0
        self._cuts = deque()
        self._recent = deque(maxlen=250)
        self._next_draft = 140
        self.remaining = None
        self.partial = np.empty(0, dtype=np.float32)

    def finish(self, config):
        self.quiet = 0
        # A partial pre-stop frame is already in pcm. Don't count it as tail.
        self.partial = np.empty(0, dtype=np.float32)
        self.silence = min(1000, max(0, config["silence_ms"])) * 16
        self.remaining = int(min(3, max(0, config["tail_seconds"])) * 16000)

    def _pause(self, rms):
        # Track the local speech level with a fast attack and slow release.
        # Cap the gate so a loud syllable cannot hide softer speech for long.
        rate = .30 if rms > self._envelope else .003
        self._envelope += rate * (rms - self._envelope)
        threshold = min(.018, max(.003, self._envelope * .22))
        self._recent.append((rms, rms >= threshold))
        if rms < threshold:
            self.quiet += 160
        else:
            self.quiet = 0
            self._voiced += 1
        if self._voiced:
            self._age += 1
        # Age and voiced duration are in 10 ms frames. Ignore mic startup,
        # short clicks and cues. Shorter breaths suffice as a phrase grows.
        pause = 12 if self._age >= 850 else 16 if self._age >= 500 else 22
        return self._age >= 240 and self._voiced >= 35 and self.quiet >= pause * 160

    def _long_phrase(self, position):
        # The recognizer will otherwise split this at 12 seconds. Look back
        # for the quietest 100 ms between 9 and 11 s, leaving at least 500 ms
        # for the next chunk even if the user stops immediately.
        energy, active = zip(*self._recent)
        scores = np.square(np.asarray(energy[:200]).reshape(-1, 10)).sum(axis=1)
        center = int(scores.argmin()) * 10 + 5
        self._age = len(energy) - center
        self._voiced = sum(active[center:])
        self._cuts.append(position - self._age * 160)
        self._next_draft = 140

    def feed(self, samples):
        samples = np.clip(np.nan_to_num(samples), -1, 1)
        if self.remaining is not None:
            samples = samples[:self.remaining]
            self.remaining -= len(samples)
        self.pcm.extend((samples * 32767).astype("<i2").tobytes())
        joined = np.concatenate((self.partial, samples))
        position = self._emitted + len(self.pcm) // 2 - len(joined)
        end = len(joined) // 160 * 160
        self.partial = joined[end:].copy()
        for frame in joined[:end].reshape(-1, 160):
            position += 160
            rms = math.sqrt(float(frame @ frame) / 160)
            self.level = min(1., max(0., (20 * math.log10(max(rms, .00001)) + 55) / 45))
            if self.remaining is not None:
                # The user's stop policy is independent of background cuts.
                self.quiet = self.quiet + 160 if rms < .005 else 0
                if self.silence and self.quiet >= self.silence:
                    self.remaining = 0
                    del self.pcm[(position - self._emitted) * 2:]
                    self.partial = np.empty(0, dtype=np.float32)
                    break
            elif self._pause(rms):
                # Retain 50 ms of this pause as the next segment's lead-in.
                # Cut at the detected boundary, never the end of an arbitrary
                # resampler block that may already contain the next word.
                self._cuts.append(position - 800)
                self._age = self._voiced = self.quiet = 0
                self._envelope = 0.
                self._next_draft = 140
            elif self._age >= 1150 and self._voiced >= 35:
                self._long_phrase(position)

    @property
    def split(self):
        return bool(self._cuts)

    @property
    def voiced(self):
        return bool(self._voiced)

    def draft(self):
        """A replaceable preview only. Never drain audio or commit a segment."""
        if (self._age < self._next_draft or self._voiced < 35 or self.quiet >= 1920
                or self.split or self.remaining is not None or len(self.pcm) > 12 * 32000):
            return None
        self._next_draft = self._age + 160
        wav = _wav(self.pcm)
        return None if quiet_tail(wav, preview=True) else wav

    def pop(self):
        if self._cuts:
            cut = self._cuts.popleft()
            count = (cut - self._emitted) * 2
            result = _wav(self.pcm[:count])
            del self.pcm[:count]
            self._emitted = cut
        else:
            result = _wav(self.pcm)
            self.__init__()
        return result


def quiet_tail(wav, *, preview=False):
    """Skip inference on a quiet follow-up WAV without altering saved PCM."""
    # Only inspect the fixed mono PCM16 header written by Segments.pop.
    if (len(wav) < 44 or len(wav) % 2 or wav[:4] != b"RIFF" or wav[36:40] != b"data"
            or int.from_bytes(wav[40:44], "little") != len(wav) - 44):
        return False
    frames = (len(wav) - 44) // 320
    if frames < 4:
        return True
    audio = np.frombuffer(wav, dtype="<i2", count=frames * 160, offset=44)
    blocks = audio.reshape(-1, 160)
    power = np.einsum("ij,ij->i", blocks, blocks, dtype=np.float64)
    rms = np.sqrt(power / 160) / 32768
    # Use the retained pause as a noise reference. Even brief or quiet words
    # should reach ASR. A single isolated impulse is usually a key-up click.
    # A forced long-speech cut might have no quiet lead-in. Err on the
    # side of recognizing soft, steady speech rather than treating it as noise.
    gate = min(.012 if preview else .003, max(.001, float(np.median(rms[:4])) * 1.4))
    return np.count_nonzero(rms >= gate) < 3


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
        self.live = False
        self.draft = None

    def run(self, ready, segment):
        cfg = self.take.cfg
        cancelled = self.take.cancelled
        frames = queue.Queue(maxsize=200)
        overflow = threading.Event()

        def audio(data, count, timing, status):
            try:
                if status.input_overflow:
                    overflow.set()
                frames.put_nowait((time.monotonic(), data[:, 0].copy()))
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
            pending = None
            emitted = 0

            def consume(samples):
                nonlocal pending, emitted
                if pending is not None:
                    # The converter may still be holding samples captured
                    # before key-up. They must not count against the tail.
                    n = min(pending, len(samples))
                    parts.feed(samples[:n])
                    samples = samples[n:]
                    pending -= n
                    if not pending:
                        parts.finish(cfg)
                        pending = None
                parts.feed(samples)
                self.level = parts.level
                while parts.split and not cancelled.is_set():
                    self.draft = None
                    segment(parts.pop())
                    emitted += 1
                if self.live and not self.stop.is_set() and not cancelled.is_set():
                    preview = parts.draft()
                    if preview:
                        self.draft = (emitted, preview)

            last_frame = time.monotonic()
            while not cancelled.is_set():
                now = time.monotonic()
                if overflow.is_set() or not stream.active:
                    raise OSError("Input interrupted")
                if parts.remaining == 0:
                    break
                # Even a zero tail must drain already queued input. Poll so
                # cancellation doesn't wait two seconds on a stalled device.
                timeout = .025
                if self.stop.is_set():
                    self.draft = None
                    timeout = min(timeout, max(0, self.take.stopped + cfg["tail_seconds"] - now))
                try:
                    captured, data = frames.get(timeout=timeout)
                except queue.Empty:
                    if self.stop.is_set() and time.monotonic() >= self.take.stopped + cfg["tail_seconds"]:
                        break
                    if now - last_frame > 2:
                        raise OSError("Input stalled")
                    continue
                last_frame = now
                if cancelled.is_set():
                    return
                if self.stop.is_set() and captured > self.take.stopped:
                    if captured > self.take.stopped + cfg["tail_seconds"]:
                        break
                    if parts.remaining is None and pending is None:
                        pending = round(converter.delay())
                if first is None:
                    first = now
                    ready()
                    if cfg["sound"] and not self.stop.is_set():
                        cue(cfg["sound_volume"])
                if cfg["mute"] and mute is None and (not cfg["sound"] or now - first > .2):
                    context = _mute()
                    context.__enter__()
                    mute = context
                consume(converter.resample_chunk(data))
            # Flush the resampler's delayed audio, including with a zero tail.
            if not cancelled.is_set():
                consume(converter.resample_chunk(np.empty(0, dtype=np.float32), last=True))
        finally:
            self.draft = None
            self.active = False
            if mute:
                mute.__exit__(None, None, None)
            stream.close()
        if not cancelled.is_set():
            if first is not None and cfg["sound"]:
                cue(cfg["sound_volume"], start=False)
            return parts.pop()
