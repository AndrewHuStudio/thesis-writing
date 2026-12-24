# 06 分层并行求解与真实任务

**正式交付 1/3，形成完整几何 3/3。** [十页图册](测试平面图.pdf)第 1–3 页来自 18 间诊所的正式导出。第 4、7 页给出中大型的真实组织和失败阶段。第 5–6、8–9 页分别为 46 间与 88 间的事后离线复算，没有写回原库，也没有 Lead 选案回执。第 10 页对照[同题 05](../05-三尺度真实任务/README.md)。

| 委托与场地 | 05 实际停点 | 06 正式运行 | 最终几何证据 |
|---|---|---|---|
| 社区全科诊所 S，18 间 | 草稿 r17，未发布 | 原事务恢复后 15 步，组织、试排、方案各 r1，handoff 成功 | **正式**。646.51 ㎡，18 间，31 处开口，16 柱，7 条行程 |
| 三科组团 M，46 间 | 试排 r1 不可行 | 28 步，组织及试排 r1，粗排两次 UNKNOWN，回看中断 | **离线**。2,452.83 ㎡，46 间，67 处开口，44 柱，11 条行程 |
| 综合门诊 M，88 间 | 草稿 r22，未发布 | 23 步，组织及试排 r2，四次粗排 UNKNOWN，Lead 停止 | **离线**。4,371.57 ㎡，88 间，122 处开口，75 柱，15 条行程 |

面积为建筑面积，开口含门、窗口、开放联系和入口。中大型真实导出均为 r0 拒绝。UNKNOWN 表示在给定求解预算内未得到结论。三题为独立模拟委托，输入指纹与 05 逐项相同。大型沿用 03B 冻结 M。没有调用 Rhino、Studio 或云追踪。

## 真实交接与程序复核

通过原 `mediplan.py --events start` 与 LangGraph 运行。实验开关为 `MEDIPLAN_BUILDING_EXPERIMENT=layers06`，默认调度不变。Lead 委托 Analyst 核定需求，Topology 读取 02、06、09 脱敏公共组织摘要及本地 Frequency 的 20、48、90 条直连候选，先提交公共空间树、服务范围、受控接入、候诊策略与参考柱距。Layout 批量编译房表、窗口与通行权限，预留组团界面，再由 CP-SAT 和最多四个并行工作线程细化。只允许同一任务内一次失败反馈后的改版。程序复核实际开口、角色权限、面积、边界、重叠、围合与柱位，正式交付另需同版选案。

- 诊所的模型采用分叉式。旋转候选序号被误作局部解序号，离线复现后保留原候选顺序，在独立副本上恢复原调用。第二种分组调整两间诊室、心电和治疗，14 间不动。P9 候诊至随访直连落实，P1 至主厅仍隔 WAIT。CLIN 无服务房间，双层候诊及后勤面积需复核。
- 三科主厅统接五个分支。首轮识别出主厅名 main 与入口代号冲突，停下重复提交并修复，原检查点补测一次，模型自行改正无效先验编号。试排失败后 Analyst 误读旧 graph 字段，修复后没有再调模型。原意图、种子 11 与时限不变，改用弹性策划面积后两种粗排均有解，首组 19 单元整段离线回放 34.88 秒。
- 大型模型依反馈从分叉改为经医技串联内外科，妇幼另接主厅，柱距 7.8 改为 8.0 m，候诊改为静区，撤销 P1 内外科候诊直连偏好。两版实测均未进入室内细化。事后仅用多房组团可转向外包估算引导粗排，r1 协调仍超时。r2 以种子 20240611 细化 27 个单元，先调整 42 间，再沿原墙线对三处空隙作精确覆盖，改动 3 间房及一段公共空间。柱跨冲突涉及医技厅、输液，解除远端互不接触房间的投影顺序锁定后再调 12 间。正式 Layout 工具只读回放 151.28 秒，几何指纹与分步结果相同。两题均未手工补边或指定坐标。

局部修复在形成完整初解前进行。未验证从完整可行解开始的大邻域改进。三题首版实际编译均未新增 Frequency 科内软门。模型有取舍记录，弹性版首次细排可对已选跨组界面作偏好计分，尚未证明先验对最终布局的独立贡献。公共树仍不能表达环路和主动围院。

## 面积与使用风险

小型与中型正式运行保留原口径。大型正式运行和中型离线复算采用 `programme-area/1`。冻结任务书中的面积下限文字保留作历史记录，普通策划值转为偏好。数量、场地、建筑面积范围、必要行程及明确的设备与功能条件继续校验。原短边、设备及多工位余量保守保留，诊疗操作面、候诊每席 0.6 × (0.8 + 1.5) ㎡、到达厅站位及通行带均为概念假设，未经法规与设备表核定。大型主厅策划 200 ㎡，实排净 278.64 ㎡。两题均有其他求解变化，不能把旧超时只归因于面积。

**仍不能认定建筑使用合格。** 中型调剂仅 11.54 ㎡。大型调剂 12.21 ㎡、药库 11.90 ㎡且分离，治疗与护理分散。医护 T10 返程经过污物段，T12 没有验证污洗与污梯的完整转运。洁物与污物指定行程无共用室内节点，不能推及全部运营流程。下一步先把配药、护理、检验及污物转运的完整使用关系纳入约束，再做新的真实交付验收。尚未验证家具、排队、院感、消防、结构设计或 200 房规模。

## 复查

[原始批次](../../../../z-MediPlanAgent/workspace/acceptance/06-1223/)内有 progress.md、[矩阵](../../../../z-MediPlanAgent/workspace/acceptance/06-1223/matrix.json)、三题独立库及各自 measured.json。小型查 small/repair/handoff.json 和 small/audit.json。另两题查 medium/repair-failure.json、large/cold-failure.json、各自 layout-replay.json。补测保留原线程和 68 步上限。仅向 tokease.cn 的 deepseek-v4.1-flash-1214/bd3 提交三题匿名尺寸、功能面积、流线、脱敏先验和必要交接。三题分别 15/15、29/28、24/23 次请求/完成，共回报 539,524 tokens，未取得账单。

以下命令在 z-MediPlanAgent 下运行，均不调用模型。图册重绘须选未占用文件名。受影响回归 138 项通过，命令和结果见 verified-regression.log。

```powershell
.venv\Scripts\python.exe -B -m experiments.campus.layer_audit small repair
.venv\Scripts\python.exe -B -m experiments.campus.layer_audit large cold
.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_layer06.py
.venv\Scripts\python.exe -B -m experiments.campus.layer_book workspace/acceptance/06-1223/review-copy.pdf
.venv\Scripts\python.exe -B -c "from experiments.campus.layer_pipeline import replay,local_env,offline,sys; local_env(); sys.addaudithook(offline); print([(k,replay(k).get('same')) for k in ('medium','large')])"
```
