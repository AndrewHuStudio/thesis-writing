# Layout 02H-G 真实建筑输入审计报告

**19 号可以开展坐标隔离的概念级重排。** 四份原始文件可相互核对，173 个空间无重叠。人员图有 14 个没有人员通行边的节点，64 条关系只有通行语义而没有定位门点。不能以整层几何落位推断所有空间已具备可用入口。

2026-12-14 · 哈尔滨医科大学附属第四医院门诊外科楼一层 · [原始材料](../../../p-平面标注与数据处理/标注试样/19_哈尔滨医科大学附属第四医院门诊外科楼) · [尺寸链校准](Layout02H-G尺度校准报告.md) · [全量核对结果](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/audit.json)

## 1　先冻结，再接触新案例

在读取 19 号图面、说明、空间和门点前，按提交 `e7fbacb5aae51b5b68f55f19d2189ba6e0445462` 保存[冻结清单](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/freeze.json)及[源码归档](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/frozen.zip)。包括实验模块、02H-F 测试和三份报告，共 117 个文件。与上轮交付清单比对时，6 个 Python 文件因工作树换行符改变而字节散列不同，恢复 CRLF 后全部与原摘要一致。未改冻结版生成、门洞、试摆、路线、面积或预算代码。19 号在 02H-F 仅做指纹核对，见[上轮来源记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-f-20261214/audit/provenance.json)。

| 源文件 | SHA-256 |
| --- | --- |
| 原图 JPEG | `c351771b3868d977aff404059cd9c2d144c0a7b6ed94e28aeafe7ee8c2a278df` |
| annotation.json | `42d7ac95ff4baa6ac8d54b6cb7f6b42420a039d4f26b200da0702c8964fdfaa7` |
| 标注.svg | `3e8d5ba069514e09f6e1c9dbcc70737f232ee3ebd079b09aef3fce22ce4ef9b2` |
| 标注说明.md | `243a216253145c8c5439a3677cb262d39e4b9f4d75b4716b9d9c926df182ae61` |

## 2　图面与语义

[取证程序](../../../z-MediPlanAgent/experiments/layout02hg_audit.py)读取整张原图、完整 JSON、SVG 及 383 行说明。SVG 含 305 个带 ID 的组。plan 层向下偏移 122.2 px，仅为排版。图面局部坐标与 JPEG、JSON 同向，不套用 20 号的逆时针旋转。逐一核对空间 ID、名称、类别和多边形，逐点核对开口 ID、类型、双方及所属关系，核对外门圆点。所有多边形有效且面积为正。原比例合计 1.00000004，逐项最大比例差约 5.00 × 10⁻⁹。

[标注工具校验日志](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/source-validation.log)显示 valid 和 names_complete 为真，errors 为空。原说明按概念精度完成房名、范围和主要连通复核。独立工具的 complete 仍为 false，visual_complete 与 connectivity_complete 没有值，不能视为完整工程认证。

- 108 个房间、40 个开放空间、20 个固定交通核心、3 个功能块、2 个半开放收款区。保留 S050 合并入 S061 的结果，未恢复 S141、S174、S175。S114 观察室、S115 集中供氧室、S118 洗白室保留原名。
- 原范围为普通门诊 100、公共服务 46、住院支持 24、儿科 3。未按“儿科”等名称重新分配范围。
- [逐房间数据](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/brief.csv)保留名称、类别、层级、范围及面积。[类别映射](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/categories.csv)以冻结的 02H-F 词表为准。同名对应 14 类，10 类留空。分别为 building_control、medication_preparation、nurse_station、observation、pharmacy、retail_service、service_work_area、triage、vertical_core、vestibule。映射留空时仍保留源代码值。若已有同名专用试摆工具，则独立按其支持条件检查，例如配药用房。功能块不当作单间试摆。

## 3　取界和入口

[独立边界](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/boundary.json)沿图上室内主体取 22 个转折点。上部住院入口、左右侧翼、下部门诊大厅及侧向门斗分别收边。室外平台、雨篷、绿化、楼外凹口及排除的车库入口不计入室内。未识别出有明确证据的闭合内院，外部凹口记录在 external_voids。固定 20 个核心的原多边形，未额外推定全层柱位、结构墙或井道。原标注 S165 与边界相差约一像素宽，未裁切参考标注。

| 入口 | 接入 | 原始点 px | 实验墙面点 px | 偏移 px |
| --- | --- | --- | --- | ---: |
| E01 住院 | S003 | 1201,486 | 1201,482 | 4 |
| E02 VIP 住院 | S006 | 337,714 | 337,708 | 6 |
| E03 东北 | S015 | 1801,720 | 1801,708 | 12 |
| E04 东北侧 | S025 | 2311,842 | 同原点 | 0 |
| E05 东侧中部 | S072 | 2311,1104 | 同原点 | 0 |
| E06 西侧中部 | S120 | 151,1529 | 同原点 | 0 |
| E07 儿科 | S155 | 1801,1860 | 同原点 | 0 |
| E08 西侧门诊 | S160 | 638,2236 | 637,2236 | 1 |
| E09 东侧门诊 | S165 | 1426,2236 | 同原点 | 0 |
| E10 南部西侧出口 | S172 | 538,2630 | 同原点 | 0 |
| E11 南部东侧出口 | S177 | 1426,2740 | 同原点 | 0 |

11 个入口均保留原 ID、类型与接入房间。对 4 个不在当前墙面上的点取最近垂足，见[入口表](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/anchors.csv)。若要求门心逐像素不变，不能认定 11 个入口全部满足。未审查场地、道路或出入口的单向管理。

## 4　关系与开口证据

[原始记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/relations.csv)共 197 条，端点有效，编号唯一。人员可达 181、服务 5、外部入口 11。没有从共墙补出人员通行。117 条有定位通行关系对应 120 个实体门点，R031、R078、R148 各两个。[逐点审核](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/points.csv)中 P055、P056、P100、P101 到至少一侧边界的距离大于 6 px，最大 7 px。原图只有点位，没有完整门宽或开启方向。

| 无定位门点的类型 | 计数 | 用途 |
| --- | ---: | --- |
| 连续开放地面 | 45 | 以相接的公共空间为主，检查共享界面及通行落点。 |
| 已有概念通行 | 17 | 含交通核心、前室、护士站等关联，只有连接语义。几何接触为试验条件。 |
| 具体开口未定 | 2 | R081 商务中心与西翼通道、R082 复印室与西翼通道。保留 access，不生成门，不据此推导公众路径。 |

[首次分类](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/evidence.csv)按层级与关系分为 44、17、3。初筛 E03 到主厅时，S023 入口门厅属于 room 层，R027 因而被标为待核。回读原图约 x=1733–1870、y=816–821 区域，门厅与 S024 横向通道之间只有细轴线，未见延续隔墙或门扇。将其在[复核分类](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/evidence-reviewed.csv)中单列为连续公共地面，保留[初筛记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/prior-screen)。两种读法对应 10/11 与 11/11 个入口的推导接入。该判断不改变生成数据、原关系类型或门点数。64 条无点关系均不进入实体门表。

人员图有 159 个节点的主分量。S004、S032、S033、S036、S056、S057、S089、S105、S106、S114、S128、S133、S137、S138 无人员通行边。包括服务、配套电梯、卫生间、麻药室、观察室和井类，不能把缺边等同于真实封闭。S004 有服务界面，仍缺人员通行证据。

## 5　位置隔离

原始坐标留在[参考层](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/reference.json)，生成器仅可读取[任务书](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/blind/brief.json)、[关系](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/blind/topology.json)、[场地](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/blind/site.json)、[词表](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/blind/semantics.json)。可移动房间没有轮廓、包围盒、中心或开口坐标。保留服务关系方向和门点 ID。生成进程在模块加载和源码取证后启用文件读取白名单。

[独立源数据库](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/audit/source.sqlite3)只装上述输入，使用 SQLite backup 产生[实验副本](../../../z-MediPlanAgent/workspace/acceptance/layout02h-g-20261214/trial.sqlite3)。只读复核四个文档与构造文件逐项一致。未打开正式数据库。合并输入摘要为 `6df15ee448b2807cb566069970f8c8a42d25e3fe4c36f9b553b06ed5001b6be2`。
