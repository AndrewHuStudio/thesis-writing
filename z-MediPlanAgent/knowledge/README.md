# MediPlan 知识模块

| 目录 | 用途 |
| --- | --- |
| `documents/` | 原始资料。分为建筑设计规范（`standards/`）、专业书籍（`books/`）、学术文献（`papers/`）和设计指南（`guidelines/`）。 |
| `processed/` | 加工成果。基础阶段写入 `markdown/`、`tables/`、`figures/`、`metadata/`、`chunks/`，视觉阶段写入 `vision/`。 |
| `indexes/` | 本地持久化索引。`retrieval.sqlite3` 保存语料、向量缓存、BM25 索引及构建版本。 |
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

真实运行与证据核对见 [VLM 图文增强验收报告](../../docs/knowledge/VLM图文增强验收报告.md)。

## 统一语料与检索

从 `z-MediPlanAgent/` 使用 Python 3.12 或更高版本。模型通过 APIYI 调用，沿用 `.env` 的 `APIYI_BASE_URL` 与 `APIYI_API_KEY`。可用 `APIYI_EMBEDDING_MODEL` 和 `APIYI_RERANK_MODEL` 单独配置，默认分别为 `text-embedding-3-large` 和 `qwen3.7-text-rerank`。智能体仍读取 `APIYI_MODEL`。

```powershell
python -m pip install -r knowledge/requirements-retrieval.txt
python -m knowledge.retrieval build
python -m knowledge.retrieval status
python -m knowledge.retrieval search "双入口急诊诊室的平面详图" --kind drawing
python -m knowledge.retrieval search "GB 51039-2014 第 5.7.3A 条" --normative --mode bm25
```

- **语料。** 构建读取 `inventory.json` 中通过质量门禁的活动版本、现有知识单元、表格和图纸证据。视觉增强默认读取本轮全库汇总，可用 `build --vision-summary` 指定新版清单。699 项 `enhanced` 并入对应图表。69 项 `needs_review` 和 543 项 `skipped` 的增强内容留在加工记录。原件仍可通过基础证据定位。 [全库汇总](../workspace/acceptance/vision-bulk-continuation-20261206/final-summary.json)
- **更新。** 重复执行 `build` 即可增量更新。来源版本、记录和模型配置参与构建签名。文本相同且模型配置一致时复用向量，新增或变化的文本分批调用 API。一个事务发布记录、分段和 BM25 的变更。若构建失败，已发布版本仍可读，已成功缓存的批次可续用。更换 Embedding 配置后需重建向量。更换 Rerank 配置即时生效。可在子命令前加 `--index` 指定其他数据库。
- **检索。** 默认融合 FTS5 BM25 与向量余弦召回，再用 APIYI Rerank 对候选评分。最终结果融合候选原排名和重排排名。可用 `--mode bm25` 离线查找，用 `--mode dense` 单独检查语义召回，或用 `--no-rerank` 检查召回排序。支持按 `--kind` 与清单相对路径 `--source` 筛选。条文号、表号和房间编码可用原格式查询，匹配时统一全角字符和编号中的空格。
- **证据。** 结果带来源 SHA-256、原件快照、原知识单元 ID、PDF 物理页码、区域与证据图路径。路径相对于 `knowledge/processed/`。图表命中保留对应的原图或续页区域。房间编码冲突在房间结果中保留两类来源和页码。`--normative` 只返回已锁定本地版本的有效正文条文。引用图纸尺寸或表中关键值时用原图核对。

[统一索引验收报告](../../docs/knowledge/RAG统一索引验收报告.md)

## Knowledge Service

`knowledge.service.KnowledgeService` 提供两个只读入口。 `search(query, ...)` 可按知识类型、资料类别、资料路径、准确版本名称及编号筛选。结果包含知识片段、资料版本、物理页码和原件或图表定位。 `read_evidence(record_id, ...)` 按页或区域定位证据，可读取现有原文转录、图注及带标签的视觉观察，并给出冻结 PDF 与证据图的本地位置。

普通查询使用混合检索。远程模型不可用或与索引向量配置不一致时，查询改用本地 BM25，并在 `warnings` 中说明降级。查无匹配时返回 `no_match`，索引不可访问时返回 `unavailable`。证据文件不全时，证据回执返回 `partial` 并列出缺项。相关性分数用于排序，引用类型和来源状态由证据元数据提供。

Analyst 通过现有工具注册使用 `search_professional_knowledge` 和 `read_knowledge_evidence`。前者接受自然语言及可选类别，明确核对字面编号时可开启 `strict_reference`。后者用检索记录 ID 和可选 PDF 物理页读取证据。任务书仍由既有草稿和发布工具交付。

[Knowledge Service 与 Analyst 接入验收](../../docs/knowledge/KnowledgeService与Analyst接入验收报告.md)
