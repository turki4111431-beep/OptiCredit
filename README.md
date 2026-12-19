# OptiCredit

OptiCredit is an MIT-licensed Agent Skill for reducing avoidable context, tool calls, and rework. It applies to conversations, coding, research, browser workflows, and document processing. The skill itself runs on instructions and has no runtime dependencies or external API calls of its own.

## Install

### ChatGPT

1. Download [opticredit.zip](opticredit.zip).
2. In an eligible ChatGPT workspace, open **Plugins → Skills → Add → Upload from your computer**. Upload the ZIP as downloaded and complete any review the workspace requests.
3. In a chat, type `@` and select OptiCredit or `opticredit` as shown by your client. Add your task and, optionally, the mode.

ChatGPT availability and upload permissions depend on your workspace. OpenAI documents the upload flow and its support team confirms ZIP uploads. [ChatGPT Skills help](https://help.openai.com/en/articles/20001066-skills-in-chatgpt) · [OpenAI support on ZIP uploads](https://community.openai.com/t/codex-created-a-skill-can-i-get-chatgpt-to-use-it/1408796/8)

### Codex

Extract [opticredit.zip](opticredit.zip) into `.agents/skills/` inside your project, or into `~/.agents/skills/` for your user account. You can also copy the source [opticredit](opticredit/) directory. The resulting project path must be `.agents/skills/opticredit/SKILL.md`.

From that project, type `$opticredit` in your prompt or select it through `/skills` in the Codex CLI or IDE extension. In the desktop client, use the Skills picker when available. Restart Codex if the new skill does not appear. [OpenAI’s Build skills guide](https://learn.chatgpt.com/docs/build-skills)

## Modes

| Mode | Behavior |
| --- | --- |
| Safe | Remove duplication while keeping normal exploration and checks for uncertain work. |
| **Balanced (default)** | Start with targeted reads and checks. Expand when the evidence or scope requires it. |
| Ultra | Use the smallest sufficient workflow for clear, low-risk work. Use deeper checks when uncertainty or consequences warrant them. |

## Examples

Select OptiCredit before submitting any of these prompts.

- **Conversation** — “Ultra mode. Turn these notes into a two-sentence status update for the project lead.”
- **Coding** — “Fix the CSV quoting regression, keep the patch focused, and run the relevant tests.”
- **Research** — “Safe mode. Compare the latest official refund policies for these two vendors. Link the applicable terms and include exceptions.”
- **Browser** — “Check whether the portal shows my order as shipped. Give me the latest status and date.”
- **Document** — “Update the renewal dates in section 4 using the attached amendment. Preserve the surrounding formatting and verify the dates against the source.”

## Limitations

OptiCredit guides observable workflow choices. It has no controls for hidden reasoning, model selection, subscriptions, quotas, or billing. It cannot guarantee token or credit savings. Loading its instructions adds overhead, so a small task may use more tokens with OptiCredit than without it. Tool availability and workspace policy still govern the workflow.

See the [benchmark methodology and results](benchmarks/README.md) for measured token counts and correctness checks. The machine-readable name and folder follow the [Agent Skills specification](https://agentskills.io/specification). [MIT license](LICENSE)
