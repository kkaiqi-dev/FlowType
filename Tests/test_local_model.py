"""No downloads, model imports, TCP listener, production preferences, or real speech."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
import local_model as local


class LocalModelTests(unittest.TestCase):
    def setUp(self):
        self.body = {"model": local.ALIAS, "messages": [
            {"role": "system", "content": "保持原语言。"},
            {"role": "user", "content": json.dumps({"raw": "嗯，明天开会。", "before": "not-a-prompt"})},
        ]}
        self.engine = Mock()
        self.engine.complete.return_value = ("明天开会。", "stop")

    def exchange(self, body, extra=b"", path=b"/v1/chat/completions", host="127.0.0.1:49362", declared=None):
        # Exercise the actual HTTP parser without binding a port or touching a live service.
        client, server = socket.socketpair()
        log = io.StringIO()
        with client, server, redirect_stderr(log), redirect_stdout(log):
            client.settimeout(1)
            client.sendall(b"POST " + path + b" HTTP/1.1\r\nHost: " + host.encode() +
                           b"\r\nContent-Type: application/json\r\nContent-Length: " +
                           str(declared if declared is not None else len(body)).encode() +
                           b"\r\n" + extra + b"\r\n" + body)
            client.shutdown(socket.SHUT_WR)
            local.LocalAPI(server, (local.HOST, 1024), SimpleNamespace(server_port=local.PORT, engine=self.engine))
            server.shutdown(socket.SHUT_WR)
            with client.makefile("rb") as stream:
                answer = stream.read()
        self.assertEqual(log.getvalue(), "")
        headers, payload = answer.split(b"\r\n\r\n", 1)
        self.assertNotIn(b"Access-Control-Allow", headers)
        self.assertNotIn(b"not-a-prompt", answer)
        return int(headers.split()[1]), json.loads(payload)

    def test_api(self):
        code, reply = self.exchange(json.dumps(self.body).encode())
        self.assertEqual(code, 200)
        self.assertEqual(reply["model"], local.ALIAS)
        self.assertEqual(reply["choices"][0]["message"]["content"], "明天开会。")
        self.assertNotIn("not-a-prompt", str(self.engine.complete.call_args))
        self.assertEqual(self.engine.complete.call_args.args[1], 256)

    def test_bad_requests(self):
        body = json.dumps(self.body).encode()
        for header in [b"Origin: null\r\n", b"Origin: https://example.invalid\r\n",
                       b"Referer: http://example.invalid\r\n", b"Sec-Fetch-Site: same-origin\r\n",
                       b"Host: example.invalid\r\n"]:
            self.assertEqual(self.exchange(body, header)[0], 403)
        self.assertEqual(self.exchange(body, host="example.invalid")[0], 403)
        self.assertEqual(self.exchange(body, b"Content-Length: 4\r\n")[0], 400)
        self.assertEqual(self.exchange(body, b"Transfer-Encoding: chunked\r\n")[0], 400)
        self.assertEqual(self.exchange(body, path=b"/other")[0], 404)
        self.assertEqual(self.exchange(b"", declared=65537)[0], 413)
        self.assertEqual(self.exchange(b"not-a-prompt")[0], 400)
        for override in [{"stream": True}, {"messages": []}, {"max_tokens": 0},
                         {"max_tokens": 513}, {"model": "other"}]:
            self.assertEqual(self.exchange(json.dumps(self.body | override).encode())[0], 400)
        self.engine.complete.assert_not_called()

    def test_local_fallback(self):
        for result in [("我可以帮你。", "stop"), ("明天", "length"), ('{"raw":"明天开会。"}', "stop")]:
            self.engine.complete.return_value = result
            choice = local.completion(self.engine, self.body)["choices"][0]
            self.assertNotEqual(choice["finish_reason"], "stop")
            self.assertEqual(choice["message"]["content"], "")
        self.engine.complete.side_effect = RuntimeError("not-a-prompt")
        self.assertEqual(self.exchange(json.dumps(self.body).encode())[0], 500)

    def test_conservative_edits(self):
        for raw, candidate in [
            ("不要提交", "提交"), ("下午 3:15 开会", "下午 315 开会"), ("用 SwiftUI", "用 Swift"),
            ("请看 PR 吗？", "请看 PR。"), ("那个按钮", "按钮"), ("不要提交", "好的"),
            ("Please don't merge the PR yet.", "Please don't merge the PR.")]:
            self.assertFalse(local.acceptable(raw, candidate, False))
        for _, raw, expected in local.CASES:
            self.assertTrue(local.acceptable(raw, expected[0], False), raw)
        self.assertFalse(local.acceptable("不要发版", "Ship it.", True))
        self.assertTrue(local.acceptable("不要发版", "Do not ship.", True))

    def test_translate_prompt(self):
        self.body["messages"][0]["content"] = "将清理后的原意译成自然英文。"
        prompt, source, translate = local.compact(local.parse(self.body)[0])
        self.assertTrue(translate)
        self.assertIn("Translate", prompt[0]["content"])
        self.assertEqual(source, "嗯，明天开会。")
        self.assertNotIn("not-a-prompt", str(prompt))

    def run_pipe(self, data, status=0):
        source, sink = io.BytesIO(data), io.BytesIO()
        with patch.object(local, "model_path", return_value="fixture") as path, \
                patch.object(local, "Engine", return_value=self.engine), \
                patch.object(local, "language_module", side_effect=AssertionError("checkout import")):
            self.assertEqual(local.worker(source, sink), status)
        path.assert_called_once_with("1.7B")
        self.assertNotIn(b"not-a-prompt", sink.getvalue())
        return sink.getvalue().splitlines()

    def test_worker_frame_boundaries(self):
        data = json.dumps(self.body, ensure_ascii=False).encode("utf-8")
        good = data.ljust(65536, b" ") + b"\r\n"
        huge = data.ljust(3 * 65536, b" ") + b"\n"
        lines = self.run_pipe(good + huge + b"bad\n\xff\n{}\n" + data)
        self.assertEqual(lines[0], b'{"ready":true}')
        self.assertEqual(lines[2:-1], [b'{"error":true}'] * 4)
        for line in (lines[1], lines[-1]):
            self.assertIn("明天开会。".encode(), line)
            self.assertEqual(json.loads(line)["choices"][0]["finish_reason"], "stop")
        self.assertEqual(self.engine.complete.call_count, 3)  # warmup and two valid requests

    def test_worker_startup_and_request_failures(self):
        self.engine.complete.side_effect = RuntimeError("not-a-prompt")
        self.assertEqual(self.run_pipe(b"", 1), [b'{"error":true}'])
        ok = ("明天开会。", "stop")
        self.engine.complete.side_effect = [ok, RuntimeError("not-a-prompt"), ok]
        lines = self.run_pipe((json.dumps(self.body).encode() + b"\n") * 2)
        self.assertEqual(lines[:2], [b'{"ready":true}', b'{"error":true}'])
        self.assertEqual(json.loads(lines[2])["model"], local.ALIAS)

    def test_worker_exclusive_stdout(self):
        # A fake native library deliberately writes noise directly to fd 1.
        code = """
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location('fixture', sys.argv[1])
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
class Engine:
    def __init__(self, path):
        print('unexpected progress')
    def complete(self, messages, cap):
        os.write(1, b'not-a-prompt')
        return '明天开会。', 'stop'
app.Engine = Engine
app.model_path = lambda size: None
sys.argv = [sys.argv[1], 'worker']
app.main()
"""
        child = subprocess.run([sys.executable, "-I", "-B", "-u", "-c", code, local.__file__],
                               input=json.dumps(self.body).encode() + b"\n", capture_output=True,
                               check=True, timeout=5)
        ready, response = child.stdout.splitlines()
        self.assertEqual(ready, b'{"ready":true}')
        self.assertEqual(json.loads(response)["object"], "chat.completion")
        self.assertEqual(child.stderr, b"")


if __name__ == "__main__":
    unittest.main()
