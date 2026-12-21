# Layout 03–04 能力迁移清单

当前有两个受控入口。新设计从正式任务书和 ready 拓扑生成，只有它可以发布 `floor_layout`。测绘重排保留原有外廓、面积与关系证据，发布到 `measured_layout_study`。两者共用开口几何、通行、试摆等计算，现阶段的适用条件不同。见[验收结果与证据](Layout03-04后端闭环验收.md)。

实现位置相对 [tools](../../../z-MediPlanAgent/tools)。A 为新设计，B 为增加诊室，C 为冲突修订。10、11、35 是既有正式输入的实例数。F、G、H、I 是已参与开发的测绘输入。

| 能力名称 | 来源冻结阶段 | 当前实现位置 | 适用条件 | 正式工具入口 | 回归用例 | 本轮状态 |
|---|---|---|---|---|---|---|
| 来源、坐标、场地边界与固定避让 | 01、02A/C、02H-A/C | layout_contract、layout_design | 同一米制坐标系，红线内的可建多边形，明确核心、庭院或景观来源 | generate_layout | A–C、固定绿地截断接近线 | 已接入。扣除排除区，建筑占地取实际空间并集 |
| 入口主廊与邻接组团 | 02B/C | layout_generation、layout_design | 主廊可识别，组团对外接口符合构造条件 | generate_layout 的 spine 或 auto | A–C、10、11、35 | 已接入。以图推导组团，35 的多接口构造被拒绝 |
| 接触嵌入与图冲突 | 02C | layout_embedding、layout_design | 500 mm 网格，矩形或有限折廊 | generate_layout 的 compact、frontage 或 auto | B、35 | 已接入。非平面图保存冲突子图，超时与不适用分项记录 |
| 面积、形态与清单 | 01、02A/C/E | layout_quality、layout_geometry/criteria | 正式净面积点值，带来源的数值上下限及开间 | inspect_layout、measure_floor_layout | A–C、10、11 | 已加严。未确认数值、未映射必选条件和未核总建面阻止交付。区间内自主再分配暂缓 |
| 门洞、共墙及服务界面 | 02A/D、02H-F/I | layout_design、layout_interfaces、layout_network/portals | 新设计从 access 对生成门段。附加界面按实例 ID 指定 | generate_layout、inspect_layout | A–C、服务非通行测试、F–I | 已接入。服务面单独占用 0.9 m，不增加通行边。无观测证据的旧图接触不自动开放 |
| 多外门、目标分配及允许穿越 | 02A、02H-F/H/I | layout_geometry/routes、layout_quality、layout_network/review | 正式任务按入口实例与分配，测绘按独立外门 ID | measure_floor_layout、study_measured_layout | 禁穿测试、35、同厅双门测试、I 四外门 | 已校核，测绘支持一厅多外门。正式新设计多入口成功交付待验 |
| 几何路径与候诊排座复测 | 02D、02H-B/F/I | layout_use、layout_network/navigation、layout_geometry/routes | 显式路径、门段、沿墙单排，座位扣除后复核门间可达 | inspect_layout、measure_floor_layout | A–C、排座截断测试、F–H | 已接入。可行席数下界，未验证人流容量与全场排队 |
| 诊室家具、工位及辅助用房设备 | 02D/E/F | layout_use、layout_equipment | 矩形单门或受限双门诊室，指定类型的设备块 | revise_layout、measure_floor_layout | A–C、F–H | 诊室见证为交付条件，设备块另列探测结果。全部医疗使用、双门全方向与门扇暂缓 |
| 比选与局部修订 | 02B/G、02H-D/E | layout_tools、layout_use | 同一输入版本最多 8 个候选，沿共墙移诊室门 | inspect_layout、revise_layout | A–C、重复请求与失效回归 | 已接入。模型选择父方案，拒绝重复参数或无变化移门。旧槽位次序和跨案例统一排名被替代 |
| 双翼、成对交通带、平行支廊、多庭院与曲线边界 | 02H-F/G/H/I | layout_network 下的 program、frame、rails、campus、facade 等 | 有固定外廓、核心与独立入口，经过类型和面积核对的测绘程序 | study_measured_layout | F、G、H、I | 已迁入可调用诊断工具。由关系图、界面和庭院选方法。仍要求特定构造条件，不能直接消费一般任务书 |
| 发布、复测、历史和反馈 | 01、02A、03–04 | layout_contract、layout_tools、agents/layout_completion.py 位于项目根目录下 | 当前输入、同一候选及测量摘要 | publish_floor_layout、measure_floor_layout、report_layout_issue、verify_layout_issue | A–C、旧测量与篡改测试 | 已接入 Store、依赖、检查点和完成标准。沿用 Reviewer 面积职责 |
| 结构化成果与 SVG | 02A、02H-F/I | layout_geometry/__main__、layout_geometry/svg、layout_network/svg | 保存版本与当前输入一致，测绘图按原坐标绘制 | python -m tools.layout_geometry、实验导出 | 三版平面、流线图、F–I | 已接入，正式图来自实际几何。Rhino 未接入 |
| 原图复原、原候选顺序与人工对照 | 历次冻结实验 | 原 experiments/layout02* 入口保留 | 原实验及档案复现 | 不注册 | 旧档案保留 | 不迁入原房间坐标、手工组团、候选槽位和占位文件。09 号物理尺度与缺失开口证据继续待补 |

## 维护约定

新任务的实验回归沿用 [generate](../../../z-MediPlanAgent/tools/layout_design.py) 和 [assess](../../../z-MediPlanAgent/tools/layout_quality.py)。测绘回归通过 [正式工具](../../../z-MediPlanAgent/tools/layout_network/tool.py) 调用同一构造及独立回读。涉及开口、家具或通行的修改同时检查两类入口、图件和受影响的固定样本。历史脚本按原提交复现，历史候选不参与当前运行。
