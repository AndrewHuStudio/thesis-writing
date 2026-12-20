# 空间语义适配与门诊 Mock 验收

2026-12-10 · MediPlan 前端 0.6.0

## 成果结构与文件

| 位置 | 修改 |
| --- | --- |
| `src/features/artifacts/topology/topology-taxonomy.ts`、`tsconfig.json` | 直接读取仓库的 [正式词典](../../m-MediGraph/datasets/taxonomy.json)，版本 0.4.0。继承五个空间语义维度及 Z01–Z14 编码，展示层定义三组标签和配色，并为 `unknown`、`not_applicable` 提供中性样式。 |
| `topology-types.ts`、`topology-adapter.ts` | 接收正式 `spatial_topology` 值，保留 `brief_revision`、`taxonomy_version`、概念节点、实例及流线。通过 `node_id` 关联概念节点，通过 `group_id` 识别项目组团，通过 `functional_zone` 着色。 |
| `TopologyCard.tsx`、`TopologyGraph.tsx`、`TopologyScene.tsx`、`graph-layout.ts`、`use-graph-scale.ts`、`topology.css` | 缩略图和弹窗使用同一份适配结果。弹窗在顶部显示当前成果存在的分区，支持多选、节点关系高亮、拖动和缩放。d3-force 按分区和项目组团布点，标签按当前缩放和可用面积避让。 |
| `src/mocks/outpatient-program.ts`、`outpatient-topology.ts`、`design-study.ts`、`decision-study.ts`、`decisions.ts`、`src/features/welcome/shortcuts.ts` | 统一首页示例、场地 Mock、房间清单、任务书、面积表和图谱。 |
| `tests/topology.test.mjs`、`tests/verify-topology-contract.py`、`tests/verify-decision-dock.py` | 验证语义覆盖、Mock 计量、正式成果结构和浏览器交互。 |

适配器优先使用实例方案明确列出的通行、分隔和经由路径。邻接、邻近及没有实例方案时的概念关系，仅在各个概念端点可唯一定位到实例时投影。历史 v1 成果可按概念节点查看。五类空间关系保留各自类型，患者、医护、洁物及污物流线独立留在数据中。

## Mock 案例

约 4,000 m² 综合门诊首层含 **11 个组团、76 个概念节点、118 个空间实例**，其中有 **32 间诊室**。图谱显示 **132 条关系**，成果另含 **5 条流线**。已列空间面积为 **3,024 m²**，含已列公共主廊、诊区内廊和后勤内廊，余 **976 m²** 预留墙柱、未列竖井和方案调整。

面积决策单独记录用户本轮确认的规模。规模和演示首层不同，报告明确把固定房间表和图谱作为对照样本。场地和房间均为模拟，几何成果仍待疏散、净宽、消防分隔与设备运输核验。

## 验收结果与后端联调

- `npm run build` 通过 TypeScript 类型检查及生产构建。Streamdown 分块仍有原有体积提示。
- `node --experimental-strip-types --test tests/*.test.mjs` 通过 14 项测试，覆盖全部 14 个分区和两种中性分区。
- `python tests/verify-topology-contract.py` 使用当前仓库后端 v4 Schema、语义校验、实例分配、通行网络和实例方案校验通过。校验使用由模拟房间数量组成的任务书输入，未发布正式成果。
- Chrome 生产预览在 1440 × 900、400 × 430、320 × 620 分别走通三个首页入口。验证了 118 个节点、分区多选与取消、空间关系高亮、拖动、缩放及重置，同时回归五项决策、收据折叠、来源引用和输入框。
- 真实后端与 Rhino 宿主待联调。接入时由 Bridge 按成果 ID 和版本读取正式 `spatial_topology`，完成载荷校验及版本追踪，再交给同一适配器。首轮联调用正式任务书及一个包含重复房间实例的成果验证实例关系与更新行为。

[浏览器验收截图和 JSON 记录](../workspace/acceptance/topology-semantics/)

## 0.6.1 图谱滚轮缩放

2026-12-10，展开的图谱支持围绕鼠标指针放大、缩小，沿用 75%–400% 范围。图谱外继续正常滚动。Chrome 生产预览在 1440 × 900 和 320 × 620 通过滚轮双向缩放、指针锚定及重置回归。生产构建和 14 项 Node 测试通过。未检测到 Rhino 进程，插件未发布。

## 0.6.2 图谱展开时的力导向动画

2026-12-10，展开图谱后节点在斥力、碰撞约束和连线牵引下散开并停稳，画布视口保持固定。减少动态效果模式直接显示稳定布局。Chrome 生产预览在 1440 × 900 验证节点间距增加和动画停稳，在 320 × 620 验证减少动态效果，同时回归滚轮、拖动和节点筛选。生产构建和 14 项 Node 测试通过。未检测到 Rhino 进程，插件未发布。
