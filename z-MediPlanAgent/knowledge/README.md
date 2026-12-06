# MediPlan 知识模块

| 目录 | 用途 |
| --- | --- |
| `documents/` | 原始资料。分为建筑设计规范（`standards/`）、专业书籍（`books/`）、学术文献（`papers/`）和设计指南（`guidelines/`）。 |
| `processed/` | 加工成果。基础阶段写入 `markdown/`、`tables/`、`figures/`、`metadata/`、`chunks/`，视觉阶段写入 `vision/`。 |
| `indexes/` | 本地持久化索引。分为向量索引（`vector/`）和 BM25 关键词索引（`bm25/`）。 |
| `ingestion/text/` | 基础知识加工，负责文档扫描、版本固化、本地解析、切分、证据和质量检查。 |
| `ingestion/vision/` | 视觉增强，读取通过验收的基础知识版本，判断图表的专业价值并提取带证据的结构化知识。 |
| `retrieval/` | 专业知识检索引擎，负责关键词检索、语义检索、混合召回、重排序和证据溯源。 |
| `evaluation/` | 支持硕士论文的知识库评测。`benchmark/` 保存评测数据集，`results/` 保存对照实验结果和加工质量报告。 |
| `service/` | 面向四个专业智能体的统一知识服务，负责统一检索接口、证据数据模型和检索结果标准化。接入时由 `tools/` 暴露智能体工具，统一调用此服务。 |

原始资料、加工成果和索引的数据保存在本地，由 Git 忽略。评测目录可归档适合纳入版本管理的论文实验资料。

## 基础知识加工

从 `z-MediPlanAgent/` 执行下列命令。加工进程可使用带有 `knowledge/requirements-ingestion.txt` 依赖的独立 Python 环境。MinerU 仍使用自己的虚拟环境和本地权重。

```powershell
python -m knowledge.ingestion.text --pilot --jobs 2
python -m knowledge.ingestion.text --jobs 2
python -m pytest -q tests/test_knowledge_ingestion.py
```

第一条命令处理两份代表资料。质量汇总中两份资料均为 `processed` 后，第二条处理资料目录中的全部 PDF。日常更新可直接运行第二条命令。也可用可重复的 `--file` 参数指定相对于 `documents/` 的文件路径。默认每 24 页生成一个解析检查点。解析失败时先重试，再缩小页段，直到定位失败页。再次运行会复用已校验的页段。需要重新生成切片和证据时使用 `--rebuild`。

默认 MinerU 目录是 `D:/AI-Tools/MinerU`。其他安装可设置 `MEDIPLAN_MINERU_ROOT`，或通过 `--mineru-kit`、`--mineru-home` 显式指定。加工要求本地模型校验通过，输入文件始终在本机处理。

`python -m knowledge.ingestion` 是原有命令的兼容入口。基础阶段的六个签名源文件按原始字节迁移，签名中的逻辑文件名保持一致。解析档位、原件版本、依赖版本和页段配置继续参加缓存判断。

`--jobs` 以独立进程并行处理不同文档，各进程独立打开原件并记录 PyMuPDF 的逐页诊断。 [PyMuPDF 进程并行文档](https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html)

### 数据与证据

- `processed/metadata/inventory.json` 记录每份文件的 SHA-256、页数、解析档位、版本和结果路径。以处于 `processed` 且质量通过的条目为可用版本。文件被替换时重新计算哈希，已锁定的版本不匹配时标记 `version_conflict`，旧产物仍可追溯。
- `processed/metadata/quality-report.md` 提供可读的批次报告。`quality-summary.json` 提供机器可读的同批汇总。每份文件还有独立质量 JSON，包含缺页、证据失败、待复核项和触发原因。失败文件保留成功页成果，重跑时接续处理。
- 规范使用 Standard，加工单位是按编号组织的条文，维持条内子项、跨页正文和关联表格。已删除条文留存原文和状态。对已核验版本，正文、条文说明、前言和公告采用原件页段明确标识。原文字层用于复核条文编号覆盖。经原页核对的个别漏识别，在指定版本中保留原文、区域和校补来源。
- 图文书籍使用 Advanced。《医疗功能房间详图集 III》按原件编号标题归组，收录完整房间页段，并以附录独立核对房间编码。两处编码有冲突时保留各自的原页证据和冲突状态，确定编码留空。没有可核验房间目录的图文书按章节组织。
- 每个知识单元关联冻结原件、PDF 物理页码和高清 PNG。可定位的图、表和公式另有基于原件的区域裁切。数据区分原件文字转录、图内 OCR 候选、模型描述和原件图像。图纸尺寸、设备清单与图内标注仍需按证据复核，流水线不会生成推导值。

## 视觉增强加工

从 `z-MediPlanAgent/` 独立运行。安装 `knowledge/requirements-vision.txt` 的依赖，并沿用 APIYI 的 `APIYI_BASE_URL` 和 `APIYI_API_KEY`。Qwen4-Max 和 Gemini 4 Carbon 可用专用环境变量 `MEDIPLAN_VISION_MODEL`、`MEDIPLAN_VISION_REVIEW_MODEL` 或 CLI 参数设置。

```powershell
python -m knowledge.ingestion.vision --pilot --list
python -m knowledge.ingestion.vision --pilot --workers 4
python -m knowledge.ingestion.vision --screen-only --workers 6 --screen-batch 12
python -m knowledge.ingestion.vision --workers 4 --limit 24
python -m pytest -q tests/test_knowledge_ingestion.py tests/test_knowledge_vision.py
```

`--file` 选择清单中的资料，`--item` 选择 `--list` 返回的候选 ID，均可重复传入。`--limit` 控制本次新增提取的候选数，A 级先于 B 级。`--review` 允许 Carbon 参与待复核项或显式指定项，`--review-limit` 控制复核数量。例如可用 `--item <ID> --review --limit 0` 复查已加工目标。

- **输入。** 以 `processed/metadata/inventory.json` 中质量通过的文档版本为准，沿用知识单元、表格转录、高清证据图及其 SHA-256。跨页表按表号和相邻页关联，各页证据分别保留。视觉阶段直接读取既有 PNG。
- **筛选。** 按 `ingestion/vision/policies.json` 中的资料策略和 `prompts/knowledge/vlm_value.md`，使用缩略图、图注和邻近正文批量判断 A/B/C 与处理动作。通过原页复核的简单表格、图像和关联语境完全相同的重复项可直接跳过，跳过原因仍写入记录。
- **产物。** `processed/vision/items/<候选 ID>/<阶段>/<签名>.json` 关联知识单元 ID、源 PDF 版本、基础加工批次和证据 ID。原始模型回执在 `processed/vision/receipts/`，本次运行的输入签名、记录链接、等级与状态分布、用量和耗时在 `processed/vision/runs/`。
- **证据。** 图纸和表格沿用选型试验的提示词，并叠加 `vlm_evidence.md` 的证据协议。图面事实、正文事实、推断和待核项分开保存。结构通过的结果仍需凭原图核实专业结论。Carbon 回执单独留档，交由复核确认。
- **增量。** 签名基于源版本、证据、上下文、提示词、模型和请求参数。同一签名的完成项可以续用，失败项可在下次运行重试。更新提示词、模型或输入后另存新签名；筛选和提取使用各自的提示词版本。
- **统计。** 用量来自 API 回执。若本机留有选型实验的 APIYI 定价快照，按其公布费率估算成本，逐笔扣费及超时后发生的费用按未知处理。

真实运行与证据核对见 [VLM 图文增强验收报告](evaluation/VLM图文增强验收报告.md)。

### 下一阶段 RAG 检索

第一个可验收版本应从 `inventory.json` 增量构建索引。索引键使用来源版本和知识单元 ID，按文档版本整批替换。先把条文编号、标准编号、房间编码和常用术语做成精确查询与 BM25 基线，再增加本地中文向量检索，用同一评测集判断混合召回及重排是否改善结果。表格和图纸随所属条文或房间返回，避免只命中脱离上下文的一行。

本轮视觉增强语料以[全库汇总](../workspace/acceptance/vision-bulk-continuation-20261206/final-summary.json)为准。按条目状态 `enhanced` 选取 699 项。69 项 `needs_review` 保留原始证据和回执，排除在本轮 RAG 语料之外，本轮停止修复。543 项 `skipped` 保留筛选记录。基础正文、表格和原图证据沿用各自的入库及引用口径。

基线可用 SQLite 保存单元、结构化过滤字段和关键词索引。中文按专业术语及字对分词，条款编号保留原样并同时存储归一化写法。检索入口接受自然语言、资料类型、适用版本和结果数量。具备语义索引后，先融合关键词与向量结果，再以同一条文或房间为单位去重，并保留各路召回依据。

检索结果至少返回单元 ID、资料身份、引用状态、物理页码、证据区域和待复核状态。查询规范要求时只将经版本门禁的正文条文列为依据。删除条文可以解释版本差异，条文说明可以补充语境。图纸 OCR 和模型描述用于找图，引用尺寸、设备数量等关键值时回看原图。

对编码冲突，两种印刷值都用于查找同一个房间，结果并列展示对应页码和证据，并提示待复核状态。

建议为规范编号、跨页条文、多条约束联合查询、房间编码、同名房间、图文定位、版本冲突和无答案各准备人工标注题。先验收引用页和证据区域，再报告 Recall@5、MRR@10、来源版本命中率与无答案误答率。首轮门槛应包含旧版误引、删除条文误用和未复核尺寸作为确定值三项均为零。检索和证据读通后，再通过 `service/` 与现有工具接入 Analyst。
