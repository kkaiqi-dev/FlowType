# Local Qwen3 for FlowType · 本地文本润色实验

**可选的本地文字模型，默认实验型号为 Qwen3-1.7B-4bit。** 这是第二个模型，只做文字清理和译英。原来的 Qwen3-ASR 继续负责语音识别。先完整安装 FlowType 1.3，再从源码目录运行一次下面的命令。下载完成后，在「设置 → 识别与润色」选择「本地 Qwen3（实验性）」并保存。无需密钥，也无需保持终端开启。想释放模型内存时，保存其他预设，例如「仅本地转写」。

Install FlowType 1.3 with the full installer, then run this once from the source directory.

```bash
bash Scripts/local-model.sh setup
```

Choose **Local Qwen3 (experimental)** in **Speech & polish** and save. FlowType starts a separate 1.7B worker with private pipes. No new login item, API key, HTTP listener or open terminal is needed. The waveform menu shows readiness. While loading, rules handle dictation and translation falls back to the original. Saving another preset stops the worker on the next service check.

To test the app's private transport with synthetic sentences without changing settings, run the following command. This launches a temporary worker and stops it afterwards.

```bash
"$HOME/Library/Application Support/FlowType/venv/bin/python" -B Scripts/check-worker.py
```

In a warm 12-sentence run on one Apple Silicon Mac, 11 model suggestions passed validation, one used the local fallback and all 12 results matched after normalization. Median text processing took 54.6 ms. Initial launch and warmup took 1.50 s. This is a small development sample. The timings exclude ASR, recording, microphone release and paste.

- Setup installs the pinned [Python dependencies](../Scripts/local-model.lock) in `~/Library/Application Support/FlowType/local-model/venv` and downloads the selected public [MLX weights](../Scripts/local_model.py) into a size-specific sibling folder. The first setup needs internet access to obtain Python, packages and weights. Each run checks the weight SHA-256. Inference uses local files, disables Hugging Face network access and uses no remote model code.
- The script does not read your preferences, history, keys, microphone or clipboard. In normal use FlowType still applies its own history and learning settings. The local preset sends cleaned text in a JSON `raw` field plus system instructions to this process on your Mac. The compact prompt uses only the spoken text and the selected mode. App history, screenshots and vocabulary are omitted from this model's input.
- Only the standalone developer command `bash Scripts/local-model.sh serve` opens an HTTP listener. It binds only `127.0.0.1:49362`. It accepts non-streaming OpenAI-style `POST /v1/chat/completions` requests with JSON `messages` and model `local-qwen3`. The base URL is `http://127.0.0.1:49362/v1`. No browser access or request logging is enabled. Requests carrying Origin, Referer or Sec-Fetch-Site headers are refused. Other native processes on the same Mac can call this unauthenticated listener. Do not expose or forward the port.
- The server handles one request at a time, disables thinking and decodes greedily. The request cap is 64 KiB, with up to 2,048 characters of FlowType text and 256 output tokens by default. Suspicious edits or truncated outputs return no usable candidate. FlowType falls back locally, preserving the original language for failed translations. Translation quality varies. Check names, numbers, negations and important messages before sending.

## Reproduce the comparison · 复现实测

```bash
# Unit tests exercise the HTTP parser and edit guard without binding a port.
bash Scripts/local-model.sh test

# Only setup downloads a model. Choose one size or run the full comparison.
for size in 0.6B 1.7B 4B; do
    bash Scripts/local-model.sh setup --size "$size"
    bash Scripts/local-model.sh bench --size "$size" --rounds 3
    bash Scripts/local-model.sh bench --size "$size" --rounds 3 --baseline
done
```

To compare models over the optional developer HTTP transport, start `bash Scripts/local-model.sh serve --size 1.7B` in one terminal and run `bash Scripts/local-model.sh probe` in another. Stop the previous server before changing sizes. The probe uses the selected listener, synthetic inputs and the checkout's `language.polish` implementation with the short-phrase bypass disabled. It never loads an installed configuration or a user's transcripts. A missing listener causes a failed probe.

### Model-only results

The measurements below are from an Apple Silicon Mac on 2026-12-15. All three are 4-bit MLX models. The same 12 synthetic cases were repeated three times. They cover fillers, negations, self-correction, technical names, versions, code, repetitions and questions. A match requires the expected wording and case after Unicode normalization, ignoring whitespace and selected punctuation. A rejected candidate counts as a miss. See [the cases and scorer](../Scripts/local_model.py).

| Pinned model | Weight bytes | Load ms | First call ms | Warm p50 / p95 ms | Compact matches | Baseline matches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [0.6B](https://huggingface.co/mlx-community/Qwen3-0.6B-4bit/tree/73e3e38d981303bc594367cd910ea6eb48349da8) | 335,450,584 | 1,273 | 53.8 | 31.4 / 44.5 | 7/12 | 0/12 |
| [1.7B](https://huggingface.co/mlx-community/Qwen3-1.7B-4bit/tree/3b1b1768f8f8cf8351c712464f906e86c2b8269e) | 968,080,210 | 1,496 | 81.3 | 59.6 / 81.3 | 9/12 | 0/12 |
| [4B](https://huggingface.co/mlx-community/Qwen3-4B-4bit/tree/4dcb3d101c2a062e5c1d4bb173588c54ea6c4d25) | 2,263,022,529 | 1,906 | 144.8 | 125.2 / 168.5 | 8/12 | 6/12 |

Load includes the weight checksum, MLX import and model loading in a new process. The first generation is measured separately. OS disk and Metal caches were left intact. Warm timings include prompt preparation and output checks across 36 calls. The baseline uses the full generic system prompt and a synthetic JSON vocabulary without the compact adapter. Small models often copied JSON or unrelated example text. The default adapter uses short instructions and rejects unrecognized rewrites. The timestamp correction was sometimes left untouched by 1.7B, while 4B sometimes changed English technical wording.

### Local policy and HTTP results

| Model | Accepted model outputs | Local fallbacks | Final matches | Median ms |
| --- | ---: | ---: | ---: | ---: |
| 0.6B | 8 | 4 | 12/12 | 32.0 |
| **1.7B** | **11** | **1** | **12/12** | **57.6** |
| 4B | 8 | 4 | 12/12 | 126.2 |

The local text path cleans obvious stutters and time corrections before inference. It also recovers rejected suggestions. For example, 1.7B dropped the negative clause in “我说的是 iOS 18.5，不是 iOS 18。” and the guard preserved the local version. These results cover a small synthetic sample with a warm listener. They exclude speech recognition, recording, pasting and translation, and cannot predict accuracy for personal speech.

**HTTP 对照实验** 先试 1.7B。12 条合成句里，1.7B 单独润色严格匹配 9 条。加上 FlowType 的本地规则和回退，最终匹配 12 条，其中 1 条依靠回退。57.6 毫秒是预热后文字处理的中位数，不含录音、语音识别、粘贴或翻译。小样本无法证明日常使用准确率。译英仍有歧义，例如“我们明天见”曾译为“We’ll see tomorrow.”，发送前请核对。
