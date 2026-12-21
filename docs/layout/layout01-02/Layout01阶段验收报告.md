# MediPlan Layout 01 阶段验收报告

Layout 01 通过后端基础验收。V2 已注册独立的 `floor_layout` 成果，Layout 能通过离线预检读取当前正式任务书和第 4 版 `ready` 拓扑。10、11、35 个空间实例的三份正式交接成果均通过预检。正式设计委派保持关闭，几何生成、专业测量和方案验收从 Layout 02 开始。 [Layout 开发方案](Layout开发方案.md)

## 1. 版本与交付

开发基线为本地 `f4149fa7`，复用当前 Core、LangGraph 及上游正式成果接口。新增内容限定在 V2 后端。版本注册接入 `mediplan.py`，Layout 仅获准读取项目、任务书、拓扑和自身成果，Lead 的可委派角色仍为 Analyst、Topology 与 Reviewer。几何候选的 Schema 及存储用法已在隔离的 SQLite 测试库检验。 [角色权限](../../../z-MediPlanAgent/agents/layout.py) · [角色提示词](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/prompts/layout.md) · [组装入口](../../../z-MediPlanAgent/mediplan.py)

| 交付 | 验收依据 |
| --- | --- |
| 正式输入预检 | 要求指定的任务书和第 4 版拓扑均当前有效，重算拓扑就绪条件。实例、入口分配、显式通行和经由流线沿用上游结构。场地边界、可建范围和入口接近点携带来源。 |
| 版本化几何候选 | 空间 ID 沿用拓扑实例，保留任务书房间 ID 或补充空间空值。多边形、孔洞及开口段可保存与回读。候选仅能标记为 `unverified`，允许记录仍待落实的开口。 |
| 权限与依赖 | 验证当前读取、历史读取、幂等写入、并发修订冲突、上游变更失效，以及过期来源拒绝。现有 Graph 保留三类已启用委派，Layout 节点与完成标准均未开放。 |

[契约实现](../../../z-MediPlanAgent/tools/layout_contract.py) · [独立测试](../../../z-MediPlanAgent/tests/test_layout_contract.py) · [联合成果预检脚本](../../../z-MediPlanAgent/experiments/layout01_input_audit.py)

## 2. 联合成果与测试场地

从联合验收 SQLite 以只读方式打开原库，备份至临时库后走现有 Store 和 Layout 输入预检。任务书与拓扑为联合验收正式成果，仍属于原合成委托。场地形状、可建区域和室外接近点是本次补充的测试假设。实际建筑布置、入口门洞、动线和专业符合性均待后续工具核验。 [联合验收报告](../../lead/Lead、Analyst、Topology三智能体联合稳定性验收报告.md) · [本机预检记录](../../../z-MediPlanAgent/workspace/acceptance/layout01-20261211/joint-inputs.json)

| 用例 | 任务书修订 / 拓扑修订 | 实例 / 入口实例 / 入口分配 | 直接通行 / 流线路径 / 经由路径 | 测试场地 |
| --- | --- | --- | --- | --- |
| 模糊需求确认 `ambiguous-recovered` | 1 / 4 | 10 / 1 / 1 | 9 / 13 / 0 | 30 × 30 m 用地，24 × 22 m 试验可建矩形，南侧接近点 (15, 0) m。 |
| 明确需求 `explicit-retest` | 1 / 3 | 11 / 1 / 2 | 10 / 14 / 0 | 沿用同尺寸测试场地与南侧接近点。两项入口分配仍分别记录。 |
| 需求变更 `change` | 2 / 6 | 35 / 3 / 3 | 56 / 54 / 5 | 60 × 55 m 用地，47 × 40 m 试验可建矩形。主入口、服务入口、员工入口的接近点依次为 (30, 0)、(60, 39)、(0, 33) m。 |

三份拓扑成果的结构版本均为 4，阻塞项均为空。前两案任务书记载的用地为 900 m²、建筑面积目标为 360 m²，可建面积待定。第三案用地 3,300 m²、可建面积 1,880 m²、建筑面积目标 1,350 m²。测试矩形保留正式用地面积和第三案可建面积，前两案试验可建面积为 528 m²，继续保留其假设状态。测试场地没有改写正式任务书面积或拓扑。 [来源与坐标明细](../../../z-MediPlanAgent/workspace/acceptance/layout01-20261211/joint-inputs.json)

## 3. 测试与结果

从 `z-MediPlanAgent/` 在现有项目虚拟环境复现。本地使用 Python 3.12.7、LangGraph 1.2.25、jsonschema 4.26.0、pytest 9.2.0。预检脚本将结果打印为 JSON，正式来源库以只读方式打开。

```powershell
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe experiments/layout01_input_audit.py
./.venv/Scripts/python.exe mediplan.py start --help
./.venv/Scripts/python.exe studio.py --help
```

| 检查 | 结果 |
| --- | --- |
| 全量 Python 回归 | 158 项测试及 21 个子测试。覆盖原有 Core、Analyst、Topology 和新增 Layout 契约测试。 [本机测试记录](../../../z-MediPlanAgent/workspace/acceptance/layout01-20261211/pytest.txt) |
| 输入前置条件 | 拒绝旧结构、阻塞版、篡改就绪标志、错用入口 ID 和缺少项目记录修订号。三份正式用例均通过当前性和结构核对。 |
| 候选、修订及历史 | 拒绝缺漏实例、重复 ID、房间映射错误、非正式开口和自称已通过的审查状态。确认修订保留旧版、幂等重放维持原修订号、并发旧修订遭拒。分别验证拓扑、任务书和场地来源变化会使依赖几何失效。 |
| CLI 与 Studio 组装 | 两个命令入口可载入，Layout 未列入 CLI 专业任务类型。在隔离 SQLite 中导入 Studio 的真实 Graph，核对三个已开放专业子图。 [Studio 图组装回执](../../../z-MediPlanAgent/workspace/acceptance/layout01-20261211/studio-graph.txt) |
| V1 技术资产抽检 | 在 Shapely 2.2.0 中执行了旧版共墙开口、角点相接、短边不足开门和退线内面积计算。按既有几何容差检查实际门洞的位置和长度。配置指向的旧版布局权重及预测模块缺失，模型初排依据接口代码评估。 [本机抽检](../../../z-MediPlanAgent/workspace/acceptance/layout01-20261211/v1-helper-smoke.txt) |
| Layout 真实模型、LangSmith 与几何 | 本阶段执行 0 次模型调用，无 Layout Trace、实测几何或 SVG，模型版本与随机种子不适用。正式发布、Rhino 运行和前端联调留待专业后端完成。 |

第一次全量运行有 1 项新增测试失败。该用例预期 Store 先返回契约错误，实际由 Core 的严格 JSON 编码先拒绝非有限数。已将用例拆为离线契约校验和 Store 编码检查，确认均拒绝该输入且未创建成果版本。 [首次测试记录](../../../z-MediPlanAgent/workspace/acceptance/layout01-20261211/pytest-initial.txt)

## 4. 剩余工作

Layout 02A 先实现独立几何校验与 SVG，至少覆盖空间面积与范围、重叠、真实开口、规定入口与流线的连续可达。用无门共墙、缩短开口、门洞偏离共墙和限制穿越等反例检验校验器。Layout 02B 再用同一校验器比较 10、11 实例的真实生成候选及 35 实例多入口的求解表现。

Layout 的正式发布工具、局部修订回执、基于实测的结构化反馈和完成标准需随真实几何能力接入。Reviewer 复验应绑定任务书、拓扑、几何及测量版本，能够定位问题对象与坐标。正式委派开启后，再通过 CLI 与 Studio 验证实际模型决策、长程恢复及 `MediPlan-V2` 追踪。 [阶段规划与验收条件](Layout开发方案.md#6-分阶段开发与验收)
