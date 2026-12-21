# Layout 02H-I 真实建筑输入审计

09 号满足归一化重排的输入要求，缺少独立的水平尺寸复核，外轮廓与个别原标注空间也有明显差异。按指定目录开展实验，附图没有进入生成器。

## 样本与追溯

来源为 `p-平面标注与数据处理/标注试样/09_深圳大学学府医院`。目录 JPEG 为 3260 × 2444，和消息中的 866 × 567 示意图不同。完整读取原图、annotation.json、标注.svg 和标注说明.md。以 JSON 的原生像素为坐标，向右为正 X，向下为正 Y。SVG 的 plan 组整体下移 125 px，核对组内多边形与圆点时不叠加画布偏移。按标注工具运行的[校验记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/validation.log)只确认数据有效及名称完整，未确认视觉和通行证据齐全。

在冻结版本 Layout 02H 源码、报告中检索医院名称、样本前缀和四份文件摘要，未命中。记录了早期轮廓来源，不能排除未归档的使用。四份原件 SHA-256、检索文件和历史边界见[来源清单](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/provenance.json)。保留[参考副本](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/reference.json)，不修改原件。

## 空间与轮廓

[逐空间账本](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/brief.csv)共 237 行，含 179 个房间、35 个开放空间、15 个核心、6 个景观、1 个功能块和 1 个半开放空间。ID、名称、类别及多边形与 SVG 一致。237 个多边形均有效。面积按 231 个非景观空间的原像素多边形计算，总和 2,576,281.85 px²。原始比例合计 0.99999995，最大比例差小于 0.00000001。原图有约 0.4682 px² 的微小交叠，见[明细](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/overlap.csv)。

人工依据扫描图提取外墙，沿曲线取折点，剔除外部接近区，保留折口。该边界不是自动识别结果，也没有结构柱的独立证据。[轮廓、核心和绿化](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/boundary.json)保留实际顶点。外框 3,048,358.61 px²，扣除固定核心和绿化后为 2,608,813.00 px²。A 组有 13 个多边形部分落在描边外，合并约 64,342.11 px²。最大两项为急诊大厅 S056 的 51,642.19 和影像区南侧通道 S036 的 10,295.34 px²。外廊、入口灰空间与室内的分界需要原建筑资料确认。不裁短原空间，也不扩大边界来消除差值。参见[审计结果](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/audit.json)。

| 固定对象 | 图面判读与处理 |
| --- | --- |
| S048 | 北部中央梯形绿化，保留两条斜边，顶盖待核 |
| S066 | 急诊内院，收分的七点轮廓，按原多边形避让 |
| S153 | 两扶梯之间的开放绿化，不能判作露天庭院 |
| S173 | 西南诊疗排之间的长矩形内院 |
| S209 | 儿科翼与交通核心旁的内院 |
| S236 | 南部中央梯形绿化，边线与北段各自提取，顶盖待核 |

六处景观共 281,634.66 px²，固定且不分配人员通行边。另有 S079、S083、S164、S170 四处管井和 S193 辅助用房无人员边。前两处保留原标注名“官井”，按 building_services 处理，检修面、竖向对位均未核实。S193 保留原所属普通门诊范围。主通行分量 226 个空间，另有 11 个孤点。[逐项依据](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/isolates.csv)与[景观清单](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/landscape.csv)单列。

## 功能及通行证据

普通门诊 105、急诊 38、儿科 38、体检 34、公共服务 22。影像和药房的房间保留原有类别、范围和关系。17 个原类别在现有语义表中没有直接映射，保留源值，见[语义表](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/categories.csv)。按拓扑与面积识别组团，名称不会生成额外关系。

* 317 条原关系中有 309 条 access。273 条有定位证据，共 280 个标记，含 276 个门和 4 个无门开口。点位核对 SVG 元素、端点、类别与坐标。原图点不提供净宽、开启方向和通行净空证据。
* 36 条未定位 access 中，25 条两端均为开放空间，按连续地面假设检查。其余 10 条只检验概念接口，R091 为 S148 与 S150 之间的未定位开口，保留未知。均不画门扇。开放连续的分类是实验推导，不是新增原始标注。
* 四条 service 保留方向，S098、S099 对 S151，S078 对 S056，S155 对 S154。公众路径结束于对应大厅侧。S155 与 S154 另有 R294，单独保留为概念连接。
* 四个外门按编号保留。E01、E02 从图面标记投影到可容纳完整开口的曲线折段，分别偏移 51.72、22.47 px。E03、E04 均接 S197，在同一外墙上保留两个不同锚点。定位偏移不能解释成已核实的施工门位。

[关系原表](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/relations.csv) · [分类](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/evidence.csv) · [点位及边界距离](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/points.csv) · [原始和投影入口](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/audit/anchors.csv)

## 盲输入隔离

[四份净化输入](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/blind)仅含语义、原始 ID、面积、关系、开口编号、外墙、固定核心、固定景观和入口。可移动房间的坐标、内门点位及原始 SVG 不进入构造进程。独立建立 [SQLite 副本](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/trial.sqlite3)，评价时只读核对四份文档。构造进程沿用 F 的读取白名单。[文件及组合摘要](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/input_hashes.json)用于核对全部槽位。
