# MediPlan Layout 02A 确定性几何校验与平面可视化验收报告

Layout 02A 交付了独立运行的平面校验器和 SVG 导出。程序从空间多边形与实际开口重建通行，按正式任务书及第 4 版就绪拓扑给出带位置、实测值和判据的证据。正式设计委派保持关闭。下一阶段可用同一校验器比较不同生成算法的实际图件。 [Layout 开发方案](Layout开发方案.md)

## 1. 运行入口与成果

| 接口 | 用途 |
| --- | --- |
| `audit_layout(store, candidate, criteria=…)` | 测量生成器提供的候选 JSON，保留其 SHA-256 和正式上游修订号。 |
| `audit_layout(store, revision=…)` | 测量当前有效的 `floor_layout` 修订，保留几何修订号和同一输入摘要。 |
| `render_svg(layout, report, flow_ids=…)` | 输出用地、可建范围、空间与孔洞、开口和入口接近点。可叠加所选正式流线路径，并标出共墙上缺失门洞的位置。报告摘要与输入几何须一致。 |
| `python -m tools.layout_geometry` | 从只读 SQLite 源快照读取正式输入，输出 `audit.json` 和 `plan.svg`。退出码 0 表示适用的可执行检查通过，1 表示有阻塞问题并保存两个诊断产物，2 表示契约、来源或计算错误。 |

复用 Layout 01 的 Schema、实例身份和来源核验，候选中的不合法开口作为检查问题返回。上游任务书和拓扑继续使用现有 Store，结果写到独立文件，便于生成器和 Reviewer 复验。Core、正式发布权限和 Studio 调度保持原有配置。 [契约](../../../z-MediPlanAgent/tools/layout_contract.py) · [校验器](../../../z-MediPlanAgent/tools/layout_geometry/audit.py) · [SVG](../../../z-MediPlanAgent/tools/layout_geometry/svg.py) · [命令行](../../../z-MediPlanAgent/tools/layout_geometry/__main__.py)

## 2. 计算口径

| 检查项 | 判定与证据 |
| --- | --- |
| 有效性与空间尺寸 | 用 Shapely/GEOS 检查自交、退化、孔洞归属等拓扑条件。无效多边形保留顶点和原因，并从相关路径检查中排除。面积扣除孔洞，另存实测周长、范围及最小面积外接矩形的长短边。外接短边用于筛查与显式尺寸比较，内部最窄处另用通行证据核验。 |
| 任务书面积与场地 | 按实例对照任务书单间净面积并记录差额、来源状态。净面积目标偏差记为提示，有明确上下限的数值规则按相应优先级判定。分别计算用地面积、可建区域并集及空间占用并集。通过完整多边形覆盖核对越界及退线外面积，保留差集坐标。总建筑面积目标与面积实测一同保留，带墙体的总建筑面积待后续测量。 |
| 重叠与共墙 | 用 `STRtree` 筛选可能相交的对象，再算真实交集面积或边界交集长度。相叠空间不计为有效共墙。角点与缝隙不产生共墙，概念邻接记录实际共墙的实例对，概念近邻记录多边形最小边界距离。成组邻接只报告测到的实例及覆盖范围。 |
| 实际开口与外部接近 | 内部开口必须由正式实例 `access` 授权，并完全位于两个空间的真实公共边界。记录开口段与实测长度，排除禁直通、偏离、重复或与第三空间冲突的开口。外部门洞在建筑占用范围外露边界，且室外接近点与其所在的可通行室外地面属于同一可达部分。封闭庭院中的开口不能接通院外入口。 |
| 指定入口、经由与流线 | 从有效门洞重建通行图。入口分配逐项限制入口集合和可穿越实例，保留已到达和未到达对象。对每条正式流线和 `via` 实例序列，在实际多边形内求可见路径并记录折点、门洞 ID 和分段距离。流线端点为入口时，另外核验外部接近。患者、员工等不同类型的已构造路径可量测相交位置和共用长度。 |
| 可明确执行的专业条件 | 可注入带来源的面积上下限、外接短边、开口段最小宽度、最小共墙长度、最大几何间距和指定流线通行宽度。宽度检查筛选满足阈值的开口，并在中间空间寻找圆盘中心路径，用原始边界复核整线的最小净距。外接短边已不足或无足宽开口可明确判失败。复杂转角找不到可复核路径时记录未核实，保留阻断空间、门洞和阈值。 |

长度和面积比较容差分别为 `1e-6 m` 和 `1e-6 m²`。位置、共墙与覆盖关系使用原始有效多边形，无自动吸附或几何修补。可见图的零宽路径和圆盘通行证明分别报告。路径长度以室内代表点和门洞中点为基础，圆盘测试覆盖有序路径的中间空间和内部开口，临床设备转弯、净门宽、门扇、消防、临床运营及容量需专门输入和验收。共用长度仅指计算出的见证路径，自由文本条文与项目条件仍需专业确认。 [Shapely 覆盖判定](https://shapely.readthedocs.io/en/stable/reference/shapely.covers.html) · [Shapely 空间索引](https://shapely.readthedocs.io/en/stable/strtree.html) · [GEOS 数值精度](https://libgeos.org/usage/faq/#robustness) · [CGAL 可见性资料](https://doc.cgal.org/latest/Visibility_2/index.html) · [W3C SVG 填充规则](https://www.w3.org/TR/SVG2/painting.html#FillRuleProperty)

## 3. 规则来源与复现

数值规则使用 JSON 数组。 `source.kind` 可为 `brief_requirement`、`topology_constraint` 或 `test_assumption`。前两种必须引用当前正式成果中存在的 ID，规则回执保留该源条目。必需或硬性数值规则未通过或缺少可复核证据时，会阻塞本次校验。偏好和试验条件超限记为提示。阈值和量化范围由调用方明确录入，工具保留原条文供专业复核。

```json
[
  {
    "id": "test_door_width",
    "kind": "opening_min_width_m",
    "target_ids": ["to_exam"],
    "threshold": 0.8,
    "source": {
      "kind": "test_assumption",
      "id": "controlled_fixture",
      "reference": "仅用于校验示例开口段长度"
    }
  }
]
```

从 `z-MediPlanAgent/` 使用现有虚拟环境执行。切换到 `candidate-missing-opening.json` 可复现报告中的缺门反例。

```powershell
$sample = 'workspace/acceptance/layout02a-20261211/examples'
./.venv/Scripts/python.exe -m tools.layout_geometry --db "$sample/project.sqlite3" --candidate "$sample/candidate.json" --flow patients --output-dir "workspace/temp/layout02a-replay"
./.venv/Scripts/python.exe -m pytest -q tests/test_layout_geometry.py
```

## 4. 验收结果

使用工作区基线 `e1ee6a9d`、Python 3.12.7、Shapely 2.2.0 和 GEOS 3.14.1。离线验收的坐标由测试人工给定，正式任务书与拓扑通过项目契约写入隔离 SQLite。同一候选用 CLI 生成报告和图件，两张 SVG 已用无界面浏览器渲染并检查。模型调用数为 0。 [测试源码](../../../z-MediPlanAgent/tests/test_layout_geometry.py)

| 情形 | 回执与观察 |
| --- | --- |
| 正常平面 | 两个外部入口、四个空间，候诊内设置 1 m² 孔洞。净面积实测分别为 12、11、18 和 14 m²，室内点路径绕开孔洞。指定入口均可达，患者和员工的见证路径分别长 7.12 m 和 11.14 m，共用 1.58 m。CLI 返回 0。 [JSON](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/examples/checked/audit.json) · [SVG](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/examples/checked/plan.svg) · [预览图](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/examples/checked/plan-preview.png) |
| 缺失必要开口 | 删除候诊至诊室开口，4 m 共墙保留，两侧仍分别有入口。程序拒绝缺失的正式直接通行，标记受影响的患者、员工和经由路径，并在 SVG 上标记共墙。CLI 返回 1。 [JSON](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/examples/missing_opening/audit.json) · [SVG](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/examples/missing_opening/plan.svg) · [预览图](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/examples/missing_opening/plan-preview.png) |
| 尺度、边界和异常 | 验证斜向多边形、孔洞、退线、越界、重叠、自交、退化、点接触、仅 `1e-8 m` 的缝隙、错位开口、重复和禁通开口、封闭庭院、错入口与未登记的数值来源。窄空间真实外接短边为 0.75 m，在测试设定的 1.2 m 圆盘条件下失败，室内零宽路径依然成立。转角案例核对了整段路径的实际净距。 |
| 自动化与 CLI | Layout 相关测试 45 项通过。全量通过 191 项测试和 21 个子测试。验证当前成果修订和失效保护、CLI 原库字节未改动、报告与图件匹配及非法参数返回 2。 [专项测试](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/pytest-focused.txt) · [全量回归](../../../z-MediPlanAgent/workspace/acceptance/layout02a-20261211/pytest-full.txt) |

## 5. 下一阶段

Layout 02B 可先用 10、11 实例的正式拓扑比较简化矩形布置与多骨架布置，再用 35 实例检验入口约束、求解预算和验收性能。阶段 02A 中已建立的校验 JSON、SVG 和实测路径作为同一评价入口。三份联合验收拓扑的实际几何候选和求解性能本阶段未测。下一阶段应分别记录首次合格时间、失败位置及错误类型，再据真实几何确定是否增加求解器或细化交通模型。
