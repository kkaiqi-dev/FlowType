# FlowType 1.3.0 · 2026-12-15

## English

**Choose how much FlowType edits.** Natural is the default. It cleans clear hesitations and repeated starts locally, so “Um, can you check this?” becomes “Can you check this?” Select Verbatim for unchanged dictation or Concise to tighten a longer thought.

- **Faster short phrases.** In Natural, common replies can skip the polishing model completely. An explicit translation request always follows the translation path.
- **Context and learning.** Adjust wording for selected chat, email and developer apps. Opt out of app-specific formatting or turn off learning in settings. A daily local review can learn frequently deleted fillers from repeated edits.
- **Protection against unwanted edits.** Check model suggestions for changes to numbers, dates, negation, questions and technical terms. If a check fails or a provider times out, dictation falls back to local cleanup. Translation falls back to the original. History shows when a fallback was used.
- **Optional local model.** Qwen3-1.7B-4bit runs in a separate process with private pipes. Setup is optional. Saving the preset starts it and switching away releases it. The model can still make mistakes, especially in translation.
- **New developer tools.** Replay synthetic examples offline, inspect aggregate metrics locally, and reuse the Foundation-only Swift package for transcript assembly and the finish contract. The iPhone app and keyboard are design work for a future release.
- **Also included since 1.2.** History reads work after SQLite checkpoints. You can choose extra paste targets. Review multiline text before pasting into a terminal.

**Upgrade** · Finish any dictation, update your checkout or unpack the new source, then run both commands from the project directory. This version updates both the app and service. Existing history, preferences, dictionary and signing identity stay in place.

```bash
bash Scripts/install.sh
bash Scripts/doctor.sh verify
```

[Setup and permissions](https://github.com/ninoyao/FlowType/blob/v1.3.0/README.md) · [Local model benchmarks](https://github.com/ninoyao/FlowType/blob/v1.3.0/docs/LOCAL_MODEL.md) · [Offline evaluation](https://github.com/ninoyao/FlowType/blob/v1.3.0/docs/EVALUATION.md) · [Mobile design](https://github.com/ninoyao/FlowType/blob/v1.3.0/docs/MOBILE.md)

## 简体中文

**你可以决定 FlowType 改多少。** 默认「自然」档会在本机清理明确的口癖、结巴和改口。比如“嗯，明天下午三点，不对，四点见。”会整理成“明天下午四点见。”在「设置 → 识别与润色」里也可以选「原样」保留原稿，或选「精简」压缩绕述。

- **短句加速**。自然档下，“好的，没问题”等常用短句可以跳过润色模型。主动要求翻译时仍然会走翻译流程。
- **按场景调整措辞**。支持部分聊天、开发和邮件应用，保留原语言。每日在本机复盘你的手动修改，学习反复删掉的口头禅。两个功能都可以关闭。
- **减少误改**。检查数字、日期、否定、问句和部分专名及技术标识符。模型结果未通过校验或请求超时时，听写使用本机整理结果，翻译保留原稿。可在历史中查看回退标记。
- **可选本地润色**。额外安装 Qwen3-1.7B-4bit 后，在设置中选中并保存即可加载。通过独立进程和私有管道通信，切换到其他预设后释放。模型仍可能出错，译文尤其需要核对。
- **离线评测和共享核心**。支持合成文本回放和本机历史汇总。分段拼接及结果处理已接入可复用的 Swift 包。手机 App 和键盘仍处于架构设计阶段。
- **一并收录**。修复历史记录偶发无法读取的问题，支持自定义粘贴目标。向终端粘贴多行内容前建议先核对。

**升级方式**。先结束听写，更新或解压新版源码，在项目根目录依次运行 `bash Scripts/install.sh` 和 `bash Scripts/doctor.sh verify`。本次应用和服务需要一起升级。保留原有历史、设置、词典和签名身份。

[中文安装指南](https://github.com/ninoyao/FlowType/blob/v1.3.0/README.zh-CN.md) · [本地模型实测](https://github.com/ninoyao/FlowType/blob/v1.3.0/docs/LOCAL_MODEL.md) · [离线评测](https://github.com/ninoyao/FlowType/blob/v1.3.0/docs/EVALUATION.md) · [手机端设计](https://github.com/ninoyao/FlowType/blob/v1.3.0/docs/MOBILE.md)
