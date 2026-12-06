# MediPlan 知识模块

| 目录 | 用途 |
| --- | --- |
| `documents/` | 本地原始 PDF 文档 |
| `processed/` | 本地解析后的图文知识 |
| `indexes/` | 本地持久化索引 |
| `ingestion/` | 文档解析与知识入库代码 |
| `retrieval/` | 专业知识混合检索代码 |
| `evaluation/` | 知识检索评测代码 |

前三个目录的本地数据由 Git 忽略。模块目前处于初始化阶段。后续接入智能体时，由 `tools/` 提供工具入口。
