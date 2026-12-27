# 110 首层离线研究模拟

40 室任务书已写入隔离库，正式组织未发布，无平面。仅模拟工具调用。Lead 未调度，未重跑角色模型，未连接外部服务、启用追踪、修改默认模型或发布。研究委托见 [commission.json](commission.json)，只读索引见 [handoff.json](handoff.json)。

## 复验

在 z-MediPlanAgent 下执行 `.venv/Scripts/python.exe -B -X utf8 -m experiments.commission110_offline.run`。使用当时 main 04a8d0b 的现有工作树，含开工前他人对通行与试排的未提交调整。每次在本机 TEMP 新建数据库并打印目录。最终回执在 `%TEMP%/commission110-simulation-icn7_vb0`。临时目录需保留才能回看原始回执。prepare.make 以四份原件重建并核对输入，index.inputs 返回文件、项目和正式编译结果。脚本仅替代流式事件输出为本地列表，注册工具、证据、版本和权限检查均由运行时执行。

- 已核 35 项标注多重集合和既有 Analyst 报告的 5 项 inferred。未取成图位置、回溯组团或关系答案。旧清单只取模拟号、名称、类型和层级。历史 Analyst 原输入包含参考墙中线面积，未当净面积使用。scope 标有训练集成员，不能把本轮当独立泛化测试。
- 西侧患者、北侧职工、东侧补给与污回分口均为假设。可建 2728 ㎡，原型与模拟净面积目标合计 1143 ㎡，无建筑面积硬目标。15 条患者模拟行程从门厅经挂号、候诊宣教、牙科诊疗通道至各诊室。尚无真实建筑门位、室内实测行程或柱网。
- program_ground_floor 发布 design_brief r1。MediGraph 默认 Frequency、legacy-74/1、05-B.1、包种子 20261207，consult_access 在本版读出 40 条候选。P2 涉及办公与公共通廊，负例草稿建议拒绝，未获组织发布。候选分数不授予通行权限。
- 首个实质阻塞在委托权限表达。source 中专项条件保留原文，结构编译不会执行这些文字。另以正式编译逐项探测，见 conflicts.json。办公 R04、R05、R06、R09 自动要求患者到达，公共 R03、R16、R17、R38 缺患者权限。R13 受控患者被拒；R11、R13 不接受污回，R13 不接受洁送。
- 正式 organize_ground_floor 在同一草稿仅轮换验证顺序，六次均因 circulation 拒绝。洁品窗无法从物流侧接 R11 或 R13，R39 药房无患者窗口权限，污侧两项及公共通廊接入亦拒绝。草稿仅为负例，未能表达的缓冲、逐诊室器械交接及其他专项要求持续阻塞。诊室人员接入仅试探本委托的受控办公路径。
- 独立调用 compile_floor 检查未发布草稿。首次接面冲突见 TEMP 下 commission110-simulation-fegho7op。物流入口改接收货端并测试受控职工接入后，接面平面性通过，仍有上述 8 室权限冲突及污侧 staff access soiled。普通职工门不能代表后勤专属权限。
- ground_organization、ground_study 均 r0。显式选择 occupied-cells/1 后，study_ground_floor 对请求的 r1 在版本校验即拒绝。7.5 m 只是草稿预检试值，求解未启动，不能归因柱网或声称无解。

建议先在正式委托中支持按用途与逐室授权、受控患者缓冲、后勤人员范围、患者窗口与洁污物品交接端口，并让组织和实体验证共同读取。重验全部专项要求后再审实际门位、逐段行程、柱墙和净宽。
