# MediPlan V2

**V2 可独立离线核验五专科原题。当前构建没有受信宿主配置，正式发送关闭。** [五专科纯数据委托](examples/commission_five_specialties.json)保留内科、外科、骨科、眼科、耳鼻喉科和共享业务，约 800 床及全院总建面背景、本层 3,000–5,000 m² 策划目标、合成 M 场地、六边退线、道路、四个接驳和场地预留。文件不含房表、供需答案或候选方案。[普通示例](examples/commission.json)仍为社区门诊、两处接驳和两组四点矩形。

原题取自本轮双源核对后指定的纯输入，按原始字节保存。文件 SHA-256 为 `8e64f734a3ffb81091c7004cf39e4aea46bcaf967cc10c68f4f9465f81855891`，规范编码的 `project` 摘要为 `7383608556a509b7df244776f3322c7c57e263a7a175083bfcaabfbd396c7827`。两环各六个不同顶点，首尾闭合后各七对。计算视图只去掉一次闭合尾点，原始数据、版本摘要和出站字段不删点、不舍入。四处场地接驳及委托中对应的道路点均保留，不能替代实际建筑门位。

## 本机复验

在本目录使用独立 Python 3.12 和 [requirements.txt](requirements.txt) 中的依赖。本机已有解释器，以下命令无需下载、激活其他工程环境或配置模块搜索路径。

```powershell
$python = 'C:/ProgramData/anaconda3/python.exe'
& $python -I -B -X utf8 . check
& $python -I -B -X utf8 . check --example five-specialties
& $python -I -B -X utf8 . test
'{}' | & $python -I -B -X utf8 . preflight --stdin
'{"authorization":{}}' | & $python -I -B -X utf8 . preflight --stdin
'{"authorization":{}}' | & $python -I -B -X utf8 . run --stdin
'{"authorization":{}}' | & $python -I -B -X utf8 . resume --stdin
'{"job_id":"unit"}' | & $python -I -B -X utf8 . receipt --stdin
```

- 默认 `check` 应显示 `offline_checked`、`attempts=0`、`authorized=false`、`host=untrusted_host` 和 `outbound.reason=seven_points_required`。这只证明四角色和本地依赖已装配。最后五条命令均应以退出码 2 拒绝，第一条缺授权为 `authorization_required`，其余在未绑定宿主时为 `untrusted_host`。均不读发送凭据、不占用正式库、不发请求。
- `check --example five-specialties` 只在离线模式读取指定纯数据，核验原件摘要后走与 `check --stdin` 相同的解析、版本和出站检查路径。两者的项目摘要及各角色请求摘要应一致。误改命名样例将以 `example_changed` 拒绝。样例和本机检查都不授予发送权。
- `test` 在本地发现 `tests/test*.py`。关键证据见[原题保真与场地反例](tests/test_app_original.py)、[独立副本与资产拒绝](tests/test_app_entry.py)、[宿主拒绝](tests/test_app_host.py)、[排他与预算](tests/test_core_admission.py)、[出站字节和选案回读](tests/test_core_outbound.py)、[工具集成](tests/test_agents_integration.py)和[出图回读](tests/test_drawing_journal.py)。临时库与正式库隔离，数学六边形仅用于测试工具结果，测试不签发授权或生成模型答复。
- `check --stdin` 接收 UTF-8 JSON，顶层只有 `project`。其中 `commission` 是委托文本，`layout_site` 含 `units="m"`、`redline`、`buildable` 和 `entrances`。每处接驳含 `id`、`role`、`point`，室内行程另从实际建筑门位起算。入口允许本地检查附加 `column_grid` 参数，当前披露范围不允许它们出站。可序列化时，`outbound` 仅列每个角色初始请求的长度和 SHA-256。检查使用确定性的匿名编号，实际每次委派另建匿名号。

## 正式接入还缺什么

| 责任方 | 需核准或准备的实物 |
| --- | --- |
| V2 受信部署方 | 受保护的 V2 安装及稳定本地状态目录，核准的执行主体、现有 Ed25519 发行公钥和 `tokease.cn` 的完整 HTTPS 请求路径。服务路径不从模型名推断。模型固定为 `deepseek-v4.1-flash-1214/bd3`。正式凭据由宿主按已有方式注入进程，本工程不保存凭据 |
| 委托与现有授权方 | 原题已核对并可离线复验。正式执行仍需按既有授权机制绑定准确的项目摘要、构建、主体、服务、角色工具、披露、次数和有效期。仅凭坐标数量或文本筛查无法证明任意新输入的身份、场地来源或脱敏充分 |
| V2 应用 | 自行组装角色、工具和 `prompts/` 下的提示词，核对本地 Frequency 聚合参数，计算 `build`、`project`，按授权预检并在正式执行时创建状态子目录及账本。无须连接旧工程、原始研究库或云端追踪，不从 `.env` 选提示词 |

[宿主读取代码](core/host.py)只认部署时固定的 `core/host.json`。公开清单只含 `publisher`（32 字节公钥的十六进制）、`subject`、`endpoint`、`model`、`state_root`（已存在的绝对目录）。受信构建用 `HOST_SHA256` 绑定已审清单原始字节的摘要。当前值为 `None`，单独放入清单无法取得信任。清单和程序的写权限应由受信部署方保护。任务载荷、环境变量、工作目录均不能替换以上值。宿主负责将执行身份映射至固定主体，应用核对签名中的主体。应用不建立发行方，不签发授权。

[版本核对](app/launch.py)覆盖入口、依赖表、应用代码、全部本地提示词及 `tools/assets/frequency.json`。聚合参数摘要为 `6d7c7f043de555ef1f8c3a4a6d97493074cd8e889f5a01f027178001da1d582f`，缺失或漂移拒绝。部署绑定改变构建摘要，应按实际安装重新检查。

## 输入与执行顺序

1. 先用 `check --stdin` 得到当前 `build`、`project` 和初始出站检查结果。项目摘要按 [core.data.encode](core/data.py) 编码含 `project` 的顶层对象后计算。外部核准范围须覆盖精确内容。
2. `preflight --stdin` 接收 `project` 与 `authorization`。后者只含 `scope` 与 `signature`，签名是既有发行方对同一编码规则下的 `scope` 给出的 Ed25519 签名十六进制。完整字段见下表。成功返回 `preflight_checked`、`admitted=false`、`attempts=0`。只核准签名、范围、根路径及各获准角色初始序列化，不打开账本、不核验凭据或服务可用性，也不承诺恢复版本可用。
3. 仅正式获准后，宿主才可把同一份已审 JSON 字节交给 `& $python -I -B -X utf8 . run --stdin` 或对应的 `resume --stdin`。应用重新验证授权、执行排他与版本检查后，才读取进程 `MEDIPLAN_V2_API_KEY`。恢复须有新授权，原任务、构建、项目和全局版本相符。已封存任务拒绝恢复。
4. `receipt --stdin` 仅接收 `job_id`，取授权中的 `job`。返回同库终态、版本、次数、槽位及不含路径的 `receipt_id`。本地 [app.results.read_selection(receipt_id)](app/results.py) 仅接受该摘要，在原受信库和同版构建中定位唯一候选。它不接收数据库路径或外部几何，不重新启动任务。出图方还须重新核验几何。待审项原样保留，`completed=false`。

| 授权范围字段 | 核对含义 |
| --- | --- |
| `job`、`decision`、`action`、`revision` | 匿名任务号、单次决定号及 `run` 或 `resume`。初次版本为 0，恢复用原全局版本 |
| `project`、`build`、`subject`、`endpoint`、`model` | 精确项目与构建摘要，匹配受信主体、服务和模型 |
| `disclosure`、`tools`、`parallel` | `role_context_and_tools` 或 `role_context_tools_same_role_validation`。按角色列获准工具名数组，并显式说明是否允许并行 |
| `expires`、`limit` | 到期 Unix 秒与本次允许的请求数，后者为 1 至 32 的整数 |

## 发送和终态边界

[出站检查](core/disclosure.py)在[唯一发送点](core/provider.py)序列化时核对角色、提示词、工具声明、版本和当前允许字段。仅传脱敏委托、场地接驳和两组各七对米制局部点、当轮假设与策划、房间面积和工位、候诊与行程、关系和开口接点、必要纠正和复核摘要、匿名任务号及版本。布局只取经核对的 `layout.summary`。仅保留本轮工具摘要，不回送模型原文、原始参数、错误路径、原图、数据库、完整几何、选案回执或追踪数据。未授权字段和可识别的隐私标记在扣次前拒绝。签名明确允许时，参数错误只给原角色原任务一次受限字段纠正机会。

[状态库](core/store.py)位于受信根的 `state/v2.sqlite3`。同库同时只允许一项任务，同一项目换任务号不能重领额度。四角色跨恢复共计最多 32 次物理请求，失败、纠正和重试均占用次数。扣次提交并回读后才可发送，失败不退款，不自动重发或跟随重定向。异常遗留活动任务时停止，禁止删库、换根重启。受信根下的 `STOP` 可阻断执行。

普通 `request_revision` 仅处理尚无候选的内部退修。Lead 成功选案、明确退回或报告阻塞时，Core 在同一事务中封存决定和回执。不可纠正错误、阻塞和总次数耗尽同样停止后续发送。选案回读核对库身份、任务、输入版本、内容摘要、空冲突、候选 ID 和零基槽位。退回、受阻或达限仅可读终态，不能出图。`lead_returned` 只说明 Lead 已返回。以上离线检查不证明模型已自主执行、建筑设计通过、正式发布或 Rhino 验收。
