# MediPlan 本机精简与整层接入复核

**2026-12-26　离线复核　｜　清理完成，新增整层通过 0 / 3。** 第一阶段净减 133 行。第二阶段修复了同墙多门排布、求解门位丢失和回修移出入口范围的问题。最后一次实跑共 17 轮，16 轮没有在原预算内求得结果，80 房有 1 轮判定当前候选不可行。三档都停在整层坐标生成之前，未完成面积、无用途闭孔、柱网、净宽和四类实际行程的整层验收。

固定拓扑另有独立限制。按同科室候诊、办公和诊室逐一核查，91 间诊室均能在关系图上从医护入口经办公区到达，但离开办公区后均需经过候诊。只移动墙、转动房组或增加计算时间，无法增加允许医护通行的连接。这个发现不能用来解释求解器的全部超时。

[193 房局部门位](images/193-detail.png) · [193 房局部全景](images/193-joint.png) · [80 房局部](images/80-joint.png) · [46 房原组团回修](images/46-refit.png) · [既有 v11 中心厅回归图](images/46-v11.png)

## 一　可恢复的清理

以 main 的 `43a70ab58c0713fa16d6d86896d4ff2060536f37` 和动手时的实际工作树为准。初始已有 175 条状态，含论文、代理、求解、实验和 13 个已删除的 campus 脚本。保留原有修改，没有还原、暂存、提交或推送。先核对[已有 GCN 实验](../../../m-MediGraph/experiments/codex-gcn-organization-1226/REPORT.md)、[独立 Layout 实验](../codex-layout-independent-1226/REPORT.md)、根目录与 V2 协作规则，再检查入口、注册、嵌套和动态导入、配置、旧项目访问、测试及实验。静态清单覆盖 1186 个 Python 源文件。文件恢复以[初始清单](../../workspace/acceptance/codex-cleanup-1226/baseline.json)和同目录 `before/<相对路径>.txt` 为准，避免把用户已有改动还原成 HEAD。仅删除下表中一个文件，删除前核实绝对路径在 V2 根内，未执行递归删除。

| 位置 | 清理依据及仍生效的调用 |
| --- | --- |
| `layout_engine/concept_refit.py` | 删除 73 行。未发现入口、字符串导入、导出、注册或实验调用。现用 `concept_design → concept_solver → cold_floor.refit → edge_refit.revise` 并复核柱网与度量。Git 对象 `7a400977280b302c2f1a1774ebc1a8d818c1281c` 可独立恢复。 |
| `study.internal_edges` | 删除 7 行。变更 `c9d5c3cb` 已改由 `redesign_check` 核验同构、保护和移动范围。 |
| `tools/layout_tools.py` | 净减 30 行。变更 `a9063338` 已移除工厂入口，四角色图排除旧测量注册。删除废弃工厂、私有注册集合和未消费的反馈注册。保留实验直调。 |
| `tools/traffic_sections.snapshot` | 减 23 行。组团与规模任务走 `traffic_design.context → traffic_draft.summary`。历史版本编辑、合并、校验仍在。 |
| `site_capacity` 和临床索引 | 合并两处相同遮挡计算，减 4 行。将科室索引的同一份纯逻辑移到 `clinical09`，保留原导入名。合计增 1 行，消除几何层反向依赖 tools。 |
| `tests/test_courtyard_bridge.py` | 原失败 `test_only_design_semantics_pass_through` 可复现。真实 `score_instances` 按关键字传 `package` 给 `_hierarchical`。仅让替身显式接收并断言模型、包及特征协议，增加 3 行。 |

已核对 `mediplan.__getattr__ → agents.general`、`group_project` 分派、`studio → application_configuration` 和四角色图。保留历史复现实验 `layout18/repair.py`、原工作树未跟踪且无充分替代证据的 `capacity_refinement.release_projection`、模型清单动态加载模块、源标注、训练证据及三种对照。未修改论文、Core、正式默认、模型文件或配置。

**模型与入口。** 两组模型清单核对 20 + 30 项。离线调用 legacy-74/1、hierarchical-165-47/1 的 Frequency、MLP、GCN 和 query-path-153-47-12/1 的 GCN，共 7 次。正式三种方法另用 6 个实例、15 对、预算 6、种子 20261207 比较单次和批量结果，逐项相同。默认仍为 legacy-74/1 Frequency。前次组织研究 GCN 31.86、匹配的 MLP 31.37、关闭传播 31.92，尚不能据此认定传播有独立优势。本次没有重训。详见[清理检查点及数值](checkpoints/01.json)。

## 二　整层失败位置和定向修复

实际任务从 `agents.layer_design / brief_design / commission_design` 进入 `study_ground_floor → layer_search.solve → regional_portfolio.solve_portfolios → capacity_refinement._refine → site_capacity._allocate`。粗分配仅有近似结果时，旧流程跳过确定性窗口，向米制求解传入互相够不到的房组。46 房首轮到达厅东端只到 47.8 m，按污物入口容差和承接空间最大跨度至少要到 56.3 m，提示差 8.5 m。调整初值，保留真实入口锚点和容差。

1. 在现有 CP 中联合考虑同侧可用长度、实际门中心区间、同墙多门间距、入口净空和房组旋转。两扇 1.6 m 门在 3.5 m 墙上原先误通过，修复后拒绝，4.1 m 墙可落两门。7.3 m 墙上的四门按已求出的中心落图，仍执行净空检查。46 房同一局部姿态上，实切中心偏离求解值从 12/18 降至 0/18。检查点 02 的 31 条含非开口关系，实际开口为 27 处。
2. 对 `site-capacity/1` 的完整近似分配，从原剩余米制预算中取至多四分之一，联立入口和公共骨架、同一科室的候诊与办公、结构方向和已有姿态。局部只选一组服务关系作为起点。复用 `connected_seeds` 接回其他候选，仅当不匹配接口数下降才采用。全层的全部变量仍可移动，所有必选关系照常检查。未指定房列、槽位或房间坐标，未增加求解器或轮次。
3. 整层有姿态时，`original_state` 只按已验证候选恢复编号，冻结前在原复核预算内试放基准柱网并检查门位。失败则释放冻结，保留可移动初值。**三档本次均在宏观求解阶段返回，未进入整层冻结前检查。** 独立局部复核不代替这一步。
4. `edge_refit` 和 `floor_check` 在移动墙时保留入口窗口和交通空间保护。46 房局部污物门横坐标从越界的 80.3 m 调到 81.7 m，允许下界 81.62 m。按[原房组](images/46-joint.png)复核，未分配面积 70.68 → 40.56 ㎡，六处减到一处。[临时单间分组试验](images/46-projected-refit.png)为 19.52 ㎡，对应检查点 07。两种分组都未通过，不填空、不改名为庭院。

### 同任务对照

以先前离线回放批次 10 为基准。04、06、08 分别在改动后调用真实入口。各档的输入摘要、拓扑摘要、模型、种子逐档一致。表中接口数是 08 首轮同一提示在接回其他房组前后的比较，指方位或有效接面不匹配。它既不等于最终缺门数，也不构成无解证明。

| 输入 / 先验 / 种子 | 原轮数 | 首轮不匹配接口 | 局部房间 / 含交通节点 | 核实开口 | 局部未分配面积 | 08 整层状态，与基准相同 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [46](checkpoints/08-46.json) / none / 11 | 5 + 5 | 15 → 7 | 11 / 20 | 27 / 27 | 70.68 ㎡ | 10 UNKNOWN |
| [80](checkpoints/08-80.json) / Frequency / 20260407 | 5 | 37 → 13 | 7 / 16 | 19 / 19 | 122.96 ㎡ | 4 UNKNOWN，1 INFEASIBLE |
| [193](checkpoints/08-193.json) / Frequency / 17 | 2 | 56 → 34 | 15 / 24 | 28 / 28 | 4.83 ㎡ | 2 UNKNOWN |

06 与 08 的首轮局部坐标、入口及接面区间逐项相同。局部柱网分别试了 10、4、10 组，均未得到可验收的柱位。46 房基准支承不可行，80 房在 (44.0, 51.0) m、193 房在 (65.5, 45.7333) m 找不到墙柱。局部开口含入口，核对时只计入实际开口与验证 ID 的交集。未通过柱网时不报告柱后净宽和行程长度。

**可回修范围。** 在 `partition.joint_macro.capacity_refinement.repair_scope` 中固定第一端，仅计算第二端满足当前接面所需的位移。46 房 `L26/D01` 涉及 `ped / _D_0`，若保留南面，第二端 y 移 −4.5 m，x 移 48.8 至 54.1 m。80 房 `L14/DX01` 涉及 `DXG / _scan0_0`，东面 x 移 12.2 m，y 移 −27.7 至 −23.1 m。193 房 `L6/local0_public_0` 涉及 `hall / region/19`，北面 y 移 −1.7 m，x 移 42.0 至 52.2 m。这些区间尚未扣除其他障碍，宜同时释放两端姿态重选相邻关系，不能直接平移施工。详见[08 联合对照](checkpoints/08.json)。

## 三　门与行程

按角色、可通行门和获准的中转空间分别建图。门诊患者禁止经过受控区，窗口只能作为服务终点，共墙不作为门。后侧独立路径检查要求医护从独立入口经本科办公或工作房到诊室，中途避开患者交通空间，不约定每间诊室门数。46 房使用任务书通用 clinical 类型中名称含“诊室”的房间，另两档按 consultation。46 房第二个候选另查，不重复计入 91 间。

| 任务 | 患者经候诊到诊室 | 医护经办公到诊室 | 办公至诊室避开候诊 | 四类任务可达，依次为患者、医护、清洁后勤、污物 |
| --- | ---: | ---: | ---: | --- |
| 46 房 | 6/6 | 6/6 | 0/6 | 7、2、1、1 条行程 |
| 80 房 | 5/5 | 5/5 | 0/5 | 5、4、1、1 条行程 |
| 193 房 | 80/80 | 80/80 | 0/80 | 143、193、21、10 项到达要求 |

以上只核对固定必选开口图，未发现患者获准穿行受控空间。下列例子才有实际门中心，均来自局部坐标，仍待柱网复核。只从建筑门位起算。[角色记录](../../workspace/acceptance/codex-cleanup-1226/routes.json)和[193 房门位记录](../../workspace/acceptance/codex-cleanup-1226/193-joint.json)保留逐段证据。

- 患者从主入口经大厅、候诊、内科公共廊到诊室 `s7:01`。依次通过 `gate/main → L14/s6:01 → L15/local1_public_0 → L16/s7:01`，门中心为 (69.7, 41.8)、(63.5, 64.5)、(73.0, 65.7)、(84.2, 63.5) m。
- 医护由 `gate/staff → L29/local1_staff → L32/s16:01` 到办公，门中心为 (58.7, 93.0)、(62.3, 81.8)、(67.6, 84.1) m。去诊室需原路退过 L32、L29，再经 `L3/hall` (61.4, 64.5) m 进入大厅，随后与患者共用 L14、L15、L16。办公侧未形成可通行的后侧连接。
- 46 房走 `B08 → staffN → arrive → west → B01 → B02`。80 房走 `IM07 → BK_STAFF → HALL → MAINW → IMH → IM01 → IM02`。两者也回到公共侧。

建议下一次单独放开**科室层面的医护通行关系**，由业务确定哪些诊室组可共用受控工作廊，在患者图中禁止通行。保持本次输入作固定对照，单独比较后侧可达率、患者误入、柱网和整层通过率。本轮没有擅改拓扑。

## 四　验收与复核

- [第一阶段](../../workspace/acceptance/codex-cleanup-1226/after-main.log)通过 310 项及 12 个子测试。[最终回归](../../workspace/acceptance/codex-cleanup-1226/final-regression.log)覆盖 56 个测试文件，通过 320 项及 12 个子测试。包括四角色正常创建与编辑、旧项目导入隔离、联合求解、候选编号、实门、入口和回修。四角色使用脚本化代理与真实工具，不调用付费模型。未运行全仓全部测试。
- 两项旧档案检查未通过，未计入绿色回归。`test_phase19_replay.py` 缺 `docs/phase1.9/README.md`，`test_frozen_study.py` 收集阶段缺 `docs/phase1.8/evidence.zip`。独立回读缓存的 5 份原始回执均对应，2 份编辑移动清单一致。当前复核仅 3/5 与原判定一致，B07、B10 柱中心退距 0.16 m，小于当前 0.18 m。保留旧证据和断言。见[前测](../../workspace/acceptance/codex-cleanup-1226/pre.log)与[清理后检查](../../workspace/acceptance/codex-cleanup-1226/after-cleanup.log)。
- [原 v11 中心厅](../../workspace/acceptance/codex-cleanup-1226/final-v11-readback.json)的 5 份回读与清理阶段逐项相同，各含 46 房、67 个开口、未分配面积 0 ㎡、最小直通净带 2.4 m，原验收无错误。各自 11 条任务行程均可回读。按新增的独立后侧诊断，旧例同样不能避开候诊。保留原成功口径。
- 复跑时从 V2 根用本地虚拟环境执行 `python -B experiments/codex-cleanup-1226/review_receivers.py 46 <新批次名>`，80 和 193 分别运行。选未用批次名以保留证据。该入口沿用独立实验的离线回放及禁网设置。无参数时复核批次 06 的局部图。角色复核脚本为 `routes.py`。本地原始回执在 `workspace/acceptance/codex-cleanup-1226` 下。
- 未发布、未推送、未调用外部付费接口、未操作当前 Rhino。未进行生产安装、热加载或当前 Rhino 验收。根规则引用的旧版发布规则文件在当前工作树缺失，本次按委托限定为本地实验。未改变 Git 或模型默认设置。

### 本次 Python 文件行数

以开始时实际字节为基准，含空行和注释。[逐文件哈希与行数](../../workspace/acceptance/codex-cleanup-1226/final-lines.json)记录 23 条路径。清理阶段 10 个文件 1931 行变为 9 个文件 1798 行，生产代码 −136 行、测试 +3 行。几何阶段生产代码 +400 行。全程生产代码净增 264 行、测试 +176 行、实验 +404 行，合计 +844 行，最长 540 行。下表“清理后”对未涉及第一阶段的文件沿用起始行数。

| 相对 V2 根的路径 | 起始 | 清理后 | 最终 | 净变化 |
| --- | ---: | ---: | ---: | ---: |
| `experiments/codex-cleanup-1226/review_receivers.py` | 0 | 0 | 147 | +147 |
| `experiments/codex-cleanup-1226/routes.py` | 0 | 0 | 257 | +257 |
| `layout_engine/capacity_refinement.py` | 251 | 251 | 278 | +27 |
| `layout_engine/clinical09.py` | 82 | 135 | 135 | +53 |
| `layout_engine/concept_refit.py` | 73 | 0 | 0 | -73 |
| `layout_engine/coordination_graph.py` | 465 | 465 | 485 | +20 |
| `layout_engine/edge_refit.py` | 303 | 303 | 315 | +12 |
| `layout_engine/fit_detail.py` | 144 | 144 | 151 | +7 |
| `layout_engine/floor_check.py` | 102 | 102 | 102 | +0 |
| `layout_engine/joint_search.py` | 199 | 199 | 199 | +0 |
| `layout_engine/layer_search.py` | 540 | 540 | 540 | +0 |
| `layout_engine/post_grid.py` | 126 | 126 | 126 | +0 |
| `layout_engine/receiver_fronts.py` | 0 | 0 | 62 | +62 |
| `layout_engine/receiver_projection.py` | 0 | 0 | 255 | +255 |
| `layout_engine/regional_portfolio.py` | 209 | 209 | 226 | +17 |
| `layout_engine/site_capacity.py` | 473 | 469 | 469 | -4 |
| `layout_engine/study.py` | 121 | 114 | 114 | -7 |
| `tests/test_courtyard_bridge.py` | 23 | 26 | 26 | +3 |
| `tests/test_joint_receivers.py` | 0 | 0 | 173 | +173 |
| `tools/campus_patterns.py` | 156 | 134 | 134 | -22 |
| `tools/care09.py` | 160 | 130 | 130 | -30 |
| `tools/layout_tools.py` | 362 | 332 | 332 | -30 |
| `tools/traffic_sections.py` | 282 | 259 | 259 | -23 |

按原换行编码检查，未引入行尾空白。默认 `git diff --check` 将既有 CRLF 文件的回车报告为空白，涉及 coordination_graph、edge_refit、layer_search。仅本次检查用 `git -c core.whitespace=cr-at-eol diff --check` 通过，未转换原有换行。

[起点](checkpoints/00.json) · [清理](checkpoints/01.json) · [局部探测](checkpoints/02.json) · [门面约束](checkpoints/03.json) · [首次联调](checkpoints/04.json) · [门中心传递](checkpoints/05.json) · [局部对照](checkpoints/06.json) · [回修窗口](checkpoints/07.json) · [整层终测](checkpoints/08.json) · [文件与验收核对](checkpoints/09.json)
