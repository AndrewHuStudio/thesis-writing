# pstack 项目安装清单

仓库根目录与 V2 共用一份 Codex 项目技能。来源为 [open-pstack 1.23.0](https://github.com/ericlitman/open-pstack/tree/7e15f0fd2abed79d0161813eafdce5b42f08a8b9/plugins/pstack)，对应 [Cursor pstack](https://github.com/cursor/plugins/tree/main/pstack) 的 Codex 适配版。安装时固定到提交 7e15f0fd2abed79d0161813eafdce5b42f08a8b9。保留 [NOTICE](NOTICE.md) 和三份 MIT 许可。升级时重新核对来源、别名、本地权限和触发规则。

## 使用方式

[项目规则](../../../AGENTS.md#pstack-工程技能自动选择)按任务选用技能。59 项中 41 项允许按需隐式选择，18 项仅显式使用。22 份[流程说明](poteto-mode/playbooks/)随 poteto-mode 安装，不另计技能。调试对应 [bug-fix](poteto-mode/playbooks/bug-fix.md)，重构对应 [refactoring](poteto-mode/playbooks/refactoring.md)。审查和调试也可使用本机原有 code-review 与 diagnosing-bugs。代码清理使用 deslop，文字清理使用 unslop。

保留全局 tdd、teach，项目内适配版改名为 pstack-tdd 和 pstack-teach。调整了元数据、权限提示、上游链接、纠错触发、TDD 功能开发步骤和调度说明。上游流程中涉及配置、外发、代理、历史、PR、清理和发布的步骤须符合原有授权。此处只安装本地技能及其参考资料，不加载插件钩子、外部模型运行器及 PR 监控脚本。

## 按需选择的工程与说明技能（17）

- [architect](architect/SKILL.md)
- [benchmark-checklist](benchmark-checklist/SKILL.md)
- [blast-radius](blast-radius/SKILL.md)
- [bro](bro/SKILL.md)
- [correct](correct/SKILL.md)
- [deslop](deslop/SKILL.md)
- [figure-it-out](figure-it-out/SKILL.md)
- [how](how/SKILL.md)
- [poteto-mode](poteto-mode/SKILL.md)
- [pstack-tdd](pstack-tdd/SKILL.md)
- [pstack-teach](pstack-teach/SKILL.md)
- [show-me-your-work](show-me-your-work/SKILL.md)
- [technical-writing](technical-writing/SKILL.md)
- [thermo-nuclear-code-quality-review](thermo-nuclear-code-quality-review/SKILL.md)
- [typescript-best-practices](typescript-best-practices/SKILL.md)
- [unslop](unslop/SKILL.md)
- [why](why/SKILL.md)

## 按需选择的工程原则（24）

- [principle-attack-the-premise](principle-attack-the-premise/SKILL.md)
- [principle-boundary-discipline](principle-boundary-discipline/SKILL.md)
- [principle-build-the-lever](principle-build-the-lever/SKILL.md)
- [principle-encode-lessons-in-structure](principle-encode-lessons-in-structure/SKILL.md)
- [principle-exhaust-the-design-space](principle-exhaust-the-design-space/SKILL.md)
- [principle-experience-first](principle-experience-first/SKILL.md)
- [principle-explain-the-number](principle-explain-the-number/SKILL.md)
- [principle-fix-root-causes](principle-fix-root-causes/SKILL.md)
- [principle-foundational-thinking](principle-foundational-thinking/SKILL.md)
- [principle-guard-the-context-window](principle-guard-the-context-window/SKILL.md)
- [principle-laziness-protocol](principle-laziness-protocol/SKILL.md)
- [principle-make-operations-idempotent](principle-make-operations-idempotent/SKILL.md)
- [principle-migrate-callers-then-delete-legacy-apis](principle-migrate-callers-then-delete-legacy-apis/SKILL.md)
- [principle-minimize-reader-load](principle-minimize-reader-load/SKILL.md)
- [principle-model-the-domain](principle-model-the-domain/SKILL.md)
- [principle-never-block-on-the-human](principle-never-block-on-the-human/SKILL.md)
- [principle-outcome-oriented-execution](principle-outcome-oriented-execution/SKILL.md)
- [principle-prove-it-works](principle-prove-it-works/SKILL.md)
- [principle-redesign-from-first-principles](principle-redesign-from-first-principles/SKILL.md)
- [principle-separate-before-serializing-shared-state](principle-separate-before-serializing-shared-state/SKILL.md)
- [principle-sequence-verifiable-units](principle-sequence-verifiable-units/SKILL.md)
- [principle-subtract-before-you-add](principle-subtract-before-you-add/SKILL.md)
- [principle-test-behavior-not-implementation](principle-test-behavior-not-implementation/SKILL.md)
- [principle-type-system-discipline](principle-type-system-discipline/SKILL.md)

## 仅显式使用的配套技能（18）

- [arena](arena/SKILL.md)
- [create-formal-verification-skill](create-formal-verification-skill/SKILL.md)
- [create-verification-skill](create-verification-skill/SKILL.md)
- [fix-ci](fix-ci/SKILL.md)
- [fix-merge-conflicts](fix-merge-conflicts/SKILL.md)
- [get-pr-comments](get-pr-comments/SKILL.md)
- [in-your-own-words](in-your-own-words/SKILL.md)
- [interrogate](interrogate/SKILL.md)
- [ketchup](ketchup/SKILL.md)
- [maintain-formal-verification-skill](maintain-formal-verification-skill/SKILL.md)
- [maintain-verification-skill](maintain-verification-skill/SKILL.md)
- [make-pr-easy-to-review](make-pr-easy-to-review/SKILL.md)
- [poteto-help](poteto-help/SKILL.md)
- [reflect](reflect/SKILL.md)
- [reframe](reframe/SKILL.md)
- [sharpen](sharpen/SKILL.md)
- [swarm](swarm/SKILL.md)
- [what-did-i-get-done](what-did-i-get-done/SKILL.md)

## 本次未安装的 7 项

- automate-me、recall 涉及个人配置或历史会话。
- setup-pstack 会配置模型和运行方式，本项目沿用已有 Codex 配置。
- babysit 涉及持续监控 PR，no-comments 依赖专用审查代理。
- ketchup-video 需要额外的视频工作流，statechart 需要专用形式化工具和脚本。

仅保留上游说明链接。技能识别以 Codex 的 skills/list 为准，调用效果以独立会话的实际读取为准。识别成功不代表各项外部依赖都已就绪。
