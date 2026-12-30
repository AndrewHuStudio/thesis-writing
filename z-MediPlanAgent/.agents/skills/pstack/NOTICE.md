# MediPlan pstack

Local text-only adaptation of [ericlitman/open-pstack 1.23.0](https://github.com/ericlitman/open-pstack/tree/7e15f0fd2abed79d0161813eafdce5b42f08a8b9/plugins/pstack/skills) for Codex. This is a modified distribution. The [port attribution record](https://github.com/ericlitman/open-pstack/blob/7e15f0fd2abed79d0161813eafdce5b42f08a8b9/NOTICE.md) traces the import through michael-denyer/pstack-claude at 053ed78732e3b71826933170eafe7f7782dda844.

- [pstack 0.15.50](https://github.com/cursor/plugins/tree/43fc4fd50d73f4f32cca95cf8563a4c7b24b80c9/pstack), Copyright (c) 2026 Lauren Tan. [MIT license](LICENSE).
- [cursor-team-kit](https://github.com/cursor/plugins/tree/e46364b8be46000b7df0f260550cd712afbb8d36/cursor-team-kit/skills), Copyright (c) 2026 Cursor. [MIT license](LICENSE-cursor-team-kit). Covers deslop, fix-ci, fix-merge-conflicts, get-pr-comments, make-pr-easy-to-review, thermo-nuclear-code-quality-review and what-did-i-get-done.

Only the skill text, selected checklists and TypeScript examples are adapted. The local edition changes invocation policy, names for tdd and teach, routing, scope, examples, and verification guidance. It omits all launchers, hooks (including the Superpowers wrapper), provider integrations, executables and automatic actions. No endorsement by upstream is implied.
