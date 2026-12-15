"""Contract tests for the polishing policy. Synthetic inputs and an in-memory provider."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Service"))
import language
import policy


class Rules(unittest.TestCase):
    def test_local_cleanup(self):
        for raw, target in [
            ("嗯。呃，我想我想确认一下。", "我想确认一下。"),
            ("呃，明天三点，不对，四点见。", "明天四点见。"),
            ("Um, please review this.", "Please review this."),
            ("发给 David，算了，还是发给 Alex 吧。", "发给 Alex 吧。"),
            ("嗯，macOS 15 可以吗？", "macOS 15 可以吗？"),
            ("Um, foo_bar = 42.", "foo_bar = 42."),
            ("嗯，我非常非常喜欢那个按钮。", "我非常非常喜欢那个按钮。"),
            ("嗯嗯", "嗯嗯"),
            ("时间从三点改成四点。", "时间从三点改成四点。"),
            ("请把「那个」和「嗯」都保留。", "请把「那个」和「嗯」都保留。"),
            ("    return x, y", "    return x, y"),
            ("I had had enough.", "I had had enough."),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(policy.local_clean(raw, {}, {}), target)
                self.assertEqual(policy.local_clean(raw, {"polish_level": "raw"}, {}), raw)

    def test_concise_is_distinct_offline(self):
        text = "我想问一下，周一能上线吗？"
        self.assertEqual(policy.local_clean(text, {}, {}), text)
        self.assertEqual(policy.local_clean(text, {"polish_level": "concise"}, {}), "请问，周一能上线吗？")

    def test_fast_path_is_conservative(self):
        for phrase in ("好的，没问题。", "帮我 merge 一下。", "OK，我知道了。", "Thanks!"):
            self.assertTrue(policy.simple(phrase, {}, {}))
            self.assertFalse(policy.simple(phrase, {"fast_path": False}, {}))
            self.assertFalse(policy.simple(phrase, {"polish_level": "concise"}, {}))
        for phrase in ("好的？", "给我发 15 份", "不是周五。", "这个 API 是什么？", "thank you, actually"):
            self.assertFalse(policy.simple(phrase, {}, {}))
        self.assertFalse(policy.simple("谢谢", {}, {"corrections": {"谢谢": "谢榭"}}))

    def test_learning_requires_repeated_isolated_deletions(self):
        rows = [dict(output="怎么说呢，" + text, final=text) for text in ("去开会", "先休息", "去看看")]
        ignored = [dict(output="不要，删除", final="删除"),
                   dict(output="你知道吧，我们去", final="吃饭"),
                   dict(output="那个，今天", final="今天", mode="translate")]
        self.assertFalse(policy.learn_fillers(ignored * 4 + rows[:2]))
        memory = language.review(rows + ignored * 3)
        self.assertEqual(memory["fillers"], ["怎么说呢"])
        self.assertFalse(language.review(rows, learn_fillers=False)["fillers"])
        self.assertFalse(policy.learn_fillers(rows + [dict(output="怎么说呢，先睡觉", final="休息")] * 2))
        sample = "怎么说呢，明天再讨论"
        self.assertEqual(policy.local_clean(sample, {}, memory), "明天再讨论")
        self.assertEqual(policy.local_clean(sample, {"learn_fillers": False}, memory), sample)
        self.assertEqual(policy.local_clean("那个文件", {}, {"fillers": ["那个"]}), "那个文件")
        self.assertEqual(policy.local_clean("不要，发布", {}, {"fillers": ["不要"]}), "不要，发布")

    def test_offline_style(self):
        for surface, raw, expected in (("chat", "收到。", "收到"), ("email", "请查收附件", "请查收附件。"),
                                       ("developer", "使用 swiftui", "使用 SwiftUI")):
            ctx = {"style": surface}
            cfg = {"vocabulary": ["SwiftUI"]}
            mem = {"preferences": ["短消息末尾省略句号"]}
            self.assertEqual(policy.local_style(raw, cfg, mem, ctx), expected)
            self.assertEqual(policy.local_style(raw, cfg | {"app_style": False}, mem, ctx), raw)
        self.assertEqual(policy.local_style("什么时候出发", {}, {}, {"style": "email"}), "什么时候出发")

    def test_integrity(self):
        for source, changed in [
            ("版本 v1.2", "版本 v1.3"), ("周一上午十点开会", "周五上午十点开会"),
            ("用 50% 的精度", "用 50 的精度"), ("我不同意修改。", "我不得不同意修改。"),
            ("不要删除，保留备份。", "删除，不要保留备份。"), ("不要提交", "提交"),
            ("Use getUserID", "Use getuserid"), ("Alice went home", "Bob went home"),
            ("删除 foo_bar", "删除 foo_baz"), ("Send it to Alex", "Send it to Sam"),
            ("切换到飞书", "切换到微信"), ("明天几点开会？", "明天开会。"),
            ("怎么做", "。"), ("请在备份完成后再关闭软件，并通知前台。", "好的。"),
            ("do not ship", "ship"), ("怎么处理？", '{"raw":"怎么处理？"}'),
        ]:
            with self.subTest(changed=changed):
                self.assertFalse(policy.safe(source, changed, {"vocabulary": ["飞书"]}, {}))
        self.assertTrue(policy.safe("明天下午三点见。", "See you at 3 tomorrow afternoon.", {}, {}, translating=True))
        self.assertFalse(policy.safe("明天下午三点见。", "See you at 4 tomorrow.", {}, {}, translating=True))
        self.assertTrue(policy.safe("用 flow type", "用 FlowType。", {}, {"corrections": {"flow type": "FlowType"}}))


class Routing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.config = {"provider": "openai", "base_url": "https://example.org/v1", "model": "test"}
        self.requests = []
        self.generated = "请稍等。"

        async def handler(request):
            self.requests.append(request)
            if self.generated is None:
                raise httpx.ReadTimeout("timeout")
            return httpx.Response(200, json={"choices": [{"message": {"content": self.generated}}]})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.enterContext(patch.object(language, "_client", client))
        self.addAsyncCleanup(client.aclose)

    async def run_case(self, raw, mode="dictate", context=None, **options):
        return await language.polish(raw, mode, context or {}, [], self.config | options, {}, "example")

    async def test_short_and_verbatim_skip_network(self):
        self.assertEqual(await self.run_case("嗯，好的。"), ("好的。", "fast"))
        self.assertEqual(await self.run_case("呃，好的。", polish_level="raw"), ("呃，好的。", "raw"))
        self.assertFalse(self.requests)
        self.generated = "Okay."
        self.assertEqual(await self.run_case("好的。", "translate", polish_level="raw"), ("Okay.", "ok"))
        await self.run_case("好的。", fast_path=False)
        await self.run_case("好的。", polish_level="concise")
        self.assertEqual(len(self.requests), 3)
        self.assertIn("精简模式", json.loads(self.requests[-1].content)["messages"][0]["content"])

    async def test_guard_and_timeout_use_local_cleaning(self):
        self.generated = "请周二发 9 份。"
        self.assertEqual(await self.run_case("嗯，请周二发 3 份。"), ("请周二发 3 份。", "guarded"))
        self.generated = None
        self.assertEqual(await self.run_case("呃，请周二发 3 份。"), ("请周二发 3 份。", "timeout"))
        self.assertEqual(await self.run_case("呃，请周二发 3 份。", "translate"), ("呃，请周二发 3 份。", "timeout"))

    async def test_prefix_is_only_removed_from_model_additions(self):
        self.generated = "不可以删除。"
        for before in ("不可以", "不可以\n"):
            for provider in ("off", "openai"):
                text, _ = await self.run_case("不可以删除。", context={"before": before}, provider=provider)
                self.assertEqual(text, "不可以删除。")
        self.generated = "前文请稍等。"
        self.assertEqual(await self.run_case("请稍等。", context={"before": "前文"}), ("请稍等。", "ok"))

    async def test_style_prompt_is_static(self):
        for style, keyword in (("email", "邮件"), ("chat", "即时聊天"), ("developer", "开发场景")):
            await self.run_case("请稍等。", context={"style": style})
            self.assertIn(keyword, json.loads(self.requests[-1].content)["messages"][0]["content"])
        await self.run_case("请稍等。", context={"style": "untrusted"})
        system = json.loads(self.requests[-1].content)["messages"][0]["content"]
        self.assertNotIn("untrusted", system)
        await self.run_case("请稍等。", context={"style": "email"}, app_style=False)
        self.assertNotIn("邮件", json.loads(self.requests[-1].content)["messages"][0]["content"])

    async def test_experimental_preset_is_minimal(self):
        await self.run_case("请稍等。", context={"title": "fake-secret", "before": "example"},
                            model="local-qwen3", base_url="http://127.0.0.1:49362/v1")
        req, = self.requests
        self.assertNotIn("authorization", req.headers)
        self.assertEqual(json.loads(json.loads(req.content)["messages"][-1]["content"]), {"raw": "请稍等。"})
