# 门诊首层医护接入与区域联合试排

**没有完整通过的新平面。** 三档任务的图谱都补上了从本科办公到诊室、避开患者候诊的可走关系，合计从 **0/91 到 91/91**。四组同房号局部试排的实际开口和柱后路径从 **0/13 到 13/13**。其余 78 间诊室没有新坐标可核实。原预算下旧图、新图各 17 轮，整层都未返回坐标。局部的未分配面积还增加了。

[逐房名单与通行路径，共 319 间](rooms.csv) · [整层逐轮对照](checkpoints/08.json) · [局部实测](checkpoints/04.json) · [最终核验与文件增减](checkpoints/09.json)

## 原始任务与对照口径

本机离线复核于 2026-12-26 完成。检出起点为 `43a70ab`，保留运行前工作区改动。按原始 SQLite 的项目、任务书、首层组织及调用参数复现。旧组直接读冻结组织，新组仅在原 Topology 调用上增加有依据的科室工作侧选择。两组均通过正式注册的 Layout 工具，从空坐标求解。没有把既有平面的门位、尺寸或图形用于构思。

|房数|注册分支|原预测|Layout 种子|总面积预算 m²|局部预算|轮次|
|---:|---|---|---:|---:|---:|---:|
|46|layers06|none|11|1450–2550|0.32|2 个变体各 5 轮|
|80|brief09 / decisions13|Frequency|20260407|1500–2500|0.32|5|
|193|commission09|Frequency|17|3109–7208.1655|0.12|2|

三个任务共同使用 `site-capacity/1`，原 `global=4`、`macro=4`。80 房保留 `structure11`、`contacts11b=rank`、`programme-area/1`。193 房由原控制器给出种子。两份 Frequency 预测回执的种子均为 20261207，检查点摘要以 `ea96fb7d76dd` 开头，未重跑预测或修改模型。控制参数、逐轮区域种子、原始库及输入 SHA-256 见 [01](checkpoints/01.json)、[08](checkpoints/08.json) 和各单次检查点。

在同一版本重放组织，旧图的 80 房有 `prior_receipt` 与绑定差异，193 房有 `inference_provenance` 与绑定差异。旧组始终保留原回执。当前工具重编的所有旧图与冻结输入编译结果一致。当前工具的新旧决策只差 `clinical_routes` 和绑定。房表、任务条件、场地、总面积和原有各房尺寸约束逐项相等。新图新增通道占用原预算。详见 [旧组重放](rebuild-control.log)、[当次选择](inputs/80-new.json) 和 [最终复核](verification.log)。

## 图谱为何漏掉医护接入

1. 分层入口 `agents.layer_design.organize` 和 80 房 `agents.brief_design.design_decisions → tools.decisions13.proposal → agents.coop_design.publish` 最终由 `tools.layered_program.expand` 编译。原来的 `through` 给诊室安排患者侧入口，`care09.assemble` 的工作侧联系把内部房间接上后场。两者之间没有要求本科办公绕开候诊去诊室。
2. 193 房 `tools.commission_contract.organize → tools.commission_floor.compile_floor` 优先为可接诊的房间安排公共侧。办公与诊室各自可达，窗口工作关系也没有提供二者之间的工作门。患者门可授权医护同行，原先的端点可达与经办公检查因而都能通过。
3. 并行的通行图工具 `tools.traffic_design.organize` 经 `traffic_draft.compile_graph` 与 `traffic_intent.bind_brief` 处理需求。旧后备分支将未识别的关系解释为门，且可能凭包含医护角色的公共门满足工作门。这是独立的接口漏洞。原任务书的枚举已限制输入，三次正式首层并未通过该分支把墙变成门。现在只认明示的通行模式与匹配的角色集合，建议开口不能满足必选工作门。
4. `layout_engine.receiver_projection.joint_hint` 原来把共墙、窗口纳入最短接入路径，能选到错误的几何提示。现在按声明的候诊和办公选科，保留真实角色路径上的组团。通行路径只走门、敞口与入口。普通未分类老图仍可按物理接面数量选取接收空间。原 `coordination_graph.coordinate` 已分开处理共墙和开口，`capacity_refinement` 继续按原预算消费提示，二者无需另写求解入口。

### 本轮选择与职责

`cases.choose` 只读本次委托的科室、房号和临床分类，离线给出显式设计选择，经注册工具参数校验。这次验证了智能体能调用的正式接口，没有测试语言模型自主作出这些决定的比例。四份 Topology 提示和 `docs/development.md` 已同步。

- 46 房内科、外科、儿科各两间诊室。80 房内科和外科各两间。各科从工作侧以医护门接入本科候诊之后的分配段，患者从候诊进入，不能反向进办公。两档各新增 3、2 个分配段，沿用同类通道短边 2.4 m、面积 12–100 m² 的范围。
- 193 房内科、眼科、儿科、外科、骨科、全科、皮肤科、神经内科、口腔科、耳鼻喉科各八间。复用已有工作廊和 20 个分配段，每科用两个受控接面。保留原有患者门。
- 80 房耳鼻喉科只有 ENT02 一间诊室。本轮试验 ENT06 的独立工作门，患者仍经 ENT01。此选择是设计假设，不能从诊室数量推出通用双门要求。

`tools.clinical_routes.bind_routes/apply_routes` 校验同科服务范围和依据，登记 `source`、`basis`、`mode`、`level`。`must` 才落实所选工作接入，`prefer` 仅复核。未传参数的原图可照旧编译。范围、权限或候诊接入不成立时，退给 Topology 并指明房号。反馈修订会比较临床选择。共墙、邻近、服务关系、模型分数和传递窗都不能给人授予通行。

`layout_engine.clinical_routes.clinical_witness` 分两段复核入口到本科目的地，再到诊室。医护不借患者候诊、清洁或污物段。独立模式全段走工作侧，共享模式只在本科诊疗分配段与患者相遇。`traffic_review.review` 用实际验证过的开口再查一次，冲突门和重复编号不作通行证据。

|图谱指标|46 房|80 房|193 房|合计|
|---|---:|---:|---:|---:|
|患者经本科候诊，旧和新|6/6|5/5|80/80|91/91|
|医护经办公可达，旧和新|6/6|5/5|80/80|91/91|
|办公到诊室避开候诊，旧 → 新|0 → 6|0 → 5|0 → 80|0 → 91|
|从医护入口避候诊且不借办公穿行，新|2|0|80|82/91|
|经办公后完全独立，新|0|1|0|1/91|
|必选门，旧 → 新|56 → 62|91 → 96|209 → 229|356 → 387|
|敞口 / 建筑入口 / 传递窗，旧和新|5 / 4 / 2|12 / 4 / 3|45 / 5 / 3|62 / 13 / 8|

91 条路径中 90 条受控共享。办公在该指标中是医护先到达的工作目的地。若不允许先到办公，另有 9 间不能从入口直接避候诊到达。未发现患者进入受控内部的路径。

按患者、医护、清洁、污物顺序，46 房原任务行程 7 / 2 / 1 / 1，80 房 5 / 4 / 1 / 1，两版全部图上连通。193 房有 143 / 193 / 21 / 10 个按用途推导的可达目标，两版全部到达。该任务没有提交完整临床访问序列，仍保留 `clinical_route_validation` 和五入口合同的 `role_id_geometry_compiler` 阻断。逐房详见 [rooms.csv](rooms.csv)、[原始任务与角色证据](inputs/) 和 [新旧图逐段路径](routes/)。CSV 中患、医、洁、污表示图上入口可达或相应列的局部实测，窗口终点单列，空白实测表示未覆盖。

## 四组同数据局部试排

[193 房内科共享路径图](local/joint.png) · [80 房耳鼻喉科独立门图](local/independent.png) · [46 房共享路径图](local/shared.png) · [早期局部基准图](local/baseline.png)

以下每行只比较同一组房号。单元格中的数值按旧图 → 新图排列。开口数含实际外门和敞口，所有列入的开口均逐一通过核验。净宽是柱后最小直通带，未分配面积按该局部围合计算。

|组团与房号|实门避候诊|核验开口|柱数|直通带 m|未分配 m²|
|---|---:|---:|---:|---:|---:|
|[46 内科](local/verified/46.json) B01、B08、B02–03|0 → 2|12 → 14|19 → 15|2.52 → 2.80|11.34 → 24.34|
|[80 内科](local/verified/80.json) IM01、IM07、IM02–03|0 → 2|16 → 18|19 → 23|3.12 → 2.60|3.93 → 21.00|
|[80 耳鼻喉科](local/verified/80-ent.json) ENT01、ENT06、ENT02|0 → 1|15 → 16|21 → 19|3.12 → 2.734|62.55 → 65.00|
|[193 内科](local/verified/193.json) s6:01、s16:01、s7:01–08|0 → 8|22 → 24|28 → 37|2.72 → 2.52|103.72 → 239.19|

**如何得到这些坐标。** `local/probe.py` 从实际编译图保留同科房号、工作廊、公共接入段和所有场地入口，去掉未纳入的其他组团。两组共用边界、面积预算、原房间尺寸、入口锚点、柱距和种子，逐对核对 `common_sha256`。局部空间放开为单体，用 `coordinate → assemble → check_posts / passage_errors → traffic_review.review` 重求，未沿用整层固定组团坐标。两版实际门位可以移动，均按原柱距限制锚点偏移。每对的 `placement.boxes`、`changed_axes_m`、`assembled.plan`、`walks` 可交叉检查。

初次[自由试排](local/pairs.log)中 80 内科和 193 内科的新图返回 UNKNOWN。最终对照为**有条件的局部可行性试验**，两侧相同求解预算 1.1。80 房两组指定前后场接入面，在原面积带内预留 0.13 m² 柱占用后按实柱复测。193 房试验两段平行诊廊，先放接入核心并扣除已用预算。46 房不指定朝向。条件只用于局部试验，均未写回正式任务或整层求解。

- 46 房 B02 轴线包围盒从 `[83.3,13.9,88.8,19.6]` 变为 `[50.6,56.9,56.6,60.6]` 米。新图 B08 经 `_consult_B01` 到 B02，穿过 (53.7,52.9)、(54.6,56.9) 两处门中心，室内折线 10.227 米。旧图同一对房间须经候诊。
- 80 房 ENT06 至 ENT02 的独立门中心为 (42.8,38.5)，室内折线 5.968 米。193 房 s16:01 经工作廊、第一诊廊到 s7:01 穿过三处门，折线 21.267 米。折线是可走示例，未证明最短距离或全程扫掠净空。
- [八次独立回读](local/readback-final.log)复核 21 间实际房间。两版患者经候诊、医护经办公均为 13/13，新版 12 条受控共享、1 条独立。局部边界与退线、外门、柱网、直通带和各房净面积复核通过。清洁、污物仅从各自建筑门位核到接收段，没有穿行上述诊疗房间。未覆盖的终点不能计为已完成。
- 四对均无设计庭院，均有非设计缝隙，围合全部失败。80 房两对还触发整层总面积下限。合计 319 间中 298 间没有此次局部实测。不能用任一局部认定整层的面积、庭院、流线或结构合格。

## 整层结果与独立几何冲突

上一轮 `codex-cleanup-1226/08/registered` 在原代码上记录 16 次 UNKNOWN、1 次 INFEASIBLE。本轮旧组指原图谱在修复后的 Layout 上重跑。每一项都沿用注册预算。下表中的区域数按每轮成功交给宏观求解的区域累加，同一科室可重复计数。两图分区可能不同。联合提示只提供初值。

|任务|宏观旧 / 新|有解的条件提示，旧 → 新|接受的区域次数，旧 → 新|新整层|
|---|---|---:|---:|---|
|46|各 10 次 UNKNOWN|3 → 10|0 → 30|无坐标|
|80|各 5 次 UNKNOWN|3 → 0|0 → 15|无坐标|
|193|各 2 次 UNKNOWN|1 → 1|20 → 8|无坐标|

**六组整层均未通过。** 没有完整几何可核验边界退线、实际开口、柱网、净宽、净面积和总面积、非设计缝隙、庭院或四类真实行程。各项在 [08](checkpoints/08.json) 单独标为未测。UNKNOWN 只表示预算内未决。

### 80 房原图的药房冲突

[实测接面图](macro/cycle.png) · [原候选坐标与消融](macro/cycle.json) · [最终代码复算](macro/recheck.log)

原第 2 轮（下标 1，种子 20260408）选用 `_dispense_0` 候选 1。L24、L25 把 BK_LOG 与 WRX 约束在刚体两侧，相距 12.0 米，L12 又要求二者接面。旋转或镜像不能消去距离。候选 4 也相隔 9.9 米。原三接面子模型无解，诊断中分别撤去任一接面均可解。正式求解保留全部关系，先剔除原编号 1、4。候选 2 可兑现 8/8 个开口，含窗口，参考柱网仍失败。这个冲突发生于原图，独立于医护接入缺失。

新图的条件提示在纳入必要的 IMH 患者接入段后，节点从 16 增至 17，有解轮次从阶段 03 的 3/5 降至 0/5。不能沿用缺少患者接入段时的结果。该提示仍需联合处理药房柱位和公共接入。

### 193 房新图的五处接面

[骨科](macro/region24.json) · [神经内科](macro/region25.json) · [逐姿态尺寸证明](macro/geometry-proof.json) · [删除单项的诊断](macro/diagnose-regions.log)

阶段 05 首轮，两科各有两段诊廊连同一候诊、两道工作门连同一工作廊，工作廊还须接员工干路。五项一起无解，在诊断子模型中各去一项均可解。解除对称、合并和目标后，自由 CP 返回 UNKNOWN。另用实测坐标对每科当轮 2 × 2 × 2 个刚体组合独立核验。

- 诊廊候选 5 在同侧只有 3.8 米，候诊敞口与医护门分别需要 2.4、1.8 米接面，合计 4.2 米。工作廊候选 12 同侧仅有 5.4 米，三个不同接收空间至少需要 1.8 + 2.6 + 1.8 = 6.2 米。只允许两端外伸，重复接同一空间不叠加整段需求。
- 剩余组合 (3,3,5) 的两段诊廊接在工作廊两端。按工作廊本地坐标，候诊在东侧会穿过工作房组，在西侧会阻塞员工干路，跨侧则要求左界至少 1.8 米、右界至多 0.8 米。此证明仅覆盖上述候选，不能据此认定委托无解。

`port_compatibility.receiver_conflicts` 和 `_frontage_gaps` 在真实局部解上检查相对面距离和同侧可用长度，记录原编号与分米缺口。筛选没有删除任何工作门。193 房新图排除 30 个组团中的 60 个候选，后续仍有可选形状。最终首轮有 1 个区域交付、4 个局部不可行、6 个未决。次轮有 7 个交付、2 个围合暂缓、2 个未决。

## 阶段记录与回归

|检查点|改动和本阶段证据|仍需解决|
|---|---|---|
|[01](checkpoints/01.json)|只读复现 0/91。保存三库、任务、上轮回执与本地源码摘要|没有新布局|
|[02](checkpoints/02.json)|正式组织工具加入角色选择，办公避候诊 91/91。[旧参数失败](topology-red.log)、[临床复现](clinical-red-valid.log)、[关系复现](relations-red.log)、[修复后 51 项](relations-green.log)|仅图谱|
|[03](checkpoints/03.json)|修正接入对象和药房相对面。旧图原先的一次宏观 INFEASIBLE 消失。[投影复现](projection-red.log)、[投影 18 项](projection-green.log)、[端口 42 项](macro/green.log)|两图各 17 次未决|
|[04](checkpoints/04.json)|四对同组团旧新实测，0 → 13。补查[碰撞门](collision-red.log)、[角色权限](role-green.log)|局部围合失败|
|[05](checkpoints/05.json)|`regional_portfolio.local_portfolio` 对无指定朝向的正方形局部问题固定一个组团的等价姿态，按实占格合并，保留各形状及整组旋转。193 新图区域接受次数 1 → 6。[同候选消融](macro/clinic-ports.json)、[32 项](regional-green.log)|两科五接面冲突|
|[06](checkpoints/06.json)|按明确服务范围缩小 46 新图的联合提示，36 → 11 节点，0 → 10 次有解。[复现](branch-red.log)、[17 项](branch-green.log)|整层仍未决|
|[07](checkpoints/07.json)|同侧面宽预检。[漏检复现](front-red.log)、[临界长度测试](front-green.log)。删除一整类冲突候选时失去原排序，193 新图区域接受次数 6 → 2|需保留同类可用方案的排名|
|[08](checkpoints/08.json)|`layer_search.solve` 先按原接面类型排名，再移除冲突项，193 新图 2 → 8。受影响的 46、193 新图重跑。其余四组沿用 07，脚本断言联合组团与被筛组团无交集|整层未决，80 新图联合提示未解|
|[09](checkpoints/09.json)|逐一重编、核验回执和文件。原三库、原回归与 v11 回读摘要、原 routes、Core 均不变|两项旧归档缺件|

[主回归](regression-08.log)覆盖原 56 个测试文件及 5 个新增或受影响文件，359 项测试、12 个子测试通过。[补测](regression-extra.log)另有 25 项通过，anyio 和 langsmith 各一条已导入插件的断言改写警告。合计 **384 项测试、12 个子测试通过**。补测清单及其两条警告见 `regression-extra.log`，09 的 `regression` 字段只计主回归。初次临床夹具不准确，采用修正夹具后的 `clinical-red-valid.log`。区域测试首次把指定侧方向写反，按实际两端坐标修正断言后重跑。没有把这两次夹具失误作为缺陷证据。

另跑两项历史归档检查。[frozen_study](archive-frozen.log) 因仓库根目录缺少 `docs/phase1.8/evidence.zip` 在收集时出错。[phase19_replay](archive-phase19.log) 因缺少 `docs/phase1.9/README.md` 失败。未恢复已删除资料，未跑仓库其余无关测试或在线模型。

[五份 v11](v11-check07.json)在各自旧图与旧面积口径下的测量及角色路径与基线逐项一致。每份 46 间、67/67 开口、11/11 行程、柱后直带最小 2.4 米、未分配 0 m²。旧图办公避候诊仍为 0/6。历史结构种子 43、续算种子 50，只作回归。

相对本轮开始时的本机快照，生产 Python 16 个文件 +366 / −25，净增 341 行。测试 3 个文件净增 320 行，4 份提示净增 8 行，开发文档 +7 / −1，实验脚本 19 个共 2030 行。改动 Python 最大 564 行。逐文件编译、行数、增量空白与 Git 差异检查通过。沿用注册接口，没有废弃或复制历史入口。未变更原标注、模型、论文或原基线回执，未发布、提交、推送或操作 Rhino。

## 在本机复核

从 `z-MediPlanAgent` 运行。Python 3.12.7，OR-Tools 9.15.6755，完整依赖版本见 09。依赖同机 `experiments/codex-layout-independent-1226/replay.py` 和 `experiments/codex-cleanup-1226/routes.py`。回放禁用外部网络与追踪。原始库在 `workspace/acceptance/` 下，分别为以下目录中的 `project.sqlite3`。

- `capacity-20261226/component-v2/stage4b-46-none-site-capacity`
- `system-integration-20261226-064519/stage4b-80-Frequency-occupied-cells`
- `system-integration-20261226-064519/formal-193-occupied-v5-branch-Frequency`

[输入目录](inputs/)保留原始房表、场地、预测摘要、组织参数、编译图及尺寸。完整运行回执、临时数据库、初始快照与改动前源码在 `workspace/acceptance/codex-clinical-topology-1226/`。检查点中 `receipt` 相对 `workspace/acceptance/`。复核依赖这些本地文件。

```powershell
$e = 'experiments/codex-clinical-topology-1226'
$env:PYTHONUTF8 = '1'
.venv/Scripts/python -B $e/verify.py
.venv/Scripts/python -B $e/local/readback.py verified
.venv/Scripts/python -B $e/regression.py
```

`verify.py` 调用 `prepare.publish` 重新核对注册组织和八份编译对象，并刷新本实验 09。最初用 `prepare.py old`、`prepare.py new` 生成对照，再由 `register.py` 写逐房表。保留当前证据时无须重写输入。下列复跑须用未占用的标签。阶段 03、05、06、07 是当时实现的实测存档，最终代码不会倒退到这些版本。

```powershell
$tag = 'repeat-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
foreach ($n in 46,80,193) {
    foreach ($arm in 'old','new') {
        .venv/Scripts/python -B $e/floor.py $n $arm $tag
    }
}
.venv/Scripts/python -B $e/local/probe.py $tag --post-reserve
.venv/Scripts/python -B $e/local/readback.py $tag
.venv/Scripts/python -B $e/local/draw.py "$tag/193.json" "$tag.png"
.venv/Scripts/python -B $e/macro/cycle.py $tag
.venv/Scripts/python -B $e/macro/plot.py $tag
.venv/Scripts/python -B $e/v11.py $tag
```

`floor.py` 将同版状态写入新库，校验正式工具 schema，再调用 `runtime.tools["study_ground_floor"].run`。03 的单区域消融可用 `regional.py <新标签> base sym sym-merge`。05 的五接面由 `macro/regions.py` 回读原编号，`macro/geometry_proof.py` 用其坐标核对所有姿态。两脚本保护原文件，可从 `regions` 导入 `diagnose`，从 `geometry_proof` 导入 `check`，分别传入整数 24 和 25 复算。图像仅绘制已求得坐标，未生成整层示意图代替失败回执。

## 下一步

优先让 193 房的候诊、两段诊廊与工作廊在生成局部候选时共同确定接入面，把五接面冲突及其房号退给 Topology。保留医护门，先复测骨科和神经内科能否同时满足接面与围合。80 房在同一子模型保留 IMH、药房窗口、后勤接面和柱线，找出柱位与开口不能同时兑现的位置。46 房已能提供条件初值，可直接追踪其余组团第一次违反接面的编号。三档都须在原整层预算下重新验收。
