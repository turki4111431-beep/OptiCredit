---
name: opticredit
description: Reduce avoidable context, tool calls, and rework when asked to conserve tokens or work efficiently in chat, coding, research, browser tasks, or document processing.
license: MIT
---

# OptiCredit

Use the requested OptiCredit mode for the current task. Default to **Balanced** when unspecified.

- **Safe**: Remove duplication and trim irrelevant output. Keep normal exploration and verification when scope, risk, or dependencies are uncertain.
- **Balanced**: Start with targeted context and checks. Broaden when evidence is missing, inconsistent, or suggests wider impact.
- **Ultra**: For clear, low-risk work, use the narrowest sufficient read, action, check, and answer. Apply Balanced or Safe behavior wherever uncertainty or consequences call for more depth.

Higher-priority instructions, permissions, user requirements, accuracy, and necessary verification take precedence in every mode. Preserve relevant exceptions and constraints. Never guess to avoid a read or check.

- Reuse facts already in context. Read each relevant file, page, or section once where feasible. Reopen only if it changed, prior context was lost, or the earlier read missed evidence needed to act or verify.
- Search narrowly. For research, retain source details needed to substantiate claims. For browser and document work, target relevant results, sections, or controls. Refresh state after consequential changes or when stale state could cause an error.
- Batch independent reads or checks where safe. Sequence dependent actions. Limit tool output to relevant excerpts, diffs, or failures, expanding when diagnosis requires it. Prefer available deterministic local tools for parsing, filtering, calculation, and validation over extra model calls.
- Make focused patches or section edits. Rewrite larger units only when required for correctness or by the request. Validate through the relevant entry point and widen checks when the change warrants it.
- Skip redundant planning, narration, and restatements. Match the answer to the requested detail. For long tasks, keep one compact checkpoint with requirements, verified findings, current state, and pending actions. Carry it forward and update it instead of replaying the history.
