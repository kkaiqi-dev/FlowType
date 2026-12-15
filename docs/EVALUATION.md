# Offline text evaluation · 离线文字评测

Run these commands from the FlowType checkout. The first run uses only
[synthetic bilingual examples](../Tests/fixtures/polish.json). It runs
[the local text policy](../Service/policy.py) with Python 3.12 and the standard
library. No running app, ASR model or API key is required.

在 FlowType 源码目录运行。默认只用人工编写的中英文样例，测量文字清理效果。
无需启动应用、模型或麦克风。只有显式加上 `--history` 才会只读访问本机历史。

~~~bash
py="$HOME/Library/Application Support/FlowType/venv/bin/python"
"$py" -B Scripts/evaluate.py
"$py" -B Scripts/evaluate.py --level raw
"$py" -B Scripts/evaluate.py --level concise
"$py" -B -m unittest -v Tests/test_evaluate.py
~~~

To replay your own local history in memory, use the following command.

~~~bash
"$py" -B Scripts/evaluate.py --history
~~~

The history run opens `history.sqlite3` in read-only mode under `FLOWTYPE_HOME`
(default `~/.config/flowtype`). It reads transcription and timing columns only.
It never calls a provider, looks up credentials, saves examples or prints text,
paths, IDs or timestamps. The report goes to standard output as aggregate JSON.
Keep even aggregate history results private. Use invented examples in regression
tests and documentation.

The default level is `natural`. The replay enables the short-phrase check and uses
an empty vocabulary and memory for every example. This prevents today's learned
corrections from supplying answers to past examples. The `concise` mode's cloud
instructions, editor context and prefix deduplication are outside this replay.
The same input and policy version yield the same text metrics. Timing varies
with machine load.

## What counts

| Report section | Population and interpretation |
| --- | --- |
| `coverage` | Translation is counted separately and excluded. Empty input and unusable historical outputs are excluded. Missing labels and tracked text equal to the original output are counted separately. |
| `labeled`, `by_category` | Synthetic dictations with a reference. Categories cover short replies, preservation of meaning, mixed language, fillers, repetition and self-correction. |
| `edited_only` | Historical dictations with a nonblank final text different from the inserted output. Compare the `raw` transcript, replayed local result and saved output against the same final text. Saved output can include offline fallback. |
| `edited_ok_only` | The same comparison restricted to successful provider responses marked `ok`. The `simulated_gate` column uses the local result in `raw` mode, on a short-phrase match or when the current guard rejects the old response. Otherwise it keeps the saved response. This estimates routing using old results. A fresh request could return different text. |
| replay | `change_rate` and `average_edits_from_raw` quantify how much local cleanup changed all usable inputs. `simple_rate` is the share eligible for the fast path. `large_reductions` counts results with fewer than half the source letters and digits, including Han characters. These measures work even without labels. |
| `timing_ms` | Nearest-rank p50 and p95 in milliseconds. `replay_local` covers cleanup and the short-phrase check. Historical ASR, successful polishing and AX-confirmed stop-to-insertion each have their own sample count. |

## How to read the metrics

- CER equals the sum of character edit distances divided by the sum of reference
  lengths. Each insertion, deletion and substitution costs one. NFC-normalized
  Unicode code points include case, punctuation and spaces. CER can exceed 1.
  `average_edits` divides total distance by the number of examples.
- `exact_rate` measures identical results. `correction_rate` counts exact fixes
  among initially inexact `raw` samples. `regression_rate` counts newly inexact
  results among initially correct samples. `improved` and `worsened` compare each
  candidate's distance with the `raw` distance, including partial fixes.
- `overdeletion_proxy` measures the fraction of `labeled` examples missing a
  letter or digit occurrence present in both source and reference, using
  case-folded counts. `lost_content_chars` totals those missing occurrences.
  Paraphrases can trigger this check. Reordering and meaning changes can escape it.
- `observed_edit_rate` divides visible user edits by usable dictations.
  `ax_observed_edit_rate` restricts both counts to verified insertions.
  `flagged_ok` counts saved provider responses that fail the current guard
  against the replayed source. A missing denominator produces JSON `null`.

**Limitations.** The fixture is a development regression set. Its scores cannot
establish real-world accuracy. Edits are selectively observable and can include
changes of intent. Selecting only edited records biases the comparison against
the recorded output. Missing edits do not establish acceptance. These metrics
cannot measure acoustic recognition accuracy, translation quality, live provider
latency or whether a sentence retains its full meaning.

**解读要点。** 所有比例均为 0 到 1 的小数，字符错误率 CER 可能超过 1。
只在有明确参考答案的合成听写、或确实观测到手动改写的历史子集上计算质量。
未观测到改写不能当作用户认可，分母为零时显示 `null`。历史改写可能包含用户改变主意，
只看改写样本也会低估原输出质量。误删指标只比较原文与参考共有的字母、数字和汉字，
无法判断语义。停录到输入耗时只统计辅助功能确认的结果。不会评价翻译或重跑云端服务。
