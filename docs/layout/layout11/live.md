# Layout11　真实模型与几何反馈

**冻结后，模型在同一份 68 间房委托中自主选择了两种生成方法，并根据首轮几何反馈更换种子。** 两轮共 15 份保留候选，独立几何复验全部通过，得到 13 种公共通行图摘要。选案普通患者往返中位数为 64.02 m，最远往返仍为 138.28 m。任务首次达到步数上限，追加额度并说明修订权限后完成。模型对房间数量与共墙长度的文字解释仍有错误。下表以生成参数、实测几何和委托方程序为准。研究结论限于合成委托，不能推及运营、感染控制、消防、无障碍或施工合规。

## 角色如何协作

[研究入口](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/experiments/layout11/live.py)沿用 MediPlan V2 的 LangGraph、Store、Checkpointer、权限、任务预算与回执校验。Lead 按成果状态委派。Analyst 对详细清单只能原样核算。Topology 通过[组织工具](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/tools/layout11/agents.py)发布重点科室、目标方位、希望相邻的组团对、公共空间偏好和生成方法。客户指定的药房与取药区共墙始终保留。评分策略与这些设计条件分开存放。

Layout 在[几何工具](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/tools/layout11/agents_design.py)中选择构思和种子。两个构思共用同一个种子。搜索返回实际生成方法、通行图摘要、组团净面积加权质心、候诊厅与入口的直线距离及按门段计算的行程。无解时保留试算记录，允许换种子或交由 Topology 调整。Reviewer 复算选案。Lead 交付须有当前版本的五项专业回执。上游变更会使依赖成果失效。

验收沿用 [Layout10 委托方程序](../../../z-MediPlanAgent/experiments/layout10/audit_site.py)，它从房间、墙体、门、家具及场地重建核查对象，独立于生成评分。委托方程序没有调用语言模型。行程来自原路径工具，独立验收复查了几何和连通性，没有另算一套行程。运行使用 tokease 的 `deepseek-v4.1-flash-1214/bd3`，没有给模型设随机种子。只发送合成资料。LangSmith 使用 MediPlan-V2 的私密追踪，链接在本机 result.json。

## 冻结验收　68 间实体用房

新抽取北窄南宽的斜边场地，设南侧患者、北侧员工与后勤接近点。全科、内科、儿科、眼科各 17 间实体房、1 处 48 m² 候诊厅。合计 68 间实体房、4 处候诊、1,485 m² 净面积。药房与取药区必须共墙。要求同一任务书比较两种组织思路，未向模型指定算法、方位或选案。

Topology 选择了两种组织思路。I1 采用递归分区，要求全科靠南，公共空间分散，期望全科、内科、儿科、眼科依次邻近。I2 采用组团生长，希望内科居中、公共空间集中，让全科靠近儿科和内科，内科靠近眼科。两轮试算都保留了两项构思。第一轮搜索种子 1，I1 得到 3 案、I2 得到 4 案。Layout 发现 I1 组间距离较分散，主动用种子 2 再比较患者行程和综合代价，第二轮各得 4 案。

对读[第一轮七案](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/frozen/study-1.png)和[第二轮八案](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/frozen/study-2.png)，第一轮 I2-C6 与第二轮 I2-C2 的通行图摘要相同，均为三组横向相接、一组位于右上。两轮中也各有一张 I1 图呈现几乎对称的四分区。13 个摘要区分通行关系，不能据此断言已有 13 种建筑原型。

![冻结后的模型选案与另一构思的首个候选](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/continuation/comparison.png)

| 第二轮指标 | I1-C1，递归分区首案 | I2-C2，组团生长首案 | I2-C4，模型选案 |
|---|---:|---:|---:|
| 普通患者往返中位 / 最远，m | 97.31 / 129.93 | 59.44 / 143.16 | 64.02 / 138.28 |
| 员工单程中位，m | 55.65 | 60.14 | 58.38 |
| 员工穿候诊路径数 | 8 | 16 | 11 |
| 直达本科候诊厅的诊室 | 16 / 24 | 21 / 24 | 22 / 24 |
| 三类接近点至对应入户门总长，m | 70.45 | 73.36 | 63.00 |
| 公共环路数 | 1 | 4 | 5 |
| 综合代价，越小越优 | 449.79 | 411.69 | 413.24 |

模型未直接取代价最低的候选，接受患者往返中位数比 I2-C2 多 4.58 m，换取多一间诊室直接通厅、少五条员工穿候诊路径，以及较短的场外接近总长。I2-C4 的最远患者往返却比 I1-C1 多 8.35 m。只看中位数会忽略最不利诊室。选案 86 个空间全部可达，54 个候诊座位，交通面积占 36.55%。员工仍有 11 条路径经过候诊区，洁污路径共享 8 个交通空间。

**图面核对。** I2-C4 的内科位于平面中下部，眼科在右，全科和儿科分居左下、左上。四个科室各有一厅，内科厅的长轴与其他三厅垂直。北侧短翼使整体轮廓占包围盒约 64.9%，I1-C1 约 90.7%。I1-C1 的主通廊与两侧分区通廊相接，多处候诊厅仍服务局部双排。对照[哈灵顿医院门诊医疗楼原图](../../../p-平面标注与数据处理/标注试样/73_哈灵顿医院门诊医疗楼_Harrington%20Hospital%20Medical%20Office%20Building/73_哈灵顿医院门诊医疗楼_原图.jpg)，左下治疗室围绕护士站转折，采血工作区前形成共享等候，右上更衣与二次等候相接。两张生成图的分诊台仍分散在诊区内，尚未形成这种多向工作核心和多层次候诊。案例用途与任务书存在差异，不作同输入效果对比。

### 反馈和完成条件

首段 48 步耗尽。Layout 首次委派达到角色上限，Lead 后续重新委派并取得有效选案。Reviewer 首次判定 revise，程序未发现阻塞性几何问题，但审查者要求拆开不同候选的里程说明，并把该项误交给无选案权限的 Analyst。以原 SQLite 检查点的备份继续同一任务，追加 24 步，同时明确只有 Layout 有权发布选案理由，提示保留已核验的几何。没有更换场地、任务书或算法。模型续办 17 步后完成，Layout 仍选 I2-C4，审查复验通过。前后选案摘要完全一致。

累计使用 65 / 72 步，Lead 12 次、Analyst 10 次、Topology 5 次、Layout 22 次、Reviewer 16 次，共 645,385 tokens。两段运行耗时合计 202.76 秒，未计等待续办的间隔。模型服务错误 0 次，工具拒绝 10 次，含无效读取路径、无效续办引用、客户清单替换和未知组团或房名。两段都返回私密追踪链接。

### 实测纠错

| 模型文字中的问题 | 复核依据 |
|---|---|
| Lead 一处声称实体房 48 间 | 52 行任务书展开后有 68 间实体用房，净面积 1,293 m²，另有 4 厅合计 192 m²。 |
| 多角色把 16.38 m 解释成药房与取药区的共墙长度 | 16.3821 m 是所有跨组团非走廊空间的共墙长度。取 R012-01 和 R013-01 两房边界交集，实测共墙 4.4731 m。 |
| 依据 hall_only_groups 为空，推断没有独立候诊厅 | 该字段只列没有实体房间的纯候诊组团。四科各设一厅，均有对应房间 ID。中央公共空间偏好没有合并这些厅。 |
| 将 I2-C6 的 24 当成厅距门的米数 | 24 是直达本科候诊的诊室数，该候选的厅中心到患者门直线距离中位数为 30.10 m。 |

### 复查入口

原始记录在 [frozen](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/frozen) 与 [continuation](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/continuation)。[两轮复核明细](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/frozen/history-audit.json)逐份校验方案摘要、通行图与独立几何。[冻结比对](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/frozen/source-check.json)表明实模与独立测试归档的 105 个共同文件哈希一致，两个实模阶段源文件一致。[选案复核](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/continuation/audit.json)和[文字核对依据](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/continuation/fact-check.json)与模型原话分别保存。首段和续办的输入、检查点、回执、模型答案和原始错误都保留。

新目录可用 `python -m experiments.layout11.live 新批次 --scale 2 --form skew --seed layout11-live-freeze-20261218 --steps 48` 重建委托并调用模型。原续办参数见 [task.json](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/continuation/task.json)，使用 V2 的 `continue_graph` 与原 thread。重新调用模型可能产生不同决策。仅复核现有交付可用 `python -m experiments.layout11.live_review continuation`，会重写该目录的比较图和 comparison.json，原始回执保留。

## 开发试点　34 间实体用房

缺角地块采用种子 `layout11-live-20261218`，搜索种子为 0。客户给出 34 间房与两处候诊厅，净面积合计 747 m²。患者接近点在南侧。五角色共完成 33 次模型调用，累计 242,613 tokens，用时 77.14 秒，未发生模型服务错误。Analyst 试图重填客户清单、Topology 提交不存在的组团、Layout 和 Reviewer 读取无效路径共触发 6 次工具拒绝，后续均有有效回执。

两项构思都采用组团生长和分散公共空间。第一项希望全科靠南，第二项希望内科靠北。两者各保留四个候选，共五种公共通行图摘要。各自排名第一的候选摘要相同。下表比较模型选案与另一构思排名第一的候选，两者摘要不同。八个候选均通过委托方复核，选案 43 个空间全部可达。

| 指标 | 构思二，模型选择候选 4 | 构思一，候选 1 |
|---|---:|---:|
| 通行图摘要前缀 | e0f59b0f972a | 67058040a19a |
| 患者往返中位 / 最远，m | 60.40 / 99.73 | 35.04 / 43.53 |
| 员工单程中位，m | 35.29 | 42.77 |
| 后勤单程中位，m | 28.18 | 24.17 |
| 两科质心间距，m | 24.63 | 27.93 |
| 交通面积占比 | 35.83% | 34.36% |
| 直达本科候诊厅的诊室 | 12 / 12 | 12 / 12 |
| 员工穿候诊路径数 | 12 | 12 |
| 公共环路数 | 2 | 1 |

打开[双案图](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/pilot/comparison.png)和[真实样本 75](../../../z-MediPlanAgent/workspace/acceptance/layout11/survey/sample-75.png)后，可以看到真实样本中十二间诊室共用伸向侧廊的等候区，辅助用房借另一侧通廊组织。两张生成图均是分科设厅，每厅服务六间诊室。候选 1 两厅方向相互垂直，患者从两科交界处进入。候选 4 两厅平行，入口靠主通廊一端，内科离入口更远。两者都保留了明显的两侧排列，外轮廓占包围盒的比例分别达到 94.9% 和 98.2%。这组结果支持组团方向可以变化，对多样外轮廓的证据很弱。若优先缩短普通就诊路径，应选候选 1。模型选案保留作对照。

### 误读与修订

- Topology 把第二案写成集中共享候诊，实际两案均为 `public=distributed`。Layout 在候选 4 的说明中误用了候选 2 的行程。Reviewer 混淆了构思编号。Lead 虽更正了行程，仍把不同组团房间的共墙长度当成共用走廊面积。
- 试点后将候选按构思分组，保留原始详情并向角色展示精简实测表。选案时校验构思与候选的组合编号，自动绑定该行实测数据。详细委托要求比较两案时，少一个构思或缺一次试算均无法交付。文字判断仍需对照实测复核。

### 归档

本机档案为 [pilot](../../../z-MediPlanAgent/workspace/acceptance/layout11/live/pilot)。input、task、run 保存委托、预算和配置。events、decisions、artifacts 和 SQLite 保留调用、回执与专业成果。issued 为选案，audit 和 comparison 分别记录选案与全部候选的复核结果。试点启动后至首次调用几何工具之前，两份递归分区文件发生过修改，见 runtime-delta.zip 及同名 JSON。试点两项构思都只调用组团生长。用启动快照及差异文件恢复当时的 Layout11 几何源码，按模型发布的原参数离线复放，八个完整方案的哈希逐一相同，见 replay.json。此轮属于开发试点。
