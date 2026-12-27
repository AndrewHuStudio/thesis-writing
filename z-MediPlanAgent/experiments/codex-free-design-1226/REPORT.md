# 16 间房的设计自由度复核

**同一局部委托得到三张通过基本几何与临床检查、墙体和公共主干均不同的平面。证据限于离线实验。正式 Layout 默认路径未修复，正式发布仍被阻挡。** 三张来自本轮两次实现迭代的实际候选及其复核，单次从零运行稳定产出三张的能力未证实。没有运行 193 房。

## 先看实图和验收

| 实际坐标与图 | 生成种子 | 净面积合计 / 外墙计入后面积 ㎡ | 门洞 / 柱 | 全墙接触边 / 纯房间边 | 公共主干独立环 | 诊室长轴 东西 / 南北 / 方形 | 最远候诊出口到诊室门 m |
|---|---:|---:|---:|---:|---:|---:|---:|
| [图一](accepted/1/plan.png) · [坐标及复核](accepted/1/plan.json) | 17 | 352.32 / 594.26 | 29 / 21 | 42 / 16 | 1 | 5 / 0 / 1 | 14.97 |
| [图二](accepted/2/plan.png) · [坐标及复核](accepted/2/plan.json) | 19 | 345.31 / 704.39 | 30 / 21 | 42 / 17 | 0 | 3 / 3 / 0 | 11.45 |
| [图三](accepted/3/plan.png) · [坐标及复核](accepted/3/plan.json) | 3046 | 344.22 / 691.01 | 32 / 15 | 41 / 13 | 2 | 3 / 3 / 0 | 13.87 |

净面积合计只计 16 项房间。三图各核实 39、40、42 条关系，含本轮生成的额外开口，不能作为同一分母的完成率。四对原始共墙、两处受控工作门、六项医护共享诊疗段、五个原始入口及七条行程逐项核实。全量房表见 rooms，几何和实际门表见 plan，净面积偏差、柱网、开口净宽、通行净带、角色和室内折线见 audit。外部接驳只核实来向、退线及可达，不计行程。

[逐对比较](accepted/comparison.json)从实际共墙构图，去掉房号后做精确同构检验。全部接触、仅保留至少 1.2 m 的接触、只看房间、仅看患者门网、再去掉诊室等末端并压缩普通二度交通点，三对都非同构。按同一旋转或镜像对候诊至六间诊室的方位、共墙和分支做归一，三对均不同。质心对齐并取八种朝向最大轮廓交并比为 0.623、0.445、0.454。图一仍有五间诊室沿同一长边集中，图二、三仍有重复房列，不能据此证明已摆脱所有线性组织偏好。

## 合同及失败证据

[冻结输入](frozen.json)从仓库《片区综合医院建筑设计任务书》首层 M、I 表直接提取。内科六诊室及一套分诊、候诊、处置、医办、洁物、污物，另取一台 DR、控制、候检及登记。M08 与 M06 的工作门和处置另设患者门有原文依据。影像控制工作门、两组接诊与候诊共墙、共享诊疗接入、短边、目标面积 ±12%、东侧影像步行入口及北侧分口均为本次局部试验条件。原 100 × 54 m 整层范围仅作局部可建域，没有改变整层委托。未按完整影像科、整院、设备防护、候诊座席、推床、消防或法定合规验收。

工作区基线 43a70ab5。mediplan.py、layout_engine/layer_search.py、front_options.py、coordination_graph.py 等已有修改，agents/commission_design.py、tools/commission_contract.py 和 commission_floor.py 等已存在且未跟踪。关键接缝均在现有工作中，且变更会把编译时的 must 改成可选关系。为保留原合同、用户改动和既有保护，本轮没有覆盖或删除生产文件。

1. mediplan.mediplan → agents.commission_design.runtime → program_ground_floor → consult_access → organize_ground_floor → study_ground_floor。entry.py 以离线脚本提交决策，实际执行 LangGraph、Store、授权和回执。[默认预检](preflight/registration.json)没有求解。[原版显式 occupied-cells/1](baseline/registration.json)实际调用 layer_search.solve，两轮均 INFEASIBLE。错误核心分别涉及候检接分配段与登记共墙、医办接诊疗段与处置共墙。此结论只针对当轮候选。初次严格测试 0/3，M08/M06 的共墙也没有编译为另行要求的工作门。多加项目级 whole_design 会误走 tools/architect.scope_organization 的 intent 字段并抛 KeyError，本次沿用 test_commission_contract 的详表入口。
2. compile_project 保存原房号、面积、角色、来向，required 仅指至少 1.2 m 共墙。organize 绑定服务组、节点、public_links、入口和 clinical_routes。commission_floor.compile_floor 取首个 hall 作通行候诊，按清单顺序将 short + 0.5 累积到 2 × 7.8 m 切组，多房只接一个 local。traffic_intent.decode_graph 将派生开口提升为 must。24 个节点、14 个宏观对象、40 条关系已在求解前形成。固定 compact、axis=0 及 7.8 m 参考柱距存在于概念输入，不能推称每个字段在该分支都强制生效。
3. layer_search.solve 将该委托的宏观时额给公共及受控骨架。front_options.inventory 在局部限定尺度、接面组合和 first=True，多个接收点最多截取 12 组接面模式。两轮通常各留一个局部候选，原版实际内科两组都只取下标 0，影像第二轮才扩到 0–3。coordination_graph.coordinate 让单房及公共空间移动，多房组选局部库存的旋转、反射和平移。另一路普通项目的 packing.split/materialize 确有单侧或双侧共进深分配，不是本次详表调用。brief09 的 structure11 及 contacts11b/decisions13 开关保持原状。

## 实际替代与局限

[注册复核](accepted/registration.json)只在实验进程内替代 study 动态导入的 layer_search.solve。原编译图留作对照，从同版组织重新读取房间、真实入口、共墙、受控工作门和临床合同。relations.sample 以随机分组提出临床接入，给每个房间不同接面机会。embed.solve_positions 先嵌入多接触节点，再联合加入末端，半米网格粗排，polish.repair 按分米协调墙位，portals.resolve 联合避让门点。复用 orthogonal、shared_wall、fit_detail.cuts、post_grid、review_with_grid、building_review.audit、clinical_witness 和 passage_errors。结构支点可沿墙调节，参考柱距仍沿用原 7.8 m。搜索仍受矩形、接触顺序、局部相对方向及短环填充的限制。没有固定房列数、房号坐标或形态库。

阶段性结果见 [phase1](phase1/comparison.json)、[connected](connected/comparison.json)、[候选来源与精调记录](accepted/lineage.json)。每版三个注册批次种子 17、18、19，每批四个子样本按 1009 递增，每个分得 2 个 CP 确定性时间单位，沿用原两轮各 4 的全局总额。每次改机制后重测，未提高单批额度。柱网和正式复核另外执行。初版仅 17 通过。修正工作间不能充当穿行通道后有 17 和 3046 通过。19 原为 715.532 ㎡超限，用该样本余量扣除外墙并联合调整门端，降至 704.39 ㎡，保留原上限 705.094 ㎡。

finish.finalize 只读取本次注册产生的候选，按绑定核验并去重。distribute 仅在已有公共共墙上尝试能减少转检或同团队绕行的开口，重新审查实际门与柱。主干差异部分来自这一步，不能归功于粗排。图一新增主厅至影像候检的联系，图二对应墙段不足，图三新增次厅至诊区候诊和两诊疗段间的联系。未发布 floor_layout，role_id_geometry_compiler 仍在，未调用正式 LLM、付费接口或 Rhino，未部署。

## 串行对照与到达复核

[同一起点对照](counter/results.json)以图一为起点，固定合同、拓扑、种子 17 和精调时额。离线 A 提高到达厅短边权重，B 提高候诊至各诊室中心距离权重，free 不加此两项。A 比 free 改动 8 个矩形、8 处门点，主次厅连续净宽仍为 4.363 和 3.863 m，未证实目标达成。B 改动 14 个矩形、18 处门点，平均候诊出口至诊室门由 7.512 降到 6.277 m，转检复诊全程由 107.030 增至 114.495 m。仅证明在已有候选上改变几何，未证明智能体自主决策或从零生成能力。

[入口和 DR](access.json)按服务范围结合原厅面积下限计算。主次入口净开口 3.0 / 2.4 m，次入口由原合同 1.6 m 提高。三图主厅净面积分别约 40.7、43.8、39.4 ㎡，次厅约 24.4、23.6、35.6 ㎡。均有门宽范围内向内 3 m 的无柱落地及至少两个患者去向。DR 从本科候检进入，登记与候检共墙，控制室有受控门，不从入口厅直接进机房。未验证实际峰时容量与大型设备运输。部分医护至控制室的路线较长且借用公共交通。

## 110 张历史标注的去向

- 只读核对 m-MediGraph/datasets 的 110 张、105 个来源，10,523 个节点有像素多边形，10,375 项有相对面积，0 项有核实的米制面积。没有把像素换成米。
- 正式详表调用 group_brief.forecast → medigraph.score_instances，默认 Frequency / legacy-74 产生语义候选。此次设 none，未做推理。consult 提供候选，organize 保存 review，compile_floor 没有消费 review，soft 为空。compile_project 调用 dimensions 时历史表为空。其他分支的 clinical.reference、campus_patterns 和 layout12.priors 等不能算到这条路径。hierarchical 与 query-path 包为可选研究路径，未在本轮运行。
- [本轮统计](history.json)取组织实验 fold0.train 与正式 88/10/12 划分中训练集的交集，50 张、49 源、5,030 房，核对 150 个输入散列。只用无量纲相对面积、形态和组织连通代理。粗排用类型长宽比软代价。[同图开关复算](counter/history_switch.json)关闭均为 0，开启后偏差分为 0.4431、0.4769、0.4317。相对面积和度数参与复算，未证明改善选案或训练效果。

## 复核与代码范围

在 z-MediPlanAgent 使用 .venv Python，PYTHONPATH 加入项目与本实验目录。pytest -p no:cacheprovider 指向本目录 test_freedom.py，默认 5 通过，含镜像副本和删工作门反例。FREEDOM_BATCH=baseline 可复现原两项红灯。原 test_commission_contract、test_clinical_routes、test_role_access_audit、test_delivery12、test_handoff11、test_contacts11b 共 28 通过。未跑全仓回归。finish.py 从保留的本轮回执复核，counter.py 和 access.py 依次复验。run.py 新批次名可另跑当前实现，限时求解不保证重现开发中间版。

本次只在实验目录写入。物理行数为 commission 83、entry 78、relations 120、embed 248、polish 147、portals 74、trial 36、run 54、finish 132、verify 216、compare 314、history 139、counter 107、access 71、test_freedom 78。删除了本轮未被调用的 grow.py 和临时诊断入口，生产代码未删。

46 / 80 / 193 只做静态适用性判断。单看房间对已有 1,035 / 3,160 / 18,528 对，还未计入口及通行节点。当前实现仅覆盖矩形域、共享诊疗路径和有限的后勤入口，不支持真实服务窗口和任意多后场。没有依据切换生产默认，也未做大规模实际求解。建议先在委托接口中分开声明工作门、共墙和可选接入，再用新合同盲测单次成图率，并约束后场绕行及重复房列。
