# Layout 02H-H 真实建筑输入审计报告

**指定的 13 号四份原始文件可相互核对，支持保留 200 个 ID 的概念重排。** 室内可用面积、入口精确位置和 7 个室内孤立空间的进出证据仍有局限。任务附图含不同的外轮廓和科室图例，未作为标注几何或尺寸来源。

2026-12-14 · [指定样本](../../../p-平面标注与数据处理/标注试样/13_天津市中心妇产科医院迁址新建工程) · [原始核对结果](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/audit.json) · [标注工具校验](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/validation.log) · [尺寸链](Layout02H-H尺度校准报告.md)

## 版本与接触史

先冻结 [02H-G](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/freeze.json)，再整理 19 号证据，之后读取天津样本。[Git 样本历史](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/input-history.log)查到 dfe1bb3f 的阶段性上传。[历史代码变更检索](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/code-history.log)没有命中指定医院名称。[复核清单](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/provenance.json)补查冻结提交中 A 至 G 的 74 份实验代码、测试及文档，按医院简称、样本前缀和四个文件摘要检索，命中为 0。H1 至 H5 的源图摘要与本图不同。另看过 H2 四庭院底图，其庭院分列主廊两侧，13 号沿门诊翼单列。F、G 的历史样本是 20 号和 19 号。现有记录中未发现 13 号参与 A 至 G 调参的证据。未归档的手工研究无法据此排除。

原说明给出了旧版标注修订经过，引用的外部填写归档在当前工作树中未找到。按定稿保留 S010 停用和 S137、S138 排除，不还原历史空号，不把未知范围并入现有任务面积。实验未得到这两处独立可冻结的障碍轮廓，重排不保证其原位置留空。四份原件只读。

| 文件 | SHA-256 |
| --- | --- |
| JPEG | `9c5e174708dfcd266ec0904a237348871f21e2bcefb4865be2f7713cee07c487` |
| annotation.json | `3dcd075f124df9d6c06467b74b7aeaf1e498e194993bec2746556ad935954c0c` |
| 标注.svg | `d92aa849cd247b36243f6a22e7e7f546b6c40ce8acb61d340762d060603aa2d5` |
| 标注说明.md | `08249a7072bc511363e50bde89ef6606f582a0f607a1b22888b057f8c9ea8253` |

## 空间、通行与图面

[原始参考层](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/reference.json) · [空间台账](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/brief.csv) · [类别映射](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/categories.csv) · [原始关系](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/relations.csv) · [开口逐点距离](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/points.csv) · [通行证据](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/evidence.csv)

原 JPEG 为 2444 × 3260。解析完整 JSON、SVG、说明与图像，逐个检查原 ID、姓名标签、类型、SVG 多边形、开口 ID、所属关系、方向和点位。200 个空间均有名称和有效非重叠轮廓。151 间房、13 个核心、21 个开放空间、7 个功能块、4 个半开放空间及 4 个绿化庭院。普通门诊 94 个、放射 39 个、药房支持 33 个、急诊 29 个、公共服务 3 个、住院支持 2 个。既有 Layout 词表没有同名项时保留原类别并列为未映射。

196 个室内空间含 13 个固定核心。按冻结接口另在 `site.courts` 中保留 4 个带 ID 与名称的固定庭院，未作为室内房间二次计面积。原比例合计 1.00000007，逐项最大归一化差约 5 × 10⁻⁹。所有正式空间在同一台账列出。室内人员图为 189 个节点的主分量加 7 个孤立节点。

- 200 条 access 中 178 条有 181 个定位点，R033、R087、R178 各有两点。180 个门洞，P052 为 R178 的无门开口。3 个点到至少一侧原标注边界距离超过 16 px，分别是 P123、P166、P063。保留证据编号，A 组不能由这些点确认完整门宽。
- 22 条无定位 access 保留原语义。15 条两端为开放空间，另有说明明确写出的 R204 药房内部连续支段，共 16 条连续地面。R055、R142、R202、R205、R206 为半墙、前区或核心概念连接。R068 为卫生间与走道、具体开口未定。这 22 条均无实体门。
- R155、R156、R157 为服务窗口，保留方向，公众止于 S042 或 S043。7 个入口逐个保留接入空间。
- [11 项孤立记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/isolates.csv)中 S093、S117、S169、S190 是庭院。S069、S071、S073、S074、S092、S110、S161 是说明明确记载进出证据不足的室内空间。未认定数据错误，未补人员边。

## 边界与入口修订

按原图室内主体提取[折线外轮廓与固定几何](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/boundary.json)，弧形大厅用实测折线近似。未计入外部车道、台阶、入口遮盖和室外场地。未假设完整柱网或另行绘制结构。固定核心和庭院沿用原轮廓。总范围约 9,406.46 ㎡。参考标注未越过提取外界。

| 入口 | 接入 | 旋转后观测点 px | 最终墙面点 px | 估算偏移 m |
| --- | --- | --- | --- | ---: |
| E001 污物出口 | S004 | 413,1610 | 390.530,1620 | 1.527 |
| E002 放射科医生入口 | S033 | 1019,1593 | 1019,1594 | 0.062 |
| E003 急诊 | S123 | 1926,2040 | 保留 | 0 |
| E004 门诊医生入口 | S154 | 1060,500 | 保留 | 0 |
| E005 门诊 | S043 | 2175,1260 | 保留 | 0 |
| E006 住院 | S041 | 1075,2040 | 998,2040 | 4.780 |
| E007 后勤 | S042 | 1060,946 | 保留 | 0 |

1. [初版](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero/audit/anchors.csv)按最近墙面投影。E006 落在门斗墙角 (1040,2092)，以此点为中心无法沿直墙放置一个完整开口。首测在组织识别时已停止。
2. [第二版](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/revision2/audit/anchors.csv)按原图门斗外排直墙中线修订 E006。E001 标点在核心端部以外，第一次以 0.601 m 留边投影到同一固定核心外墙，满足半门宽，但不满足路径工具的 0.611 m 内退。保留 B2、C2 的失败。
3. [第三版](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/audit/anchors.csv)将固定核心外门留边设为 0.650 m。仅 E001 沿同一墙面再移动约 49 mm。A 与 B3–B6、C3–C6 用此输入。外墙、核心、庭院、任务、关系均未变。实验判断以投影后的外墙位置为条件，E006 和 E001 应优先向设计方核实。

## 盲测隔离

生成程序在读取模块和源码指纹后，只允许打开[任务书](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/blind/brief.json)、[关系](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/blind/topology.json)、[场地](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/blind/site.json)和[语义](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/blind/semantics.json)。可移动房间没有原始轮廓、中心、门点或包围框。该隔离不屏蔽原始房名、功能范围、编号与邻接关系可能提供的方位线索。每版均将输入写入独立源 SQLite 并由 backup 制作[实验副本](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/trial.sqlite3)，评价进程以只读方式逐项核对。正式数据库未打开。
