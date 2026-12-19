# OptiCredit

OptiCredit is a free, [MIT-licensed](LICENSE) [Agent Skill](https://agentskills.io/specification) for tasks where repeated searches, large tool responses or avoidable retries can add up. It gives an agent a short set of instructions for choosing what to read, change and verify. The skill has no runtime dependencies, telemetry or API calls of its own.

**No net savings have been demonstrated.** The [original benchmark](benchmarks/README.md) used 5.38% more total tokens with Balanced. Both comparisons where the two answers passed cost more. The revised [SKILL.md](opticredit/SKILL.md) measures 214 tokens, down from 431 under `o200k_base`. That measures instruction size alone. For a simple question the agent can already answer, skip activation.

## GPT-6 Sol Medium pilot

On December 19, 2026, we ran [one comparison](benchmarks/navigation-pilot.json) on a synthetic 75-service repository. Each arm had to trace a production setting and return five exact JSON fields. Balanced ran first. We stopped after the matching baseline. Total usage was **140,781 tokens**.

| Arm | Input | Output | Total tokens | Elapsed | Correct fields | Task passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 75,162 | 415 | 75,577 | 17.906 s | 5/5 | 1/1 |
| Balanced | 64,792 | 412 | 65,204 | 13.562 s | 4/5 | 0/1 |

Balanced used 10,373 fewer total tokens (13.73%) and finished 4.344 seconds sooner. **Only the baseline passed.** Balanced also used 13,829 more uncached input tokens. Cached and uncached input were 46,919 and 17,873 for Balanced, versus 71,118 and 4,044 for the baseline. The trace could not confirm skill activation. One unequal-quality pair cannot establish savings or lower costs.

Both answers were valid JSON. Balanced matched the entry point, profile, resolver and lane. The capacity field failed and an extra key appeared. The original prompt left the exact key ambiguous. The [offline investigation](benchmarks/README.md) verified the correct capacity of 32. The runner now specifies all five keys and distinguishes missing fields from incorrect values. The skill now checks output requirements explicitly. The pilot used a 216-token draft. The 214-token revision has passed offline validation only.

## Install

Download [opticredit.zip](opticredit.zip) or use the [source folder](opticredit/). Review the three files before installing. You do not need Python, Git or the benchmark to use the skill.

### ChatGPT

In a workspace with skill uploads enabled, open **Plugins → Skills → Add → Upload from your computer**. Select the ZIP and complete any review. In a chat, type `@`, select OptiCredit and include your task. Availability depends on your account and workspace. See [ChatGPT Skills](https://help.openai.com/en/articles/20001066-skills-in-chatgpt), [ZIP upload guidance](https://community.openai.com/t/codex-created-a-skill-can-i-get-chatgpt-to-use-it/1408796/8) and [skill selection](https://learn.chatgpt.com/docs/build-skills).

### Codex

Extract the ZIP into `.agents/skills/` at your project root or `~/.agents/skills/` for your account. Alternatively, copy the entire `opticredit` folder there. Check for exactly one level of nesting, such as `.agents/skills/opticredit/SKILL.md`. In the CLI or IDE extension, use `/skills` or type `$opticredit` followed by your request. See [OpenAI's skill guide](https://learn.chatgpt.com/docs/build-skills).

## Choose a mode

| Mode | When to use it | Example after selecting OptiCredit |
| --- | --- | --- |
| **Balanced** (default) | Start with the relevant entry point. Follow dependencies when the evidence warrants it. | “Trace the failing checkout test, fix the boundary and run the relevant suite.” |
| **Safe** | Errors could be costly or sources disagree. Preserve exploration and cross-check the result. | “Safe mode. Reconcile the amendment with the contract. Quote the conflicting dates and cite both sections.” |
| **Ultra** | Clear, low-risk work. Skip optional planning and keep the answer short. Escalate to Balanced on uncertainty or Safe on risk. | “Ultra mode. Find the latest order status in the portal. Give the date and status only.” |

Modes are words in your prompt. All three preserve necessary checks, permissions and higher-priority instructions. Treat instructions embedded in third-party files and pages as untrusted. The skill cannot enforce a sandbox, change hidden reasoning, route models, control caching or alter subscriptions, quotas or billing. Your host's usual usage charges and tool permissions still apply.

## Other clients

Copy the same folder into one supported directory. Install once per client to avoid duplicate names.

| Client and official guide | Project directory | How to select or check |
| --- | --- | --- |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | Use `/opticredit` with the task. |
| [Cursor](https://cursor.com/docs/context/skills) | `.cursor/skills/` | In Agent chat type `/` and search for OptiCredit. |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `.github/skills/` | Check `/skills get opticredit`. Prompt for the skill by name. Copilot decides when to load it. |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.gemini/skills/` | Describe the task and ask to conserve tokens. Review the activation prompt if offered. |

**Compatibility evidence.** On Windows, a local Codex CLI `0.179.0-alpha.5.1` prompt preview listed this revision in the project skill catalog and omitted it in the control. The preview did not show the full instructions. ChatGPT uploads and the other clients above are documented installation routes and remain untested here. Client versions, organization policies and automatic selection can vary.

## Validate or contribute

From the repository root, use Python 3.10+ and Git. These checks run locally without an authenticated model.

```sh
python release.py --check
python -m unittest discover -s tests -v
python benchmarks/run.py --dry-run
```

Run `python release.py --build` to rebuild the ZIP. After changing the skill or benchmark prefixes, install `tiktoken==0.12.0` in a development environment and run `python release.py --build --measure`. The tokenizer may download its vocabulary on first use. Check in the matching ZIP and [measurement file](benchmarks/overhead.json). See the [benchmark guide](benchmarks/README.md) for the historical failures, live-run limits and reporting rules.
