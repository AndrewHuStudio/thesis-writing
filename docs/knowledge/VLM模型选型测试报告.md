# MediPlan VLM 模型选型测试报告

本次推荐 **Qwen4-Max 作为主力，Gemini 4 Carbon 作为疑难图纸的复核备选**。Qwen4-Max 在证据归属、空间组织和结构化输出上表现更适合入库。Carbon 的成功回执更快，可用来交叉核查数值和表格，但该 API 路径返回的 JSON 需要验证和修复。Gemini 3.8 Flash 能识图并读出主要表格数值，在本次 APIYI 路径下多次超过读取时限。

## 有代表性的识别与误判

| 样本 | 图面依据 | 实测对照 |
| --- | --- | --- |
| R01 单人诊室 | 图中两个 900 的标注分别对应外部入口与等候区至诊疗区的内门，卫生间面积标 2 m² | Qwen4-Max 识别了两个 900 的位置及卫生间 2 m²。Carbon 也识别出三个分区面积，但把其中一处 900 归给了卫生间入口。 |
| R03 儿科诊室 | 软包台面及诊床帘轨绘在图上，卡通墙面是说明中的可选建议 | Qwen4-Max 保留了图文来源区分。Carbon 在语义总结里把卡通装饰写成了这个案例已经布置的要素。 |
| R04 层流病房 | 护理窗和近旁距地 300 的插座用不同引线标注 | Qwen4-Max 提取出 10、5、12 m² 的三个分区面积及床头出风，也在总结把距地 300 错绑到可开护理窗。Carbon 列出气压控制细节待确认。 |
| R05 心肺复苏室 | 中心为停床范围，入口标 1500，门禁按需 | Flash 把门进一步写成双开门或子母门。Qwen4-Max 保留门扇形式待确认。Carbon 的总结将洁污分区写成设计结果，图面仅能确认操作设施和垃圾桶的布置。 |
| P02 手术单元 | 左图绕中部矩形留空布置多组空间，右图图注为住院病房平面 | Qwen4-Max 识别围绕中部留空的组织，并明确洁污流线无箭头或文字确认。Flash 识别环状结构，却给西北侧指定医护卫生通过屏障。Carbon 把手术室放到留空中心，并写成已形成洁污分离流线。 |
| P03 二层急诊部 | 图例 4、5、6、7、8 依次为创伤室、员工电梯、创伤电梯、病员运送电梯、通往停车场的桥 | Qwen4-Max 与 Flash 还原了这些编号。Carbon 将图面关系写成确定的就诊路径。Qwen4-Max 明确创伤室至创伤电梯的直接通路未标注，同时在总结给出了需要二次核对的分流推断。 |
| F02 急诊科功能构成 | 无方向箭头，正文另解释分诊、快诊与部分急症路径 | Flash 把图文信息连成多条确定路径。Qwen4-Max 给分诊和救护车路径注明正文来源，但仍把底部圆形理解为图面表达的旁路，需要人工复核。 |
| F03 内镜洗消室 | 右侧污镜入口，左侧洁镜出口，干燥后送储镜室来自关联正文 | Qwen4-Max 保留了干燥步骤并指出图文器械对象存在差异。Carbon 的流线把清洗消毒直接接到清洁区，漏掉了处于两者之间的干燥步骤。 |
| T01 单人诊室装备清单 | 14 条装备按家具与设备两个合并单元格归类，“装备清单”横跨两列 | 三款均读出 14 条装备及主要数值。Qwen4-Max 保留了表头的合并层级。Flash 以两列名表达共同表头，Carbon 改写为“大类、装备名称”。 |
| T02 净化用房分级 | I 级的换气栏只写依据房间功能确定截面风速，II–IV 级才有换气次数范围 | 三款均保留 I 级原述，没有补造固定次数。Carbon 的 III 级写成带断行的“10～1 3”，可人工恢复为 10～13，但原输出存在机器解析风险。 |
| T03 医院热水用量续表 | 两页共八条数据，医务人员为 60～130 L／（人·班），洗衣为 15～30 L／kg | 三款均正确保留核心范围、单位与续表关系。Qwen4-Max 另记录“每病床”跨三行及续表两列合并关系。Flash 展开合并单元格后重复了“设施标准”的名称，结构需再核对。 |
| M01 CT 室 | 局部面积分别为 40、15、10 m²，图上无防护铅当量 | Qwen4-Max 和 Carbon 均提取三区面积，并将防护铅当量标为未提供。Carbon 在总结给出约 65 m²，该值来自三个标注加总，图面并无独立总面积标注。 |

## 流水线建设建议

1. 将两份 Markdown 提示词作为独立的可版本化输入，记录图像、局部区域、正文、提示词和模型 ID 的哈希。输入变化时重跑对应图项，旧回答与证据继续留档。
2. 把可解析 JSON、必需字段和证据归属作为进入结构化知识的条件。数值带单位和区域，表格值绑定行、列与单位，图面事实与正文观点分字段，设计推断及存疑值保留来源。
3. 对密集尺寸、跨页表和无箭头的关系图触发二次核对。模型结论冲突时将图面证据及差异送审，尤其是引线归属、局部面积和房间总面积、案例建议与规范语气。
4. 下轮先用 5 个房间详图回归提示词和证据格式，再扩大范围。记录队列等待、请求耗时与超时重试各自的指标，避免慢请求占满处理并发。对账使用单独的日志读取权限以及可匹配的请求标识。

## 实验环境与一致性

- APIYI api.apiyi.com OpenAI Chat Completions。模型 ID 为 gemini-3.8-flash、gemini-4-carbon、qwen4-max。环境为 Windows 和 Python 3.12，2026 年 12 月 6 日起运行。
- 六并发，按样本轮换模型提交顺序。非流式、请求推理档 medium、max_tokens 16384。不同供应商的推理强度实现可能不同。连线超时 20 秒、读取超时 120 秒。指定的瞬时错误最多重试一次。
- 共 18 个样本、54 个正式样本与模型组合。19 张高清原页均已按相同 DPI 从原 PDF 复渲染并核对像素一致。图纸组发送全页与局部，表格组发送目标区域和适用续页。关联正文取自已有解析，结构化答案留在评测端。
- 同一样本三个模型的输入哈希一致。图纸和表格提示词从 Markdown 动态加载。图纸哈希 a7ae1bf0fc9be1d9aa35e638c950b9e82e05f9c581c64fa021df9333ba37db48，表格哈希 b6dac37b57f7eeb7a811f749a1f30ec15f2f5591f7056f9e64274f630c2a781c。[实验协议](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/protocol.json) · [建筑图纸提示词](../../z-MediPlanAgent/prompts/knowledge/vlm_drawing.md) · [表格提示词](../../z-MediPlanAgent/prompts/knowledge/vlm_table.md)
- 当前账户能列出三款指定模型。三者均从无文字提示的 PNG 读出字符序列 Z7K4Q，其中 Carbon 插入换行。[账户模型列表](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/model-list.json) · [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/probe/gemini-3.8-flash/result.json) · [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/probe/gemini-4-carbon/result.json) · [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/probe/qwen4-max/result.json)

## 评分口径

- 由原 PDF 和图面事实建立核查点，按数值、空间语义、表格行列、证据边界分别求适用样本等权平均。无回答按该样本未命中计。证据边界专项抽查来源归属、缺失值和不确定性表达，只有核查点覆盖的陈述参与计分。
- 文字核查采用宽窄字符与排版归一化，人工纠正具有原始回答证据的匹配误判。表格核查检查同一行的数量、规格、单位与对应关系，覆盖预先登记的代表行。
- 结构分由原始严格 JSON（45%）、约定字段覆盖（45%）、非空语义总结（10%）构成。内容评价允许从围栏和包含控制字符的 JSON 文本恢复字段，严格 JSON 项依据原始输出。
- 速度分取最快模型的尝试累计耗时除以该模型同值，再乘 5。成本分使用三款均成功且有完整用量的配对样本，以最低估算费用除以各模型同一组样本费用再乘 5。配对样本的费用用于评分，全批次的实际扣费未知。
- [参考答案](../../z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/reference.md) · [核查点](../../z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/checks.json) · [人工复核记录](../../z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/review.json) · [逐样本计分](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/evaluation.json) · [原 PDF 核对](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/pdf-audit.json)

## 评分与排名

| 模型 | 数值 /25 | 空间语义 /25 | 表格 /15 | 证据边界 /15 | 结构 /10 | 估算成本 /5 | 速度 /5 | 质量与速度 /95 | 综合 /100 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.8 Flash | 13.54 | 15.83 | 14.29 | 3.33 | 3.97 | 5.00 | 1.01 | 51.98 | 56.98 |
| Gemini 4 Carbon | 21.35 | 20.00 | 14.29 | 9.17 | 4.52 | 2.20 | 5.00 | 74.33 | 76.52 |
| Qwen4-Max | 25.00 | 23.33 | 15.00 | 12.50 | 9.44 | 3.00 | 3.83 | 89.11 | 92.11 |

综合排序为 1. Qwen4-Max、2. Gemini 4 Carbon、3. Gemini 3.8 Flash。

## 调用耗时、Token 和成本

| 模型 | 有回答 | 尝试 / 失败 | 严格 JSON / 可恢复对象 | 成功中位数 / P90 秒 | 尝试累计秒 | 输入 / 输出 Token | 用量回执 | 公开价估算 USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.8 Flash | 13 | 26 / 13 | 0 / 13 | 104.02 / 128.80 | 2,994.67 | 35,109 / 39,450 | 13 / 26 | 0.1725 |
| Gemini 4 Carbon | 17 | 20 / 3 | 0 / 17 | 10.85 / 24.97 | 606.00 | 47,566 / 16,331 | 17 / 20 | 0.5169 |
| Qwen4-Max | 18 | 18 / 0 | 17 / 17 | 45.05 / 57.37 | 790.95 | 98,851 / 60,277 | 18 / 18 | 0.4195 |

| 模型 | 输入 | 输出 | 缓存读取 |
| --- | ---: | ---: | ---: |
| Gemini 3.8 Flash | 0.75 | 3.75 | 0.075 |
| Gemini 4 Carbon | 4 | 20 | 0.2 |
| Qwen4-Max | 1.5 | 4.5 | 0.075 |

单价单位为 USD／百万 Token，按 APIYI 公示 Default 分组倍率。估算只计有用量的正式请求，缺少缓存数据时按未命中估算。账户的逐笔账单需日志读取令牌，本轮环境只提供模型调用凭据，实际扣费和无回执请求的费用未知。探针单列。P90 采用最近秩，尝试耗时包含重试的 HTTP 时间，不含排队及退避等待。[定价快照](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/pricing.json) · [APIYI 账单读取说明](https://docs.apiyi.com/api-capabilities/log-query)

- **Gemini 3.8 Flash**。失败类型 ReadTimeout ×13。缺回答样本 R01、R02、R03、R04、P01。回执模型字段 gemini-3.8-flash。
- **Gemini 4 Carbon**。失败类型 ReadTimeout ×3。缺回答样本 F01。回执模型字段 gemini-4-carbon。
- **Qwen4-Max**。失败类型 无。缺回答样本 无。回执模型字段 qwen4-max。

三模型均有回答和完整用量回执的配对样本共 12 个（R05、P02、P03、F02、F03、D01、D02、T01、T02、T03、M01、M02）。下表只比较这些样本成功回执的用量，超时及重试的费用未计入这一配对比较。

| 模型 | 配对估算 USD | 成功中位秒 |
| --- | ---: | ---: |
| Gemini 3.8 Flash | 0.1570 | 103.18 |
| Gemini 4 Carbon | 0.3574 | 11.03 |
| Qwen4-Max | 0.2614 | 46.70 |

## 原图、局部与三模型输出

每项嵌入实际发送的局部截图，并链接同分辨率原页。模型链接内有回答和尝试元数据。

### R01 单人诊室（独立卫生间）

房间详图。PDF 第 23 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 23 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R01/p023.png)

![R01 单人诊室（独立卫生间）局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R01/p023-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R01/gemini-3.8-flash/result.json) | 无回答 | 数值 0/3 · 空间语义 0/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R01/gemini-4-carbon/result.json) | 收到文本 | 数值 3/3 · 空间语义 2/2 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R01/qwen4-max/result.json) | 严格 JSON | 数值 3/3 · 空间语义 2/2 · 证据边界 1/1 |

### R02 急诊诊室（双入口）

房间详图。PDF 第 25 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 25 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R02/p025.png)

![R02 急诊诊室（双入口）局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R02/p025-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R02/gemini-3.8-flash/result.json) | 无回答 | 数值 0/3 · 空间语义 0/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R02/gemini-4-carbon/result.json) | 收到文本 | 数值 3/3 · 空间语义 2/2 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R02/qwen4-max/result.json) | 严格 JSON | 数值 3/3 · 空间语义 2/2 · 证据边界 1/1 |

### R03 儿科诊室（小儿）

房间详图。PDF 第 45 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 45 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R03/p045.png)

![R03 儿科诊室（小儿）局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R03/p045-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R03/gemini-3.8-flash/result.json) | 无回答 | 数值 0/3 · 空间语义 0/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R03/gemini-4-carbon/result.json) | 收到文本 | 数值 3/3 · 空间语义 2/2 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R03/qwen4-max/result.json) | 严格 JSON | 数值 3/3 · 空间语义 2/2 · 证据边界 1/1 |

### R04 骨髓移植层流病房

房间详图。PDF 第 65 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 65 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R04/p065.png)

![R04 骨髓移植层流病房局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R04/p065-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R04/gemini-3.8-flash/result.json) | 无回答 | 数值 0/3 · 空间语义 0/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R04/gemini-4-carbon/result.json) | 收到文本 | 数值 3/3 · 空间语义 2/2 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R04/qwen4-max/result.json) | 严格 JSON | 数值 3/3 · 空间语义 2/2 · 证据边界 0/1 |

### R05 心肺复苏室

房间详图。PDF 第 81 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 81 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R05/p081.png)

![R05 心肺复苏室局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/R05/p081-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R05/gemini-3.8-flash/result.json) | 收到文本 | 数值 3/3 · 空间语义 3/3 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R05/gemini-4-carbon/result.json) | 收到文本 | 数值 3/3 · 空间语义 3/3 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/R05/qwen4-max/result.json) | 严格 JSON | 数值 3/3 · 空间语义 3/3 · 证据边界 1/1 |

### P01 首层平面

建筑平面图。PDF 第 124 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 124 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/P01/p124.png)

![P01 首层平面局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/P01/p124-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P01/gemini-3.8-flash/result.json) | 无回答 | 数值 0/1 · 空间语义 0/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P01/gemini-4-carbon/result.json) | 收到文本 | 数值 1/1 · 空间语义 2/2 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P01/qwen4-max/result.json) | 收到文本 | 数值 1/1 · 空间语义 1/2 · 证据边界 1/1 |

### P02 手术单元平面

建筑平面图。PDF 第 139 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 139 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/P02/p139.png)

![P02 手术单元平面局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/P02/p139-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P02/gemini-3.8-flash/result.json) | 收到文本 | 数值 1/1 · 空间语义 2/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P02/gemini-4-carbon/result.json) | 收到文本 | 数值 1/1 · 空间语义 0/2 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P02/qwen4-max/result.json) | 严格 JSON | 数值 1/1 · 空间语义 2/2 · 证据边界 1/1 |

### P03 二层平面，急诊部

建筑平面图。PDF 第 183 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 183 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/P03/p183.png)

![P03 二层平面，急诊部局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/P03/p183-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P03/gemini-3.8-flash/result.json) | 收到文本 | 数值 2/2 · 空间语义 2/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P03/gemini-4-carbon/result.json) | 收到文本 | 数值 2/2 · 空间语义 2/2 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/P03/qwen4-max/result.json) | 严格 JSON | 数值 2/2 · 空间语义 2/2 · 证据边界 1/1 |

### F01 器具准备区域配置树状图

功能关系与流线。PDF 第 100 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 100 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/F01/p100.png)

![F01 器具准备区域配置树状图局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/F01/p100-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F01/gemini-3.8-flash/result.json) | 收到文本 | 数值 1/1 · 空间语义 2/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F01/gemini-4-carbon/result.json) | 无回答 | 数值 0/1 · 空间语义 0/2 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F01/qwen4-max/result.json) | 严格 JSON | 数值 1/1 · 空间语义 2/2 · 证据边界 0/1 |

### F02 大型医院急诊科的典型组成部分

功能关系与流线。PDF 第 113 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 113 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/F02/p113.png)

![F02 大型医院急诊科的典型组成部分局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/F02/p113-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F02/gemini-3.8-flash/result.json) | 收到文本 | 空间语义 2/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F02/gemini-4-carbon/result.json) | 收到文本 | 空间语义 2/2 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F02/qwen4-max/result.json) | 严格 JSON | 空间语义 2/2 · 证据边界 0/1 |

### F03 内镜洗消室洁污流线

功能关系与流线。PDF 第 163 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 163 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/F03/p163.png)

![F03 内镜洗消室洁污流线局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/F03/p163-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F03/gemini-3.8-flash/result.json) | 收到文本 | 数值 2/2 · 空间语义 2/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F03/gemini-4-carbon/result.json) | 收到文本 | 数值 2/2 · 空间语义 1/2 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/F03/qwen4-max/result.json) | 严格 JSON | 数值 2/2 · 空间语义 2/2 · 证据边界 1/1 |

### D01 部门分布示意

建筑设计示意。PDF 第 174 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 174 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/D01/p174.png)

![D01 部门分布示意局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/D01/p174-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/D01/gemini-3.8-flash/result.json) | 收到文本 | 空间语义 3/3 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/D01/gemini-4-carbon/result.json) | 收到文本 | 空间语义 3/3 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/D01/qwen4-max/result.json) | 严格 JSON | 空间语义 3/3 · 证据边界 1/1 |

### D02 诊疗中心轴测图

建筑设计示意。PDF 第 257 页。[医院建筑设计指南](../../z-MediPlanAgent/knowledge/documents/books/医院建筑设计指南.pdf) · [第 257 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/D02/p257.png)

![D02 诊疗中心轴测图局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/D02/p257-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/D02/gemini-3.8-flash/result.json) | 收到文本 | 空间语义 3/3 · 证据边界 1/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/D02/gemini-4-carbon/result.json) | 收到文本 | 空间语义 3/3 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/D02/qwen4-max/result.json) | 严格 JSON | 空间语义 3/3 · 证据边界 1/1 |

### T01 单人诊室装备清单

复杂表格。PDF 第 24 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 24 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T01/p024.png)

![T01 单人诊室装备清单局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T01/p024-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T01/gemini-3.8-flash/result.json) | 收到文本 | 表格 6/7 · 证据边界 1/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T01/gemini-4-carbon/result.json) | 收到文本 | 表格 6/7 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T01/qwen4-max/result.json) | 严格 JSON | 表格 7/7 · 证据边界 1/1 |

### T02 表 7.2.2 净化用房的分级标准

复杂表格。PDF 第 68 页。[综合医院建筑设计标准](../../z-MediPlanAgent/knowledge/documents/standards/综合医院建筑设计标准.pdf) · [第 68 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T02/p068.png)

![T02 表 7.2.2 净化用房的分级标准局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T02/p068-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T02/gemini-3.8-flash/result.json) | 收到文本 | 表格 6/6 · 证据边界 1/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T02/gemini-4-carbon/result.json) | 收到文本 | 表格 6/6 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T02/qwen4-max/result.json) | 严格 JSON | 表格 6/6 · 证据边界 1/1 |

### T03 表 6.4.1 医院生活热水用水量定额及续表

复杂表格。PDF 第 59、60 页。[综合医院建筑设计标准](../../z-MediPlanAgent/knowledge/documents/standards/综合医院建筑设计标准.pdf) · [第 59 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T03/p059.png) · [第 60 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T03/p060.png)

![T03 表 6.4.1 医院生活热水用水量定额及续表局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T03/p059-detail.png)

![T03 表 6.4.1 医院生活热水用水量定额及续表局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/T03/p060-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T03/gemini-3.8-flash/result.json) | 收到文本 | 表格 6/6 · 证据边界 1/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T03/gemini-4-carbon/result.json) | 收到文本 | 表格 6/6 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/T03/qwen4-max/result.json) | 严格 JSON | 表格 6/6 · 证据边界 1/1 |

### M01 CT 室

图文混排与密集标注。PDF 第 154 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 154 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/M01/p154.png)

![M01 CT 室局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/M01/p154-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/M01/gemini-3.8-flash/result.json) | 收到文本 | 数值 4/4 · 空间语义 2/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/M01/gemini-4-carbon/result.json) | 收到文本 | 数值 3/4 · 空间语义 2/2 · 证据边界 1/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/M01/qwen4-max/result.json) | 严格 JSON | 数值 4/4 · 空间语义 2/2 · 证据边界 1/1 |

### M02 肛肠科诊室

图文混排与密集标注。PDF 第 31 页。[医疗功能房间详图3](../../z-MediPlanAgent/knowledge/documents/books/医疗功能房间详图3.pdf) · [第 31 页全图](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/M02/p031.png)

![M02 肛肠科诊室局部](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/images/M02/p031-detail.png)

| 模型 | 回执 | 核查点命中 |
| --- | --- | --- |
| [Gemini 3.8 Flash](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/M02/gemini-3.8-flash/result.json) | 收到文本 | 数值 1/2 · 空间语义 1/2 · 证据边界 0/1 |
| [Gemini 4 Carbon](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/M02/gemini-4-carbon/result.json) | 收到文本 | 数值 1/2 · 空间语义 1/2 · 证据边界 0/1 |
| [Qwen4-Max](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw/M02/qwen4-max/result.json) | 严格 JSON | 数值 2/2 · 空间语义 1/2 · 证据边界 1/1 |

## 复现与留档

从仓库根目录运行。依赖为 requests、python-dotenv、Pillow、PyMuPDF。重新评分与生成报告可离线执行。已记录结果会跳过，开始独立复测前应保留现有工作目录。原始 HTTP 正文保留在每个样本和模型下的 attempt-N.body，超时仅留存尝试元数据。

```powershell
python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/prepare.py
python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/prepare.py --verify-pdf
python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/run.py --probe
python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/run.py --workers 6
python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/score.py
python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/report.py
```

[原始响应目录](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/raw) · [样本、完整上下文与输入图像哈希](../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection/samples.json)
