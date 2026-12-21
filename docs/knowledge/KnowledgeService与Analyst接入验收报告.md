# MediPlan Knowledge Service 与 Analyst 接入验收

2026 年 12 月 7 日，MediPlan V2 通过现有 CLI 验证了 Analyst 的知识查询、证据读取和任务书编制。发布的第 1 版任务书引用双入口急诊诊室详图和说明正文，并把证据转化为本项目的流线及入口布置建议。

## 服务与权限

`KnowledgeService.search` 复用已发布的 SQLite 索引、BM25、向量召回和重排。`read_evidence` 按记录、物理页或证据区域返回原文转录、图注、已有视觉观察及冻结 PDF 与裁图链接。结果标注资料版本、条文状态和视觉观察的复核状态。Rerank 分数只表示相关性。

通过现有 Tool 注册给 Analyst 授权 `search_professional_knowledge` 和 `read_knowledge_evidence`。首轮模型会把书名填入编号字段，把标准号填入路径字段，导致已有内容检索为空。将资料名和编号统一放入自然语言查询后，真实复测能找到对应证据。需核对指定条号时可开启精确匹配。Analyst 角色提示词、Runtime 提示协议和 Core 执行代码均沿用原版本。

## 真实 CLI 验收

6 个用例最终均完成。真实模型为 `gpt-6.1-sol`，各用例使用独立项目数据库，由 Lead 按既有任务类型委派 Analyst。LangSmith 使用 `MediPlan-V2` 追踪项目和隐藏载荷设置。已通过 LangSmith API 核对实际 Analyst 工具子跨度，细节回执及正式成果保存在本地验收目录。 [CLI 与追踪核对记录](../../z-MediPlanAgent/workspace/acceptance/analyst-knowledge-20261207/verification.json)

| 用例 | 实际结果 | LangSmith |
| --- | --- | --- |
| 模糊门诊需求与功能策划 | 自主查询并读取第 25 页 5.2.2A 和第 24 页 5.1.13，提出候诊、诊查、采血与医护配套关系，将数量、面积和采血设备定量列为待确认。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/52be9646-d4c6-4e6e-ad07-61407bafae82/run/52be9646-d4c6-4e6e-ad07-61407bafae82?start_time=2026-12-06+16%3A14%3A14.383085%2B00%3A00) |
| 功能房间与正式任务书 | 读取双入口急诊诊室详图和正文，把具体布置建议及证据依据写入正式任务书第 1 版。保留已确认的普通诊室数量和面积。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/cf7d42ea-c3e0-4722-a741-41203fc659f7/run/cf7d42ea-c3e0-4722-a741-41203fc659f7?start_time=2026-12-06+16%3A14%3A14.386189%2B00%3A00) |
| 规范条文咨询 | 查读 GB 51039-2014（2024 年版）第 39 页 5.7.3A 正文及第 124 页条文说明，区分独立出入口、缓冲室与污物暂存空间的要求措辞。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/803938a6-dd8c-4f91-ac66-38bd1cc66c5c/run/803938a6-dd8c-4f91-ac66-38bd1cc66c5c?start_time=2026-12-06+16%3A14%3A14.420219%2B00%3A00) |
| 空间组织与交通咨询 | 定位《医院建筑设计指南》第 202 页总平面和第 114 页急诊流线图。首轮 Lead 要求补充版页与图面核验。沿用同一会话明确物理页定位及复核口径后，交付前场共用和门急诊分置两案，以第 112 页正文支持接入类型，并保留案例入口、车路与场地条件待核。 | [首轮 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/46fab4e7-5cff-4191-963f-9a3dd50ac5d0/run/46fab4e7-5cff-4191-963f-9a3dd50ac5d0?start_time=2026-12-06+16%3A17%3A36.394012%2B00%3A00) · [续办 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/3ccca212-986a-49ca-860d-5417ad641a02/run/3ccca212-986a-49ca-860d-5417ad641a02?start_time=2026-12-06+16%3A25%3A08.354139%2B00%3A00) |
| 精确条号无匹配 | 指定版本的 99.99.99 条返回 `no_match`。Analyst 另核对封面和相近候诊条文，将 VR 座位说法列为缺乏条文支持，结论范围限定在已查询的本地索引。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/e9baf7e9-2afe-4e08-8b98-2ab61c761b6d/run/e9baf7e9-2afe-4e08-8b98-2ab61c761b6d?start_time=2026-12-06+16%3A17%3A45.317237%2B00%3A00) |
| 检索降级 | 在独立 CLI 进程模拟 Embedding 模型配置与索引失配。服务回执标明降级为 BM25，Analyst 仍检索到 5.7.3A 并读取第 39 页正文，结论注明本地词法检索口径。 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/14b7f194-f301-4f22-8432-103837207602/run/14b7f194-f301-4f22-8432-103837207602?start_time=2026-12-06+16%3A17%3A46.452558%2B00%3A00) |

空间组织用例的两张图均从 Analyst 证据回执定位到原图，独立检查确认冻结 PDF 的 SHA-256 与索引版本一致，裁图文件可读。第 202 页总平面命中记录缺少可用视觉观察；第 114 页急诊流线图返回 8 条附证据 ID 的视觉观察。第 202 页的原图链接可用于复核具体入口和车路关系。 [两张图的原件核对记录](../../z-MediPlanAgent/workspace/acceptance/analyst-knowledge-20261207/retake/circulation/verified-source-locators.json)

## 任务书证据

Analyst 先找到《医疗功能房间详图3》第 25 页的平面布局图 0025-0006，并读取同页正文 0025-0005。正式第 1 版任务书把工作区靠医护后走廊、诊查区靠患者入口，以及患者入口保留通行空间和隐私设施作为带来源的策划建议。已确认的普通诊室为 2 间、每间净面积 20 平方米，急诊诊室面积继续待确认。案例尺寸沿用原有核验状态。5 个咨询或核验用例均未写入正式任务书。 [第 1 版任务书](../../z-MediPlanAgent/workspace/acceptance/analyst-knowledge-20261207/retake/brief/published-brief.json)

## 回归

78 项自动化测试及 9 个子测试通过，覆盖现有 Core、Analyst 和任务书回归，并补充资料类别与版本筛选、精确条号缺失、证据读取、过期记录、权限、索引不可访问及 BM25 降级。真实运行中，个别模型步骤同时发出多个工具调用，Core 按现有协议拒绝该批次，Analyst 改为逐条调用并继续交付。

建议下一轮优先复测同名房间与仅有图注的图纸。检查专业分析回执能否把物理页、证据区域和复核缺口一次传到 Lead，再扩展到其他专业智能体。
