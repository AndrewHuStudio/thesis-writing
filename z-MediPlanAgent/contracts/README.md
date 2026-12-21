# 跨语言通信契约

`schemas/` 保存 React、Python 和 C# 共用的契约，`examples/` 保存满足这些契约的通信示例。前端的 `src/contracts/` 保存 TypeScript 类型和必要适配，以本目录和 Core 的实际接口为依据。

接入时先核对 Core 的流式事件、任务暂停与恢复、共享状态和版本化成果，再定义跨语言边界。计划覆盖消息与执行事件、工具回执和智能体交接、用户决策、设计任务书、空间拓扑、建筑平面、审查成果，以及 Rhino 操作请求与回执。

已有成果定义见[系统架构](../docs/architecture.md)及[空间拓扑契约](../docs/topology.md)。

## Reviewer 首层审查 v1

[JSON Schema](schemas/review.json) 的根对象接收单案或同题双案。[五科改选样例](examples/review.json)与[图册](../../docs/reviewer/Reviewer.pdf)使用同一批复核数据。React 入口见[前端说明](../frontend/README.md#首层审查对比)。

Layout18 研究装配在 Reviewer 的 `assess_plan` 中重新检查选案。沿用 `review` 成果、读写权限和上游版本依赖。独立检查取得有效几何与路径后生成 `review.metrics.scene`。核验失败时保留退回问题，不得沿用旧场景。场景生成失败会使工具报错。审查结论以当前版本的 `verdict`、`issues` 和 `return_to` 为准，场景内的设计提示不自动转成硬约束。

### 单案与坐标

| 字段 | 消费约定 |
| --- | --- |
| `sources`、`planId`、`briefId`、`sceneId` | 分别记录来源版次、选案指纹、锁定任务指纹和完整场景内容指纹。归档复算以 `handoff: 1` 表示 Layout18/1 的来源，逐文件摘要见该批 manifest。候选号只在所属试排内有效。 |
| `frame` | 首层二维场地 XY，单位米。用地和可建区保留外环及孔洞。生成时已按 `basis` 绕原点 `origin` 逆时针回转 `ccw_deg` 度，消费者不可再次旋转。无局部旋转时为 null。坐标保留六位小数，长度在舍入前计算。 |
| `rooms` | 每个空间保留原 ID、名称、科室、类型、闭合房间边界及正式词典的分区代码。分区与热力共用同一多边形。按 `zone` 聚合绘制，保留房间粒度供拾取。 |
| `openings`、`windows`、`entries` | 实际开口线段、外窗线段、场地入口至建筑门的接近线。`kind=window` 的服务窗不可通行。`proposed` 表示推定入口。 |
| `routes` | `points` 是室内折线，`fullPoints` 衔接场地接近线。污物按外运方向排列。长度分别为 `indoorM` 与 `totalM`。门、空间、入口和服务点序列保留重复经过记录。 |
| `heat`、`byRole` | 每间房按路径去重计数。热力只合计患者、医护、净物流、污物、急诊、住院。分项另含集中柜台对照、上楼、家庭服务和医技。色阶下界为 0、1、5、10、20、50 条。未采用实测流量、峰值人数或时间权重。 |
| `issues` | 按点、折线或闭合面定位。每个几何的 `points` 为坐标对列表，点只有一对。`bounds` 顺序为 xmin、ymin、xmax、ymax，点定位需在视图侧外扩。关联空间、路径、场地入口、严重性、建议和负责环节。几何接触不能证明同时通行。 |
| `metrics`、`flows` | 13 项研究指标沿用 [Layout18 的度量及取舍](../tools/layout18/judgment.py)。距离为米、面积为平方米、比例为 0 至 1。`total` 沿用先舍入室内均值再加室外均值的口径，和按全程求均值可能相差 0.01 m。各类路径另给数量、全程均长和最大长度。 |

双案由 `tools.reviewer.compare_scenes(before, after)` 生成，锁定任务或场地坐标系不一致时拒绝叠加。`comparison.delta` 为改选减初案。`rooms` 记录增减及边界或语义变化的空间 ID。按 ID 回查两版几何，路径与问题编号仅在所属场景有效。研究偏好 `adopt` 只作对比参考。

### WebView2 与 Rhino 的接入边界

消息按同一 Schema 的 `#/$defs/event` 校验，见 [TypeScript 类型](../frontend/src/contracts/review.ts)及[版本检查](../frontend/src/bridge/review.ts)。接入时校验消息来源、当前文档、红线与退线，使用 `turnId`、`taskId`、`revision` 和 `sceneId` 区分任务及版本。

- `review-snapshot` 用更新版本同时替换几何和指标。过期版本不覆盖当前视图。
- `review-visibility` 选择图层和流线，空数组隐藏所有路径。叠加案由 `overlayId` 指定，先核对同题和坐标。
- `review-focus` 携带空间、路径、可选问题及缩放范围。宿主按文档、场景、对象类型和业务 ID 保存至 Rhino 对象 ID 的映射。模型拾取后用 `review-selection` 回传对象及业务 ID，面板反查相关问题。
- `review-receipt` 只确认相同 `attemptId` 的操作。更换文档、场地或成果后清除已失效的映射。

宿主负责保留场地平面、原点及文档单位。按文档单位换算每米的模型长度后，沿场地平面 X、Y 轴定位，再叠加文档原点。不得把图册像素、SVG 翻转后的 Y 或拓扑图布局坐标写回模型。当前只验证了协议和浏览器，尚无 V2 原生宿主订阅或文档写入。

### 定向改案与复验

[六案回放](examples/review-process.json) 使用 `mediplan.review-process/1`。每个案例内的 `pair` 沿用双案契约。几何复核先锁定委托、同一场地坐标和原案指纹。页面与[本轮图册](../../docs/reviewer/Reviewer-process.pdf)统一绘制 `routes[].points`，使用 `indoorM` 求均长和最大值。建筑外门连接点取 `entries[].points` 最后一项。污物从室内出发，在外运门结束。原始 `fullPoints`、场地入口提示和室外指标仅保留供历史研究复算。

| 字段 | 核对方式 |
| --- | --- |
| `steps` | 由原案组团位姿按拼接顺序提取，包含组团、依附对象和空间 ID。视图回放最终几何的分步组合。 |
| `requests` | Reviewer 输出到 `review.metrics.requests`。逐项记录原选案与研究版本、具体空间、门洞、路径、交点或穿越段、调整角色及复验目标。洁污接触按污物任务计数。 |
| `edits`、`trials` | Topology 可沿用原构思和权重，以 `organize_care.repair_review` 指向当前退回版本。Layout 只对该版执行接入廊试排和后勤用房重排，重建实体并校核。每次最多三个候选，记录约束失败、取舍及选中项。局部改法不适用时保留原案，返回失败原因。 |
| `recheck`、`pending` | 改案选定后，Reviewer 重新核算几何和路径。按流线角色与目标空间核对任务及重复次数。逐项关联原问题与复验状态，另列新增、待解决问题。缺失任务、过期委托或选案不予通过。 |
| `flows`、`receipts` | 两版室内路径数量、均长及最大值，另列实际专业工具发布的成果版本。原始输入摘要、种子、冻结候选和各版实体保留在本机验收目录。 |

定向改案适用于候诊区一侧连续成排的诊室，以及污物间与外运门共用一条后勤廊的情形。另试的 Fork 与 Trap 两案中，儿科污物间须借用骨科后勤廊外运，工具返回 `nonlocal_discharge`，需要 Topology 重组跨科室的外运关系。这两案不计入六案复验。Reviewer 保留原退回意见，在专业完成回执中附加逐项修改要求及对应的审查版本。

在 V2 根目录执行以下命令可复现六案。首条命令重建归档方案，按既有工具权限回放审查、退回、改案和复验，全部成功才更新样例。不会发起在线模型调用。

```powershell
.venv/Scripts/python -m experiments.reviewer.process
.venv/Scripts/python -m experiments.reviewer.process_atlas
```

### 历史图册复算与出图

在 V2 根目录使用项目 Python 环境。图册另需 ReportLab 和 Windows 微软雅黑字体。复算读取 Layout18 证据包及校验清单，不执行包内代码。每次生成独立批次，保留归档输入摘要、种子、参数、单案、对比及指标。没有新模型训练或在线推理。

```powershell
.venv/Scripts/python -m experiments.reviewer.replay --publish
# 将下面的 <批次> 替换为上一条命令打印的目录名
.venv/Scripts/python -m experiments.reviewer.atlas workspace/acceptance/reviewer/<批次>
```

省略 `--publish` 只在本机验收目录生成数据。图册使用完整批次。`--sample` 只复算五科初案、改选和斜向场地。更新共享样例后重新构建前端。
