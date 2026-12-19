# OptiCredit benchmarks

The benchmark compares independent Codex CLI turns on the same synthetic tasks. The baseline has no OptiCredit installation. The comparison arm installs the skill under `.agents/skills/opticredit/` and explicitly requests Balanced mode. The runner uses fresh directories, disables user configuration and subagents, and runs with a read-only agent sandbox. It alternates which arm runs first across cases.

## Reproduce

From the repository root, with Python 3, Git, and an authenticated Codex CLI on `PATH`:

```text
python benchmarks/run.py --out results.json
```

Use `--model MODEL` to pin an available model and `--case CASE` to focus a run. The benchmark sends synthetic prompts through Codex and uses the authenticated account’s normal usage allowance. Installing and using the skill does not require the benchmark runner.

| Case | Correctness check |
| --- | --- |
| `conversation` | One brief sentence with the rescheduled day, time with time zone, and room. |
| `coding` | Apply the proposed diff, check that only the intended boundary expression changed, then run the original fixture tests. |
| `document-and-browser-captures` | Compare the structured recommendation and source URL with the expected result. Inputs are a brief and synthetic saved accessibility captures. |

## Measurement

Use Codex CLI’s `turn.completed.usage` counters. Total tokens are input plus output. Cached input is a reported subset of input and counts once. **Net saving** is baseline total minus Balanced total. Negative values indicate extra tokens. The live comparison uses the counters as reported, including the activation prompt and any skill discovery or instruction loading they account for. The standalone size of `SKILL.md` is 431 tokens under `o200k_base` with `tiktoken` 0.12.0. Adding that standalone count to the live counters would double-count instructions already included there.

The runner records whether a command visibly read `SKILL.md`. That signal can confirm a read when present and misses host-side loading that is absent from shell traces. It also counts completed command items. This is a small paired sample with synthetic inputs and variable model behavior and cache state. Report correctness alongside usage. Do not convert these counts to credits or treat a single pair as an expected saving. The saved-capture case tests selective reading and source attribution within a fixture. Live web retrieval, browser actions, ChatGPT uploads, and Safe and Ultra usage were outside this benchmark.

## Results

Measured December 19, 2026 with Codex CLI `0.179.0-alpha.5.1` on Windows, using the CLI default model with user configuration disabled. One trial per arm and case. [Raw usage counters and check outcomes](results.json)

| Case | Baseline total | Balanced total | Net saving | Baseline check | Balanced check |
| --- | ---: | ---: | ---: | --- | --- |
| Conversation | 11,120 | 11,719 | -599 | Pass | Pass |
| Coding | 34,224 | 36,104 | -1,880 | Fail | Pass |
| Document and browser captures | 34,225 | 36,028 | -1,803 | Pass | Pass |

Both quality-matched pairs used more tokens with OptiCredit. The coding baseline proposed the correct expression change in a malformed diff that `git apply` rejected. The Balanced diff applied and passed the existing fixture tests, so the coding pair compares different outcomes. Each pair recorded the same number of completed shell commands across arms. These short tasks showed zero net savings in the quality-matched pairs.

Early attempts with shell access failures were discarded. The table uses the first full set of traces with readable fixtures, scored with a checker that preserves meaningful trailing whitespace in diffs. The command trace did not show a direct shell read of `SKILL.md` in these runs.
