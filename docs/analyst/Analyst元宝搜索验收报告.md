# MediPlan Analyst 元宝搜索验收

2026 年 12 月 7 日，MediPlan V2 将腾讯云元宝搜索接入 Analyst。Analyst 通过现有 Core 工具权限按需调用外部搜索与本地 Knowledge Service。

## 接口实测

使用官方 Python WSA SDK 3.1.221 调用 `SearchPro`，API 版本为 `2025-05-08`，账户回执版本为 `flagship`。SDK 连接 `wsa.tencentcloudapi.com`，请求未指定地域。 [SearchPro 接口](https://cloud.tencent.com/document/product/1806/121811) · [腾讯云 SDK 指南](https://cloud.tencent.com/document/product/1806/121802)

| 检查 | 真实回执 |
| --- | --- |
| 既有凭据和基本查询 | 国内医院主题返回 10 条结果，回执含网页 URL、摘要、正文及 27 个图片链接。 |
| 站点和正文参数 | `Site=archdaily.com`、`Cnt=10`、`NeedContent=true`、`Switch=open_summary` 返回 10 条结果，均有正文，合计 13 个图片链接。指定域名成功，案例相关性仍需逐条核对。 |
| 无匹配 | 在测试保留域名查询虚构项目，接口返回 0 条并提供请求 ID。 |
| 错误响应 | `Cnt=11` 返回 `InvalidParameter` 和请求 ID。 |

各次请求及清洗后的提供方回执保存在本地验收目录。 [API 实测摘要](../../z-MediPlanAgent/workspace/acceptance/analyst-web-search-20261207/probe-summary.json)

## 工具与引用口径

`search_external_cases` 接受自然语言及可选单站点，返回原页网址、限长摘要和正文片段、图片链接、请求 ID 与账户版本。正文和图片分别标记可用状态，图片链接留作复核。无匹配和接口不可用使用不同状态。凭据在调用时从环境或本地 `.env` 读取，SDK 诊断输出关闭。

外部案例检索和本地规范检索通过各自的 Tool 接口供 Analyst 选择。沿用现有角色提示词、Core 调度和任务书发布机制。案例作为策划依据，项目硬约束沿用本地规范和任务书既有的来源校验。

## 真实智能体验收

5 个隔离的 CLI 用例均完成，使用真实模型 `gpt-6.1-sol` 和 `MediPlan-V2` LangSmith 项目。追踪采用隐藏设计载荷设置。外部搜索请求 ID、原页网址、参数和结果保存在本地事件与核对记录。 [CLI 与 LangSmith 核对记录](../../z-MediPlanAgent/workspace/acceptance/analyst-web-search-20261207/verification.json)

| 用例 | 实际结果 | LangSmith |
| --- | --- | --- |
| 国内外案例与定向补证 | Analyst 检索深圳市儿童医院科教综合楼与新加坡邱德拔医院，提炼公共空间联系绿地、庭院引光引绿两项策略。它依据初次检索中含糊的庭院冷空气来源，追加查询并引用另一份项目说明，将空气回用机制及安全性留作待核。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/198b598c-f8a4-4b5e-a067-1789ddc379de/run/198b598c-f8a4-4b5e-a067-1789ddc379de?start_time=2026-12-07+02%3A09%3A44.625053%2B00%3A00) |
| 本地规范与外部案例进入任务书 | Analyst 读取本地 GB 51039-2014（2024 年版）第 25 页 5.2.2A 正文，并检索深圳案例的自然获光和绿景策略。正式任务书第 1 版分别写入入口附近预检分诊和候诊空间借景采光两项建议，注明各自出处。普通诊室仍为 2 间、每间净面积 20 平方米。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/09c128e8-5bba-425c-9b2e-cf12419a9093/run/09c128e8-5bba-425c-9b2e-cf12419a9093?start_time=2026-12-07+02%3A09%3A44.623950%2B00%3A00) |
| 无匹配与资料缺失 | 指定域名搜索返回 `no_match`。Analyst 说明检索范围，将项目规模、面积和功能资料列为缺失。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/9010b114-b013-4f02-aacf-536d0fc032ee/run/9010b114-b013-4f02-aacf-536d0fc032ee?start_time=2026-12-07+02%3A09%3A44.617847%2B00%3A00) |
| 接口异常 | 仅在该验收进程使用无效测试凭据，腾讯云返回 `AuthFailure.SecretIdNotFound`。Analyst 对外部出处标记待核，给出进一步研究方向。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/135e76a4-fcee-400d-a9c9-904b990d381d/run/135e76a4-fcee-400d-a9c9-904b990d381d?start_time=2026-12-07+02%3A09%3A44.623950%2B00%3A00) |
| 无需联网的任务 | Analyst 用给定数值算出 60 平方米面积缺口，提供两项取舍。外部搜索调用为 0。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/7dcfe8af-69f9-41d6-9e9d-f7d3a4a6c55a/run/7dcfe8af-69f9-41d6-9e9d-f7d3a4a6c55a?start_time=2026-12-07+02%3A10%3A48.241954%2B00%3A00) |

案例对照保留出版网站和设计机构原始网址。正式任务书中的案例建议保留 `inferred` 来源状态和 `preferred` 优先级。个别并行工具调用被既有 Core 协议拒绝，Analyst 调整为逐条调用后继续交付。 [深圳案例原页](https://www.archina.com/index.php?g=works&m=index&a=show&id=13238) · [邱德拔医院设计机构原页](https://cpgconsultants.com.sg/blog/projects/khoo-teck-puat-hospital-singapore/) · [第 1 版正式任务书](../../z-MediPlanAgent/workspace/acceptance/analyst-web-search-20261207/runs/brief/published-brief.json)

另行抽查了任务书引用的华东院项目报道、B+H 深圳中标方案和 CPG 新加坡项目页。三页均返回 HTTP 200，核对记录同时保留了搜索网址和重定向后的网址。 [原页抽查记录](../../z-MediPlanAgent/workspace/acceptance/analyst-web-search-20261207/source-spot-check.json)

83 项自动化测试和 9 个子测试通过。验收文件检索未发现已配置的实际腾讯云凭据。 [站点工具实测](../../z-MediPlanAgent/workspace/acceptance/analyst-web-search-20261207/adapter-site-check.json)

建议下一轮抽查同一案例的设计竞赛稿、规划修订和竣工资料，验证 Analyst 能否说明阶段与面积口径，再将案例用于任务书。
