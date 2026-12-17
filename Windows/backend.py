"""Windows owns one private ASR process. Reuse the service's finish contract in-process."""
import asyncio
import multiprocessing
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import storage as store


def _recognize(pipe, device, interrupt):
    try:
        if device == "cuda":
            import cuda_asr
            model = cuda_asr.load(interrupt)
        else:
            import recognizer
            model = recognizer.load()
        import server
        server.model = model
        pipe.send(device)
        while True:
            wav = pipe.recv_bytes(128 * 1024 * 1024)
            if not wav:
                break
            pipe.send(server.decode(wav))
    except (EOFError, BrokenPipeError):
        pass
    except Exception:
        # Never pass a native error containing model input to the UI or logs.
        pipe.send(None)
    finally:
        pipe.close()


class ASR:
    """Only the serial audio executor calls this class, including shutdown."""
    def __init__(self):
        self.process = None
        self.pipe = None
        self.closing = threading.Event()
        self.device = None
        self.cuda_enabled = (store.ROOT / "cuda.enabled").is_file()
        self.fallback = False
        self.interrupt = None

    def stop(self):
        self.device = None
        if self.pipe:
            self.pipe.close()
            self.pipe = None
        if self.process:
            self.process.join(.25)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join()
            self.process.close()
            self.process = None

    def _reply(self, timeout, cancelled=None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self.closing.is_set():
            if cancelled and cancelled.is_set():
                if self.device != "cuda":
                    break
                # Stop at the next generated token, then drain the reply so
                # the resident model can immediately handle the final audio.
                self.interrupt.value = 1
                deadline = min(deadline, time.monotonic() + 2)
            if self.pipe.poll(.015 if self.device == "cuda" else .1):
                result = self.pipe.recv()
                if result is not None:
                    return result
                break
        raise RuntimeError("ASR unavailable")

    def warm(self):
        if self.process and self.process.is_alive():
            return
        if self.device == "cuda":
            self.fallback = True  # unexpected native exit between requests
        self.stop()
        if self.cuda_enabled and not self.fallback:
            try:
                self._start("cuda")
                return
            except Exception:
                if self.closing.is_set():
                    raise
                self.fallback = True
        self._start("cpu")

    def _start(self, device):
        ctx = multiprocessing.get_context("spawn")
        self.interrupt = ctx.RawValue("b", 0) if device == "cuda" else None
        self.pipe, child = ctx.Pipe()
        process = ctx.Process(target=_recognize, args=(child, device, self.interrupt), daemon=True)
        try:
            process.start()
            self.process = process
            child.close()
            self.device = self._reply(120)
        except Exception:
            self.stop()
            raise
        finally:
            if not child.closed:
                child.close()

    def decode(self, wav, cancelled, *, draft=False):
        start = time.monotonic()
        for attempt in range(2):
            if self.closing.is_set() or cancelled.is_set() or len(wav) <= 44:
                return "", 0
            if draft and (attempt or self.device != "cuda" or not self.process.is_alive()):
                return "", 0
            try:
                self.warm()
                if self.closing.is_set() or cancelled.is_set():
                    return "", 0
                if self.interrupt is not None:
                    self.interrupt.value = 0
                self.pipe.send_bytes(wav)
                text = self._reply(min(600, 30 + len(wav) / 8000), cancelled)
                if cancelled.is_set():
                    return "", 0
                return text, elapsed(start)
            except Exception:
                if self.device == "cuda":
                    self.fallback = True
                self.stop()
                if attempt:
                    raise


def elapsed(start):
    return max(0, round((time.monotonic() - start) * 1000))


def join(parts):
    text = ""
    for item in parts:
        item = item.strip()
        if not item:
            continue
        if re.search(r"[A-Za-z0-9.,!?;:)]$", text) and re.match("[A-Za-z0-9]", item):
            text += " "
        text += item
    return text


def limited(context, config, translate):
    """Match the shared Swift FinishRequest boundaries."""
    if config["polish_level"] == "raw" and not translate:
        return {"style": "general"}
    style = context.get("style") if config["app_style"] else None
    data = {"style": style if style in ("chat", "developer", "email") else "general"}
    for key, size in (("app", 60), ("title", 120), ("before", -480), ("ocr", -1200)):
        if key in context and (key != "ocr" or config.get("chat_ocr")):
            value = context[key]
            data[key] = value[:size] if size > 0 else value[size:]
    return data


@dataclass
class Take:
    cfg: dict
    id: UUID = field(default_factory=uuid4)
    translate: bool = False
    stopped: float = 0
    wavs: list = field(default_factory=list)
    results: list = field(default_factory=list)
    cancelled: threading.Event = field(default_factory=threading.Event)
    recovery: Path | None = None
    target: object = None
    finish_job: object = None

    def preserve(self):
        if self.recovery:
            return
        root = store.ROOT / "pending"
        staging = root / ("." + str(self.id))
        staging.mkdir(parents=True)
        try:
            for index, wav in enumerate(self.wavs):
                (staging / f"{index:08}.wav").write_bytes(wav)
            if self.translate:
                (staging / "translate").touch()
            self.recovery = staging.rename(root / str(self.id))
        except OSError:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    @staticmethod
    def saved():
        return sorted(path for path in (store.ROOT / "pending").glob("*")
                      if path.is_dir() and not path.is_junction() and not path.is_symlink()
                      and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", path.name))

    @classmethod
    def recover(cls, cfg, directory):
        take = cls(cfg, id=UUID(directory.name), recovery=directory)
        take.translate = (directory / "translate").is_file()
        take.wavs = [f.read_bytes() for f in sorted(directory.glob("????????.wav"))]
        if not take.wavs:
            raise OSError("No audio")
        return take


class Backend:
    """Keep cloud I/O, SQLite and the local text worker on one asyncio loop."""
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    async def refresh(self):
        import server
        worker = server.rewriter
        worker.python = worker.root / "venv/Scripts/python.exe"
        worker.script = Path(__file__).with_name("text_model.py")
        worker.cwd = worker.root
        return await server.health()

    async def finish(self, take, raw, context, cost):
        import server
        body = server.Utterance(
            id=take.id, mode="translate" if take.translate else "dictate", raw=raw,
            context=limited(context, take.cfg, take.translate), asr_ms=cost,
            elapsed_ms=elapsed(take.stopped),
            audio_ms=sum(max(0, len(wav) - 44) for wav in take.wavs) // 32)
        return await server.finish(body)

    async def delivered(self, uid, ms):
        import server
        return await server.delivered(server.Delivery(id=uid, total_ms=ms))

    async def edit(self, uid, final):
        import server
        return await server.edit(server.Edit(id=uid, final=final))

    async def shutdown(self):
        import server
        await server.rewriter.stop()
        await server.language.close()

    def close(self):
        try:
            self.submit(self.shutdown()).result(5)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join()
            self.loop.close()
