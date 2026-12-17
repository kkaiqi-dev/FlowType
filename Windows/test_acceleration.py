"""Offline accelerator selection and cancellation. No real device or dependencies."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import backend
import cuda_asr


class Acceleration(unittest.TestCase):
    def setUp(self):
        with patch("backend.Path.is_file", return_value=False):
            self.asr = backend.ASR()

    def test_cpu_install_never_probes_cuda(self):
        with patch.object(self.asr, "_start") as start:
            self.asr.warm()
            start.assert_called_once_with("cpu")

    def test_cuda_load_error_disables_it_for_session(self):
        self.asr.cuda_enabled = True
        with patch.object(self.asr, "_start", side_effect=[OSError(), None, None]) as start:
            self.asr.warm()
            self.asr.warm()
            self.assertTrue(self.asr.fallback)
            self.assertEqual(start.call_args_list, [call("cuda"), call("cpu"), call("cpu")])

    def test_cuda_native_failure_replays_same_segment_on_cpu(self):
        def start(device):
            self.asr.device = device
            self.asr.process = Mock()
            self.asr.pipe = Mock()
            self.asr.pipe.recv.return_value = "hello"

        self.asr.cuda_enabled = True
        start("cuda")
        gpu = self.asr.pipe
        gpu.recv.side_effect = EOFError()
        wav = b"w" * 100
        with patch.object(self.asr, "_start", side_effect=start):
            result = self.asr.decode(wav, threading.Event())
        self.assertEqual(result[0], "hello")
        self.assertEqual(self.asr.device, "cpu")
        self.assertTrue(self.asr.fallback)
        for pipe in gpu, self.asr.pipe:
            pipe.send_bytes.assert_called_once_with(wav)

    def test_interrupt_drains_cancelled_segment_and_reuses_gpu(self):
        asr = self.asr
        asr.device = "cuda"
        asr.process = Mock()
        asr.interrupt = SimpleNamespace(value=0)
        asr.pipe = Mock()
        asr.pipe.recv.side_effect = ["abandoned", "next"]
        abort = threading.Event()
        asr.pipe.send_bytes.side_effect = lambda wav: abort.set()
        self.assertEqual(asr.decode(b"w" * 100, abort), ("", 0))
        self.assertTrue(asr.interrupt.value)
        self.assertEqual(asr.decode(b"x" * 100, threading.Event())[0], "next")
        self.assertFalse(asr.interrupt.value)
        asr.process.terminate.assert_not_called()

    def test_empty_final_marker_does_not_load_or_send_to_model(self):
        with patch.object(self.asr, "_start") as start:
            self.assertEqual(self.asr.decode(b"w" * 44, threading.Event()), ("", 0))
            start.assert_not_called()

    def test_offline_startup_verifies_only_pinned_files(self):
        with patch("cuda_asr.ensure_file") as check:
            root = cuda_asr.verify()
            for filename, digest in cuda_asr.FILES.items():
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
                check.assert_any_call(root / filename, digest,
                                      f"{cuda_asr.REPO}/resolve/{cuda_asr.REVISION}/{filename}", False)
            self.assertEqual(check.call_count, len(cuda_asr.FILES))

    def test_graph_resets_each_phrase_and_stops_before_special_tokens(self):
        graph = cuda_asr.GreedyGraph.__new__(cuda_asr.GreedyGraph)
        graph.cache = Mock()
        graph.token = Mock()
        graph.eos = [99, 100]
        graph.token.item.side_effect = [8, 3, 99, 2, 100]
        graph.next_token = Mock()
        graph.graph = Mock()
        self.assertEqual(graph.decode({}, 25, None), [8, 3])
        self.assertEqual(graph.decode({}, 25, None), [2])
        self.assertEqual(graph.cache.reset.call_count, 2)
        self.assertEqual(graph.graph.replay.call_count, 3)
        self.assertEqual(graph.decode({}, 25, lambda: True), [])
        self.assertEqual(graph.graph.replay.call_count, 3)
