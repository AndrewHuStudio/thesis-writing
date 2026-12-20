# Rhino 后端交接

可以先接首层平面、功能分区、流线、问题定位和版本对比。首个联调目标是用同一个正式项目的两份审查快照验证图形与版本一致。当前交付只涉及后端，没有启动 Rhino，没有提供插件、原生视窗、WPF 或前端。

## 1　调用与边界

正式入口为 `mediplan.py` 和 `studio.py:graph`。两者均装配 `mediplan()`。每项目独立一个 SQLite，图线程由 task_id 绑定。宿主使用 CLI 进程时，以参数数组传递 UTF-8 字符串。输出流分别读取，避免管道阻塞。不要拼接用户指令为 shell 命令。跟踪服务默认不应携带敏感输入。

| 动作 | 后端接口 | 宿主处理 |
| --- | --- | --- |
| 新项目 | `--db <db> seed <json>` | 仅初始化缺失键。不能借 seed 写入伪造的完成报告。已有成果用原项目库 |
| 新委托 | `--db <db> --events start --task-type ground_delivery --task-scope '{"operation":"design","review":true}' <goal>` | 调用方声明交付标准，模型决定委派。仅查阅使用 read_state |
| 查看运行状态 | `--db <db> inspect <task_id>` | 核对 status、stop_reason、pending_nodes、budget，按需读取 token_budget。不要把完整检查点放到界面 |
| 补充输入 | `--db <db> --events resume <task_id> --message <answer>` | needs_input 使用原任务类型。尚未完成的图节点先不带消息续办。步数不足使用 --extend-steps，经授权补充令牌使用 --extend-tokens |
| 修改 | 前一任务完成后在 resume 中带 --message 和新类型与范围 | 同库同线程。局部改案使用 ground_delivery 的 revise。历史重选再传 restore_revision，按平面版本号选择 |
| 导出当前 | `--db <db> handoff` | 无模型调用。返回重新核验的 mediplan.ground/1 JSON，依赖变化、无报告或已失效时拒绝 |
| 导出历史 | `--db <db> handoff --report-revision 1` | 此处编号属于审查报告。精确读取历史依赖，始终标记 historical=true，仅供对读 |

CLI 选项 --db、--events、--env-file 放在子命令之前。Windows PowerShell 5.1 的 JSON 转义见[运行说明](README.md)。宿主可用 Python 的 subprocess.run 捕获字节并交给 json.loads。不要直接以系统代码页解码。handoff 沿用 Store 初始化及其数据库版本检查，不写项目成果、检查点和事件。历史审查即使可导出也不得赋予当前有效状态。导出结束后项目仍可并发变化，绘制前再次核对版本。应先使用独立联调库。

## 2　场地与设计输入

根对象为 `{"project":{...}}`。以 [evidence/phase1.zip](evidence/phase1.zip) 中 runs.json 对应条目的 seed 为最小可运行样本。自然语言另进 start 的 goal。I 的 seed 为空，概念场地由模型提出，project.concept_assumption 保留尺寸、统一退线和理由。真实红线不可被概念场地覆盖。

- layout_site.units 为 m，frame 为 XY east / north。+X 向东、+Y 向北。坐标为二维点数组，建筑首层不含标高。Rhino 文档为毫米时导入乘 1000，反向除以 1000。上游负责记录文档原点、真北和原坐标系变换。未知单位、三维高差或未完成投影换算应退回核实。
- boundary.polygon.exterior 是红线。buildable_areas 是按退线和禁建区算好的可建多边形列表，polygon.holes 为洞。保留全部内环。fixed_objects 属于项目条件。普通任务以可建多边形为准，只有概念矩形由后端按统一退距推算。
- entrance_anchors 提供 id、point、role，可标 primary 或 proposed。锚点表示场地到达条件，实际建筑外门在 scene.entries[].doorId。场地锚点越出宗地时停止。建议增设的外门及场外接驳需另行确认。
- departments 是全院各科诊室数，floors、pharmacy、lab、imaging、acute、inpatient 指定规模和选项。首层分配见 brief.ground_program.case.departments。项目内已有值受保护。导入已有任意 CAD 线条自动识别空间、反推可通行门洞及院感合规均未验证。

## 3　运行事件

--events 把 JSONL 写入 stderr，最终状态、结果和结构化 completion 写入 stdout。错误行单独处理。使用 task_id、parent_task_id、turn_id、work_id、call_id 及 namespace 在现有字段存在时关联事件。流式显示保留接收顺序。不得从模型文本猜测发布成功或生成不可观察的思维过程。

| 实际信号 | 可显示内容 | 核实方式 |
| --- | --- | --- |
| task_started | 新任务或继续执行 | 同线程的 resume 也会发出，按调用动作区分 |
| delegated | 委派角色和子任务 | specialist、child_id、resume_from。多个分支可能交错 |
| context_prepared、model_finished | 上下文准备、调用用量 | usage 是返回值。无回执时不补零估算费用 |
| tool_started、tool_result | 工具进行中、成功或失败 | 取 receipt.ok、tool、elapsed_ms、data、error.code。失败的写入不产生可采纳版本 |
| 发布、发现问题、改案、复验 | 从成功工具回执和对应成果生成卡片 | 对应 program_ground_floor、organize_ground_floor、study_ground_floor、select_ground_floor、review_floor_layout 等。不存在一套另发的虚拟节点 |
| completion_checked | 交付标准检查 | 按角色及 verified 区分。子任务完成不等于全局交付 |
| task_budget_exhausted、model_failed 或结果中断 | 暂停、错误、恢复操作 | 对照 stop_reason、pause_detail 和检查点。用户决策请求认 needs_input |
| stdout.status | 任务最终状态 | 只有 completed 且对应成果仍有效才能标记交付。blocked、needs_input 可能同样返回退出码 0 |

不向用户展示原始 JSONL、模型推理、密钥或异常栈。对话历史不能替代最终审查依据。完整过程回放需在宿主本地保存经脱敏的事件和版本引用。证据包仅保留筛选后的回执，不能还原每段模型文本。

## 4　正式数据与绘制顺序

handoff 的外层版本为 `mediplan.ground/1`，当前只接受关联 Layout18 的正式组团平面。代码见 [ground_handoff.py](../../tools/ground_handoff.py)。现有逐房间 v1 和面积专项仍通过原工具及 Store 读取。跨端展示使用 scene 子对象，它符合 [review.json](../../contracts/schemas/review.json)，可调用 tools.reviewer.validate(scene)。库内 floor_review_report 另含正式审查扩展，不能直接作为该独立场景提交给校验器。

| 载荷 | 字段与使用方式 |
| --- | --- |
| versions、historical | 绑定 project、design_brief、ground_organization、ground_study、floor_layout、floor_review_report 六个版本。study 取自选案时版本。项目标识、成果键、版本、对象 id 合并作缓存键 |
| project、brief | 任务书 groups、rooms、count、unit_net_m2、requirements、open_questions，场地和来源状态。汇总面积沿用 read_design_brief_areas。净面积与平面占地分开 |
| organization | intent.clinical、parts、entrances、proposed、adjacency、weights 和 decision。表示组织意图。实例拓扑 spatial_topology 另走逐房间协议 |
| candidates、floor | 候选摘要及正式成果。delivery.candidate 从 1 起算，study_revision 绑定历史候选。需要备选几何时从同版本 ground_study.plans 取下标 candidate−1，保持未交付状态。禁止复用正式版的审查图层 |
| floor.plan | rooms 的 box、clear、net、seats 等，walls 的 axis 和 thickness，solid 的多边形墙体，grid.columns、doors、windows、furniture、centres。门扇与开启弧仅按实际 leaves 绘制。不存在完整的三维构造、结构计算或尺寸标注体系 |
| scene | frame、rooms、openings、windows、entries、routes、issues、metrics、flows，带 planId、briefId、sceneId。独立绘制按 scene.frame.units、space、level 解释，房间 id 与 plan 一致。功能分区采用 room.zone，空间名取 name |
| analysis | indoor 按角色统计室内 count、meanM、maxM。journeys 按路径 id 给 outdoorM、detourRatio。coverage 单列对照数。contacts 记录两类路径的交点与共线，可解析 geometry 的 GeoJSON 字符串。shared_m 给统计范围。frequency、service、skipped、not_evaluated、unverified 需一同展示 |
| feedback、comparison | 按 issue_id、artifact_refs、affected_entities、suggested_agent、severity、evidence 关联问题。复验比较上一份较早平面报告，记录 beforeReport、checks、new、deltaM，not_comparable 时只展示原因。未提供历史比较时为 null |

场景坐标已经是 siteXY 米制坐标。底层 floor.plan 的局部几何仅在 frame.basis 非空时需要变换。绕 origin 逆时针旋转 ccw_deg 一次，等价于 tools.layout17.frame.world。不要再次旋转 scene。E 实测为约 17°。需要建筑外轮廓时可在场地坐标对房间面作并集，保留洞和多块，用作示意边界。外墙实体按 solid 单独绘制，二者不能互代。没有真实构件时不补画。

路径按 routes[].points 的顺序播放。fullPoints 另含室外接近段。室内行程取 indoorM，污物外运止于建筑外门。flows 的老指标可能含室外段。不要用房间中心连线、屏幕长度或折线点数估计行程。roomIds、doorIds、entryIds、stops 和 target 关联门洞及服务对象。issues[].geometry 用于定位点和线，feedback.evidence.doorIds 表示相关任务经过的门，不能自动当作冲突门。不得把频次当作拥挤人数或把中心线接触判为违规。

## 5　建议的实机验收

先读 B 的 r1 与 r2，核对 73 至 74 个空间、76 条路径和新增眼科接入廊。重选后 r3 应与 r1 同几何，r4 应与 r2 同几何，但审查引用各自绑定新版本。再用 E 核对斜向坐标、F 核对禁建洞及急诊路径。修改项目条件后应拒绝当前导出，仍可明确请求历史快照。当前已在命令行验证导出与失效保护，插件绘制、单位往返、多人并发编辑和大图交互延迟留待第二阶段实测。
