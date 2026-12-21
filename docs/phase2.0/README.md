# MediPlan V2 · Phase 2.0

**三案的交通网络和候诊组织确实不同，患者到达、诊疗折返与洁污共线仍是明显短板。** 本轮只验证了设计自由度有所增加。没有一个方案可以直接作为建筑定案，也无法从六张图单独识别 Reviewer 对质量的因果影响。

[打开 16 页设计图册](MediPlan-Phase2.0.pdf) · [上一轮 B 案](../phase1.9/README.md) · [研究索引](../README.md) · [实验代码](../../z-MediPlanAgent/experiments/phase20/)

第 3 页比较交通网络，第 4–6 页为完整首层，第 7–8 页放大入口及诊区，第 9–13 页检查患者、医护、洁污、室外接入和药房交接，第 14–16 页列出同口径数据、成本和独立意见。

## 三个首版都保留了哪些问题

| 原案 | 组织方式 | 从使用者角度读图 |
|---|---|---|
| C10 | 5 组，两科独立候诊，诊区分翼。交通图 16 点、15 边、2 处分支 | 公众要经过承担检验和医护洁污功能的区段。收费与取药跨组，预约就诊室内均程 305.63 m。仅凭功能名称不能判定区域受控。 |
| C11 | 8 组，候诊和诊疗分别成组，多点连接形成环。21 点、21 边、5 处分支 | 大厅近南侧，门却开在背面。从 B1 绕过西翼到门口单程 119.39 m，往返 238.77 m。医护及污物入口都接儿科候诊，40 条医护任务均过境候诊。 |
| C12 | 8 组，两科候诊直接承接诊室，交通链较长。15 点、14 边、1 处分支 | 取药与调剂直通，交接 5.25 m。38/40 条医护任务穿过候诊，污物门接检验区。候诊厅的实际可坐面积仍须扣除过境、排队和门前空间。 |

图中每个非房间的交通或共享空间算一个点，相互敞开的连接算一条边，度数至少 3 算分支。去掉命名后，新三案的图两两不同构。这个证据结合诊室、候诊和药房关系才能说明差异。三案都选 B1 为主入口，组内仍常见平行排列，建模范围没有覆盖所有平面原型。

Reviewer 对 C10、C12 只作有条件评价，对 C11 给出否定意见。三份报告的机器状态均为 `open`，责任依次为 Layout、Layout、Topology。审查意见与复测分开列示。例如 C10 的陪同行程在审查文字中写成 27.00 m，按路径为 24.31 m。C11 的室外绕行也未在审查意见中充分揭示。**三案均未根据这些意见改图。**

## 设计与审查如何分开

- [默认委托](../../z-MediPlanAgent/agents/group_design.py)由 Lead 自主委派 Analyst、Topology、Layout。米制项目默认 `ground_delivery`，`operation=design`、`review=false`。工具列表排除 Reviewer，伪造委派也会被拒绝。发布后结束设计，不按审查分数自动返工。保留显式 `review=true` 的兼容入口，本实验未用。
- 用户需要分析时，向指定楼层版本发起 `floor_review`。Reviewer 独立复测并写报告，不能写平面。只有新的 `operation=revise` 委托才可开始局改，目前支持入口组重排和保护其他组。新版未审时交接返回 `review=null`，显式索要失效报告会被拒绝。
- [新设计入口](../../z-MediPlanAgent/tools/group_brief.py)总是传入 `secondary`，默认为空。[组团生成](../../z-MediPlanAgent/layout_engine/assembly.py)在 0.1 m 网格上排房并旋转组团，沿已有开放界面对接，必要时加连接段。取消预置公共主街、两翼堆叠、外圈工作廊与固定门厅序列。旧数据缺少该字段时保留 Phase 1.9 读图回放。在线实验阻止导入 Layout01–18。
- [门与窗口](../../z-MediPlanAgent/layout_engine/interfaces.py)按用途、共墙长度和门位生成。额外工作门须指明房间，优先使用已有交通面，缺面时才尝试局部工作联系。C10 指定 R031 和 H039，另两案未指定。三案均未用额外工作廊。新案 18 间诊室均为单门，这同样提示需要继续观察模型是否偏爱默认选项。
- 校验委托中的空间和面积、场地、退界、墙柱、重叠、孔洞、连通、门位与指定行程。紧凑程度、邻近关系、共享方式和复核建议另列。求解器仍以主入口侧共享大厅为起点，使用矩形组团、有限接面与最多 52 个中间候选。局部开口宽度、避缝距离等是当前构造条件，不能当作通用建筑规范。窗口排队、人员与推车净空、消防、无障碍、感染控制、采光通风、设备、结构与医疗工艺未做专项核验。新案路径中心线离柱边最小仅 0.039 m。

## 同一 B 案，六份原图

沿用 [B 案中性委托](../../z-MediPlanAgent/experiments/phase19/commission.py)，从 [Phase 1.8 存档](../phase1.8/evidence.zip)读取场地、功能和行程。60 × 80 m，四周退 5 m，接驳点 B1(30, 5)、B2(55, 35)、B3(30, 75)。全科四诊、儿科两诊，50 个房间及两处候诊，保留原面积要求和 44.9 m² 大厅下限。允许在上限内增加面积。C10–C12 全科候诊均按 40 席估算，儿科依次 38、37、36 席，尚未逐席排家具。

[复测](../../z-MediPlanAgent/experiments/phase20/analysis.py)读取 B07、B08、B10 和 C10、C11、C12，保留原始几何，在副本上重算接驳与路径。逐项比对 52 个功能和 69 条行程的角色、编号及停靠顺序。每案含预约 6、现场挂号 6、上楼 1、陪同 4、诊断 2、医护 40、洁物 8、污物 2。以下为每案先算均值再按三案等权汇总。

| 指标 | Phase 1.9 | Phase 2.0 |
|---|---:|---:|
| 外包面积 m² | 2,381.64 | 1,778.62 |
| 功能净面积 m² | 1,101.48 | 1,130.79 |
| 公共及交通占比 | 48.71% | 29.00% |
| 加计两处候诊 | 52.9% | 37.1% |
| 每案兼有公共门及工作门的诊室 | 6 / 6 | 0 / 6 |
| 诊室外墙接触至少 1.5 m，按案列出 | 0、0、0 | 4、4、6 |
| 预约就诊室内均程 m | 116.20 | 218.11 |
| 医护室内均程 m | 69.65 | 42.96 |
| 污物室内均程 m | 7.13 | 40.88 |
| 69 条室内任务等权均程 m | 69.98 | 74.08 |
| 取药至调剂单向交接 m，另测 | 62.83 | 8.18 |
| 16 对洁污任务中室内共线超过 0.1 m，按案列出 | 0、0、0 | 6、16、8 |

[路径计算](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/layout_engine/itinerary.py)按角色可用门点和避柱折线计长，去掉把设计偏好折算成距离的惩罚。服务窗只作办理终点，公众不得穿越普通房间或工作门。室外段按实际进出次数另计，均程没有按人流量加权。[使用统计](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/layout_engine/quality.py)区分同处交通空间、几何共线与过境候诊，不推断同时相遇或感染风险。公共及交通为任务书之外的轴线面积除以总轴线面积，第二种口径把两处候诊一并计入，以观察候诊兼交通的影响。外墙接触未计窗和日照。

## 真实执行及封存

2026-12-21，模型由 tokease 提供，`deepseek-v4.1-flash-1214/bd3`，单次输出上限 9,000 token。未设模型随机种子，设计预算 110 步，单独审查 24 步。关闭 LangSmith，运行入口为 Python CLI。C01–C12 使用同一委托，不向各案指定构型。前三批探索中仅 C01 完成交付，C02、C03、C06、C07、C09 受阻，C04、C05、C08 达步数上限。依次修正结案后的复审提示、服务窗及门的有效面宽、局部工作联系。以同一版本 `8a803f9a` 连续完成的 C10–C12 为正式组，三份全部进入对照。

北京时间 14:46:50.746688 封存三份原案，首个审查于 14:46:58.439205 开始。`freeze.json` 的 SHA-256 为 `2e364bb41911d94653420505fa6d1d1a6f40a8dd6c5ed93cc01aec5ba622d737`。每案核对原库快照、原图 JSON、事件、结果和用量五个文件。设计阶段没有 Reviewer 事件，三案各有四个角色成功工具回执，原库均无审查报告。三个审查各自从快照复制数据库，工具事件仅来自 Reviewer，复测与冻结值一致。后续补充统计显示和局改交接测试，未重做设计或补写原报告。

| 范围 | 请求 | 总 token | 任务秒 |
|---|---:|---:|---:|
| 1.9 三案初交，含审查 | 149 | 1,010,650 | 622.64 |
| 本轮三案设计 | 125 | 817,311 | 473.85 |
| 本轮三案另审 | 19 | 116,044 | 59.38 |
| 本轮三案合计 | 144 | 933,355 | 533.22 |
| 本轮全部 12 次设计加 3 次另审 | 860 | 5,530,378 | 3,714.07 |

任务秒按原始时长累加再舍入，含并发任务，不能当作墙钟耗时。上轮从原始初交计时记录复核，未计局改。本轮包含失败尝试的总额另列。Token 由接口回执汇总，未折算费用。求解器、提示、候诊策略和流程同时变化，不能将用量差或设计差异单独归因于 Reviewer。

## 复验

在 `z-MediPlanAgent/` 的 Python 3.12.7 环境执行。实验使用 NetworkX 3.7、Shapely 2.2、OR-Tools 9.15.6755、LangGraph 1.2.25、ReportLab 5.1.3，制图使用 Windows 微软雅黑。下方记录用于离线还原，逐案校核原测量摘要。该过程无需访问在线模型。

```powershell
python -B -m experiments.phase20.publication --out workspace/temp/phase20.pdf
python -B -m pytest tests/test_frozen_study.py tests/test_design_then_audit.py tests/test_open_plan.py -q
```

本机 `workspace/acceptance/phase20/` 存放私有运行记录。`python -B -m experiments.phase20.analysis` 对原库复测，`experiments.phase20.results.selections()` 校核原件、事件和时间顺序。全量回归使用本地 Phase 1.8 历史回放库，702 项及 26 个子测试通过。补充统计和交接后，七个相关测试文件的 16 项及 5 个子测试通过。公开决策与本机原件核对一致，离线再生成的 16 页逐页比对文字与渲染像素均相同。25 个变更的 Python 文件均通过编译检查，最长 466 行。2,842 条相对文件链接均找到目标，未检查外站或页内锚点。未发布 Rhino 插件，未改前端、Core 或 MediGraph。

重新开展线上实验会调用模型并产生用量。使用独立工作区，保留已有原件。依次以三个新编号执行 `python -B -m experiments.phase20.run design N01`，三案均交付后执行 `python -B -m experiments.phase20.run freeze N01 N02 N03`，再分别执行 `python -B -m experiments.phase20.run audit N01` 等。目录和封存清单采用独占创建，模型输出不保证逐次一致。

下一轮优先把室外可走路径纳入选门比较，检查患者实际经过哪些工作区，并在候诊厅扣除通行和排队后试排座位。用同一生成版本、同一委托做有无审查反馈的配对实验，才能检验自动返工的影响。

<details>
<summary>三份冻结原案的设计决策、原件摘要与十二轮用量</summary>

<!-- replay -->
```json
{
  "freeze": "2026-12-21T06:46:50.746688+00:00",
  "designs": [
{"label":"C10","intent":{"secondary":["R031","H039"],"groups":[{"name":"南入口公共服务带","hubs":[{"name":"中央公共门厅","rooms":["R029","H048","H050","H049","H047","H043","H044","H046","H045"]},{"name":"入口垂直交通厅","rooms":["R028","R027","H051","H052"]}]},{"name":"前部共享医技核心","hubs":[{"name":"公共医技前厅","rooms":["H036","H037","H038","H039"]},{"name":"检验受控段","rooms":["H040","H041","H042"]}]},{"name":"全科诊区","hubs":[{"name":"全科候诊厅","rooms":["R001","R006","R007","R008","R009"]},{"name":"全科诊室区","rooms":["R002","R003","R004","R005"]},{"name":"全科医护与洁污区","rooms":["R010","R011","R012","R013","R014"]}]},{"name":"儿科诊区","hubs":[{"name":"儿科候诊厅","rooms":["R015","R018","R019","R020","R021"]},{"name":"儿科诊室区","rooms":["R016","R017"]},{"name":"儿科医护与洁污区","rooms":["R022","R023","R024","R025","R026"]}]},{"name":"北侧药房与保障组团","hubs":[{"name":"药房服务段","rooms":["R030","R031","R032","R033"]},{"name":"设备保障区","rooms":["R034","R035"]}]}],"direct":[["R033","R032"],["H037","H036"],["R031","R032"]],"near":[["南入口公共服务带","前部共享医技核心"],["南入口公共服务带","全科诊区"],["前部共享医技核心","全科诊区"],["南入口公共服务带","儿科诊区"],["前部共享医技核心","儿科诊区"],["全科诊区","北侧药房与保障组团"],["儿科诊区","北侧药房与保障组团"],["前部共享医技核心","北侧药房与保障组团"]],"first":"南入口公共服务带","main":"B1","staff":"B2","waste":"B3","entries":{}},"seats":{"全科":40,"儿科":38},"changes":{"R001":68.0,"R015":64.6},"control":{"breadth":42,"depth":5.8,"link":3.0,"order":["南入口公共服务带","前部共享医技核心","北侧药房与保障组团","全科诊区","儿科诊区"],"pitch":7.5,"weight":1.0},"assessment":"dc74c179b4a36f85180625c756009e14bc5dc1366e60a34b957e924528af2c97","facts":{"original.sqlite3":"d037778206435c72646ee7216169a82db458d5b8e5a7e1819f68424c69967365","original.json":"b5cfa582dbbcdf1345b2f275d6186a7696db412cec4f9b97919442d485057ee5","events.jsonl":"22cb9587a320d4006ae277211271c0e8bfed74f7fbd1c00d0c40d797d0015f6d","result.json":"4042c26b700898458c6463176ae9886e3c88612e7af19cc168895bd198852b75","usage.jsonl":"f8396f2ea70024045a8748f3b6e9f0c2a03423b90d614dcb089c4368216ded76"},"audit":{"seconds":20.585,"requests":7,"prompt_tokens":36081,"completion_tokens":1546,"total_tokens":37627,"event_hash":"b243e9316374063e422fe9391d791216b9e068984ca26a6327865aa71ec56d00","owner":"layout","status":"open"}},
{"label":"C11","intent":{"secondary":[],"groups":[{"name":"01公共前厅","hubs":[{"name":"首触问询","rooms":["H050","H043","H045","H047"]},{"name":"公共收费界面","rooms":["R029","H048","H049"]}]},{"name":"02全科候诊","hubs":[{"name":"R001","rooms":["R006","R009"]}]},{"name":"03儿科候诊","hubs":[{"name":"R015","rooms":["R018","R021","H044","H046"]}]},{"name":"04全科诊疗","hubs":[{"name":"全科患者支路","rooms":["R002","R003","R004","R005","R007","R008"]},{"name":"全科医护廊","rooms":["R010","R011"]}]},{"name":"05儿科诊疗","hubs":[{"name":"儿科患者支路","rooms":["R016","R017","R019","R020"]},{"name":"儿科医护廊","rooms":["R022","R023"]}]},{"name":"06检验共享","hubs":[{"name":"检验候检廊","rooms":["H036","H037","H038","H039"]},{"name":"检验工作廊","rooms":["H040","H041"]}]},{"name":"07药房转运","hubs":[{"name":"取药与药房","rooms":["R030","R031","R032","R033"]}]},{"name":"08后勤与垂直核","hubs":[{"name":"全科洁污工作廊","rooms":["R012","R013","R014"]},{"name":"儿科洁污工作廊","rooms":["R024","R025","R026"]},{"name":"保障试剂工作廊","rooms":["H042","R034","R035"]},{"name":"公共垂直核","rooms":["R027","R028","H051","H052"]}]}],"direct":[],"near":[["01公共前厅","02全科候诊"],["01公共前厅","03儿科候诊"],["01公共前厅","06检验共享"],["01公共前厅","07药房转运"],["01公共前厅","08后勤与垂直核"],["02全科候诊","04全科诊疗"],["03儿科候诊","05儿科诊疗"],["07药房转运","08后勤与垂直核"],["06检验共享","08后勤与垂直核"]],"first":"01公共前厅","main":"B1","staff":"B3","waste":"B3","entries":{}},"seats":{"全科":40,"儿科":37},"changes":{"R001":68.0,"R013":7.9,"R015":62.9,"R025":7.9},"control":{"breadth":50,"depth":4.8,"link":3.2,"order":["01公共前厅","02全科候诊","04全科诊疗","08后勤与垂直核","07药房转运","03儿科候诊","05儿科诊疗","06检验共享"],"pitch":7.5,"weight":4},"assessment":"085f0ce874268a26002bffca551faecd1cdc5805ca4e0b430b501c95270ac47e","facts":{"original.sqlite3":"61cb7308df364ccae1ffcea1d7c4dfccd074a3c7186a39674523f026da7dae72","original.json":"a149a57b1fb324e8406b76e8e3412636759eec1ff04047bcc8ab0b00a6c4f6ea","events.jsonl":"0e051b6df4864d543a06c49204632f3ce1a09218661692c05bdac60b46bab3fd","result.json":"05b1a8c4bf6d27e0603f34fe80299ab8e704e9d990d1eb84d245349ec631e418","usage.jsonl":"2dd131c9d491bc1b2a05fb1e4156c0b3d357c76138d0cc3b915a308b55480779"},"audit":{"seconds":20.099,"requests":7,"prompt_tokens":46536,"completion_tokens":1699,"total_tokens":48235,"event_hash":"e6f83129f8236cce518f2dedd75d43677eb35da4b628a7295fdd1805ffcf3d63","owner":"layout","status":"open"}},
{"label":"C12","intent":{"secondary":[],"direct":[["R031","R030"],["R031","R032"],["H036","H037"],["H037","H040"],["H040","H041"],["H041","H042"],["R008","R007"]],"entries":{},"first":"公共前厅","groups":[{"hubs":[{"name":"mainLobby","rooms":["R028"]},{"name":"共享前厅","rooms":["H050","H048","H051","H052"]}],"name":"公共前厅"},{"hubs":[{"name":"前台服务","rooms":["R029","H049","H047"]}],"name":"公用前台"},{"hubs":[{"name":"药房窗口","rooms":["R030","R031","R032"]}],"name":"药房"},{"hubs":[{"name":"检验","rooms":["H036","H037","H038","H039","H040","H041","H042"]}],"name":"医技"},{"hubs":[{"name":"R001","rooms":["R002","R003","R004","R005","R006","R007","R008","R009"]},{"name":"全科医护支持","rooms":["R010","R011","R012","R013","R014"]}],"name":"全科"},{"hubs":[{"name":"R015","rooms":["R016","R017","R018","R019","R020","R021"]},{"name":"儿科医护支持","rooms":["R022","R023","R024","R025","R026"]}],"name":"儿科"},{"hubs":[{"name":"公共辅助","rooms":["H043","H044","H045","H046"]}],"name":"辅助"},{"hubs":[{"name":"垂直交通","rooms":["R027"]},{"name":"设备与后勤用房","rooms":["R033","R034","R035"]}],"name":"垂直交通与后勤"}],"main":"B1","near":[["公共前厅","公用前台"],["公共前厅","全科"],["公共前厅","儿科"],["公共前厅","医技"],["公共前厅","药房"],["公共前厅","辅助"],["公共前厅","垂直交通与后勤"],["全科","医技"],["儿科","辅助"]],"staff":"B2","waste":"B3"},"seats":{"全科":40,"儿科":36},"changes":{"R001":68.0,"R015":61.199999999999996},"control":{"order":["公共前厅","公用前台","辅助","医技","全科","儿科","药房","垂直交通与后勤"],"breadth":47,"link":3.4,"depth":5.4,"pitch":7.8,"weight":3},"assessment":"89d0e1b996812dfa70360e129e3855111a4bd278cac470475881f9c881a95f5a","facts":{"original.sqlite3":"44bc9f878869e21cc1fcea51716f41c69b17d7a41f0e4793c107cf01efe29540","original.json":"36ae404cc3905a5c08d965ee4498658fdf13fa4aa48298a524532a6fe481150c","events.jsonl":"39930b7f11d3ad75693e82d68a5444f4cecb6cab825e8d1560d3a208d13a55c3","result.json":"af5e988d0881f9d277db3bff031be6ce57cd268f9b9f9554b03e8f89d7077c9f","usage.jsonl":"a22a149071fdc4862103aa6e18822a24e9841df9dc663e3922355e54c9029d7e"},"audit":{"seconds":18.692,"requests":5,"prompt_tokens":28200,"completion_tokens":1982,"total_tokens":30182,"event_hash":"1e631102f302fa2e9187619a275e66dd70a743be54e37ef375ed36ab589d2341","owner":"topology","status":"open"}}
],
  "runs": [
{"label":"C01","commit":"471bf32b","status":"completed","archived":true,"roles":{"lead":6,"analyst":4,"topology":4,"layout":11},"seconds":119.363,"requests":35,"prompt_tokens":191425,"completion_tokens":11321,"total_tokens":202746},
{"label":"C02","commit":"471bf32b","status":"blocked","archived":false,"roles":{"lead":7,"analyst":3,"topology":5,"layout":13},"seconds":152.736,"requests":41,"prompt_tokens":264070,"completion_tokens":15396,"total_tokens":279466},
{"label":"C03","commit":"471bf32b","status":"blocked","archived":false,"roles":{"lead":9,"analyst":3,"topology":3,"layout":10},"seconds":106.635,"requests":33,"prompt_tokens":188924,"completion_tokens":9855,"total_tokens":198779},
{"label":"C04","commit":"b2070afb","status":"limit_reached","archived":false,"roles":{"lead":11,"analyst":3,"topology":14,"layout":59},"seconds":534.527,"requests":110,"prompt_tokens":685994,"completion_tokens":31171,"total_tokens":717165},
{"label":"C05","commit":"b2070afb","status":"limit_reached","archived":false,"roles":{"lead":9,"analyst":8,"topology":7,"layout":44},"seconds":547.277,"requests":110,"prompt_tokens":654575,"completion_tokens":49031,"total_tokens":703606},
{"label":"C06","commit":"b2070afb","status":"blocked","archived":false,"roles":{"lead":12,"analyst":9,"topology":9,"layout":31},"seconds":428.899,"requests":91,"prompt_tokens":534369,"completion_tokens":29582,"total_tokens":563951},
{"label":"C07","commit":"3dc3ca77","status":"blocked","archived":false,"roles":{"lead":9,"analyst":4,"topology":4,"layout":42},"seconds":402.385,"requests":83,"prompt_tokens":494214,"completion_tokens":27193,"total_tokens":521407},
{"label":"C08","commit":"3dc3ca77","status":"limit_reached","archived":false,"roles":{"lead":7,"analyst":2,"topology":9,"layout":62},"seconds":478.766,"requests":110,"prompt_tokens":709644,"completion_tokens":44828,"total_tokens":754472},
{"label":"C09","commit":"3dc3ca77","status":"blocked","archived":false,"roles":{"lead":14,"analyst":4,"topology":17,"layout":38},"seconds":410.256,"requests":103,"prompt_tokens":614339,"completion_tokens":41092,"total_tokens":655431},
{"label":"C10","commit":"8a803f9a","status":"completed","archived":true,"roles":{"lead":9,"analyst":2,"topology":8,"layout":16},"seconds":167.004,"requests":49,"prompt_tokens":296972,"completion_tokens":15723,"total_tokens":312695},
{"label":"C11","commit":"8a803f9a","status":"completed","archived":true,"roles":{"lead":7,"analyst":3,"topology":4,"layout":13},"seconds":166.339,"requests":41,"prompt_tokens":264698,"completion_tokens":16470,"total_tokens":281168},
{"label":"C12","commit":"8a803f9a","status":"completed","archived":true,"roles":{"lead":6,"analyst":3,"topology":3,"layout":11},"seconds":140.505,"requests":35,"prompt_tokens":207594,"completion_tokens":15854,"total_tokens":223448}
],
  "notes": [
{"title":"诊区分翼，候诊独立","intro":"五个组团分别接入，两科候诊独立成室。医护均程较短，换来患者在收费、诊疗和取药之间的大幅折返。","arrival":"挂号与预约均接中央公共门厅，竖向交通接其后。取药留在另一组，患者完成诊疗后要跨组回到收费点。","consult":"全科候诊独立成室，诊室接另一段。诊区与公共网络在医护及洁污用房一端相接，患者被迫经过后场服务段。","audit_text":"有条件接受为可评审方案。要求核实药房交接、封闭用房的环境条件及洁污相遇的位置，检查实际门宽、候位和运行条件。","limit":"预约患者 305.63 m。检验受控段和医护洁污段承担公众过境。房间名称与实际权限并不一致。"},
{"title":"候诊分组，多点转接","intro":"候诊与诊疗分别成组，转接点多，外轮廓较紧凑。主入口绕行，医护与污物入口都接儿科候诊。","arrival":"首触问询与收费界面分段。大厅位置接近南侧，但实际门向背面开启，场地接入比房间排列更需要优先调整。","consult":"全科候诊单独成组，诊区内部另分患者支路与医护廊。医护和污物经儿科候诊接入，分段未实现全程隔离。","audit_text":"不通过。建议复核前厅的问询与收费排队空间，错开窗口队列并检查轮椅回转。门厅是否足够仍需结合实际人数与家具核算。","limit":"主门单程室外 119.39 m。16 对洁污行程均出现共线。两项均需在下一次设计中复核。"},
{"title":"候诊兼作诊室前厅","intro":"两科诊室直接开向各自候诊。药房直通，南侧接近短，医护与公众大量共用候诊空间。","arrival":"共享前厅承担预约及部分竖向换乘。挂号收费另入公用前台，取药经另一支路办理。","consult":"R001 直接承接诊室开门，减少重复分配交通面积。候诊厅同时承担通行，实际座位应扣除诊室门前与过境空间后复核。","audit_text":"提出有条件保留。东侧员工入口落在儿科支持区，北侧污物门进入检验空间，建议检查医护接入与污物出口，验证门禁和高峰期使用。","limit":"40 条医护任务有 38 条过境候诊。取药与调剂之间有专用直通门，缩短了工作人员的交接路径。"}
]
}
```

</details>
