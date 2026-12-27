# 完整组织数据新训练：三方法分组回顾性比较

## 结论
组织信息对Frequency的候选召回有可复现的正向增益，MLP总体仍是三个研究模型中较可靠的预测方案，现有GCN层级传播没有增益、反而降低召回。本轮不支持将GCN强制投入Topology。局部医疗平面可推进工程接口验证，但不能宣称本研究训练结果已改善实际布局质量。

## 1 数据与预登记
110张原案例，完整候选expanded_complete_candidate视图 10,355真实室内节点、10,474审定正关系、10,843审定负对、893,535未知、914,852无向候选。全部按空间ID与原冻结正负关系逐例验证。该纳入视图来自现有平面整理，不能声称独立前瞻纳入；未知未被当作负标签。旧10374节点视图与本轮新mask不同，采用同一新mask重跑基线，不能简单对比旧训练归因。

五外折每折22张，每次训练66、验证22、外折22，105独立来源组不跨折，原固定分组复用。三固定seed20261207/08/09，训练15轮、hidden64、Adam .001，验证微召回择轮、同分最早。全部135条实际训练/评价完成。外折无调参，仍是已研究数据回顾性分组，不是新独立盲测。

三输入条件：B原设计代理+训练来源历史形态；H新分层设计代理（v2字面候选明确不等真值、训练来源统计组织规模/角色组成，训练逐组留一、验证/外折train-only，实际房间边及虚拟业务层级）；O已知原SVG历史区域条件（仅原SVG独立成员，未输入由实际门、weighted_local_paths或同实际访问锚点得出的新目标group/接口；回顾性）。历史训练来源的组织候选可由成品派生，仅作为训练历史统计，不能推断目标真实布局。没有真实任务书先验测试，H属于历史房间库存的设计代理。

各输入域三方法共享可用特征、固定真实候选池、同预算，Frequency使用二值分层回退支持>=8；MLP和GCN参数/对称解码匹配，GCN唯一新增传播。H、O虚拟节点独立于真实候选；真实房间特征已编码同组/区域/角色成员、近邻成员用途集合，确保Frequency/MLP也看到同一组织信息。图本身不能将语义关系当作门。GCN关闭图传播同权重负控另计。

## 2 主要结果（固定N候选，均值±种子SD，百分点）
来源宏召回对每来源等权。AP为外折宏平均，仅在已审定正负对计算，不是全候选精度。已审定候选Precision只在选中的已知对计算，未知单列。
|条件|方法|微召回%|来源宏召回%|AP%|已知候选Precision%|未知候选%|
|---|---|---:|---:|---:|---:|---:|
|B|Frequency|7.16±0|18.94|84.57|77.36|90.64|
|B|MLP|11.27±0.46|24.87|87.14|85.17|86.61|
|B|GCN|11.19±0.25|23.92|87.55|85.56|86.77|
|H|Frequency|9.77±0|21.36|86.48|83.54|88.17|
|H|MLP|11.42±0.28|24.94|88.07|84.12|86.27|
|H|GCN|8.86±0.44|18.41|85.32|81.52|89.01|
|O|Frequency|9.86±0|21.25|86.12|83.15|88.00|
|O|MLP|11.75±0.23|25.35|86.19|83.42|85.75|
|O|GCN|8.95±0.13|18.99|85.01|82.28|88.99|

|条件|方法|已知二值Precision%|Recall%|F1%|A微召回%|B微召回%|C微召回%|
|---|---|---:|---:|---:|---:|---:|---:|
|B|Frequency|77.18|86.79|80.83|3.81|11.00|28.64|
|B|MLP|75.12|92.48|82.30|7.12|18.76|33.71|
|B|GCN|74.02|93.29|81.94|7.27|18.67|31.76|
|H|Frequency|76.77|87.22|80.86|6.65|13.71|29.25|
|H|MLP|72.96|93.91|81.65|7.49|17.91|33.55|
|H|GCN|69.36|93.24|79.01|5.61|15.18|25.68|
|O|Frequency|76.80|86.27|80.40|6.18|16.11|30.38|
|O|MLP|73.91|93.81|82.08|7.14|21.23|34.83|
|O|GCN|68.66|90.56|77.08|5.41|16.09|26.96|

H比B微召回Frequency +2.61个百分点；MLP +0.15；GCN -2.33。105来源配对bootstrap（固定种子、2000次、每来源先对seed平均）的H-B宏召回差：Frequency +2.42pp 95%百分位区间[+0.72,+4.56]；MLP +0.07[-0.88,+1.00]；GCN -5.50[-7.82,-3.35]。H的GCN-MLP -6.53pp[-8.95,-4.28]。样本历史重复研究且模型训练源共享，区间描述此数据回顾差异，不是前瞻泛化保证。三seed离散度不是置信区间。

## 3 传播机制与覆盖
B真实房间边683，539/10355有边，37空图。H真实房间边1505，1090有边、17空图；另1598虚拟节点，含层级总边11775（绝不计作真实房间连接）。O新增原SVG历史区域成员2970，1944虚拟节点、14751总边，实际房间边不变1505。H 1784个字面分区提议未经真实任务书确认，不能作为已审定真值。上一轮该自动候选和既有分区回顾匹配率仅65.28%。H已训练GCN关闭传播（同权重）微召回10.86%，开启8.86%；O关闭10.56%，开启8.95%。说明该聚合机制对排序不利，可能原因是虚拟节点汇集大量同功能房间造成同质化，仍须下一独立实验验证，不能宣称已定位为唯一原因。

A规模大，H MLP 7.49%及GCN5.61%；C分别33.55%、25.68%。大型空间粒度、群组歧义、候选规模才是重要挑战。未知比例极高，不能将全部未核验边概括为错误；同时固定候选召回仍偏低、不能替代硬规则。

## 4 工程接入建议（只读代码核对，未改生产）
实际代码存在模型默认不一致：tools/topology_gcn.py 的 prediction_receipt/predict_access_tool 中 DEFAULT_MODEL="Frequency"，tools/medigraph.py 的 score_instances 默认Frequency并指向 experiments/phase09-independent/frozen；但独立设计路径 tools/group_brief.py:program 的非spatial分支 forecast(rooms, model="GCN")，spatial分支 tools/spatial_advice.py:predict 默认 model="GCN"，会附加FOY/SPINE规划节点。应先统一显式可配置方法，不能默认将本轮虚拟/规划意图当作真实房间预测候选。新实验检查点未打包成旧冻结入口格式，**不能直接切换 MEDIPLAN_PREDICTION_RUN**。

建议先做非生产局部方案的适配与验证：
1. Analyst（tools/group_brief.py:program、tools/topology_prediction_inputs.py:brief_prediction_inputs）：从前期真实项目条件确认房间ID、用途、科室/业务组实例、共享/专属服务、入口和流线；明确未知的业务组候选待确认，不从名称虚构实体。向Topology输出版本化、带来源的 program group + historical shape/organization statistics。历史数据仅训练源统计或案例供设计者参考，已知成品区域O不能冒充前置输入。
2. Topology（tools/topology_gcn.py:prediction_receipt、screen_separation）：新增研究 adapter 返回独立字段 hypothesized_groups、membership_evidence、semantic_service_relations、candidate_access_scores、hard_requirements、unknowns；Frequency优先排序作为轻量证据，MLP对照/可选，GCN仅研究。保持必达/禁止直接通行、共享检查、患者/医护/洁污需求独立于概率。screen_separation 已能阻断确认分隔，任何新评分不能覆盖。软关系只给候选优先和组团协作，不自动变成access。
3. 组织与形制（tools/group_brief.py:organize，tools/organization11.py:compile_structure，layout_engine/floor_concept.py:compile_mass/massing/resolve，layout_engine/coordination_graph.py:coordinate）：从训练源提取类型组合、组团规模比例、共享候诊和医技服务的统计区间；允许任务和边界约束下多种形制（集中、医疗街、庭院、多中心等），作为候选/偏好而非固定模板。公共骨架、组团与入口需要专业授权和几何反复协同。不能用当前连通排序实验声称形制已经学习成功。
4. Layout交接（tools/group_design.py:generate/handoff，tools/layout_contract.py:prepare_layout_input/check_layout_spaces/validate_layout）：交真实room ID、明确组团与面积区间、公共骨架/入口、必须连通/禁止连接、服务/支持关系及可调候选；虚拟节点仅组织对象，不进入几何房间。现有合同明确每实例恰有一个空间，opening只能对应正式access或入口；因此需保留审定硬关系，再由Layout决定几何并检查空间组织、流线/面积/设备及结构约束。先用18–40房间局部案例，对照相同任务和种子验证组团/形制多样性、入口、主公共服务、医护与污物流线、真实通行、状态持久化，再扩展组合规模。此轮只完成离线训练，未实施生产接入或布局验收。

## 5 复现与验收
本地目录 organization-v1-training；PROTOCOL、experiment.py、aggregate.py、chart.py、readback_qa.py、qa02、run01。每折27条、共135实际记录的模型/预测/保存日志、依赖与输入SHA保留；run01/summary.json 包含所有seed、fold、source、class、AP/precision/recall/F1及统计。独立readback复核135检查点及预测哈希、所有同行候选/标签/真实ID完全一致，914852候选；自行从归档排序重算微召回最大差2.78e-17。实际5折QA、真实几何/组织污染扰动、同权重identity与MLP等价、端点交换均通过。未用收费服务、未修改生产、旧冻结数据、原论文、未commit/push。

