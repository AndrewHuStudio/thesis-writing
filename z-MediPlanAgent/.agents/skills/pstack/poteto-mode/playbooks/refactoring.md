# 保持行为的重构

Pin current behavior with public inputs and expected results. Separate any bug or new behavior. Map callers before removing dead code. State which indirection disappears. Keep each step equivalent, compare before and after on the same examples including failures, and check remaining references. Preserve shared contracts. Report what became simpler and what could not be verified.

Local reading only · [architect](../../architect/SKILL.md) · [principle-migrate-callers-then-delete-legacy-apis](../../principle-migrate-callers-then-delete-legacy-apis/SKILL.md) · [principle-minimize-reader-load](../../principle-minimize-reader-load/SKILL.md) · [deslop](../../deslop/SKILL.md)
