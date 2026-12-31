# MediPlan V2 知识库

- [原始 PDF](source/documents/) 和 [页面与图表](source/processed/figures/) 来自独立 Git 仓库 [source](source/)，更新时单独同步，并核对 Git LFS 文件及 SHA256SUMS。
- [加工缓存](source/processed/metadata/cache/) 由来源仓库管理。保留目录结构和版本，避免破坏加工记录。
- [运行库](runtime/) 保存 V2 核验后的 PDF、检索索引和活动清单。请通过导入命令更新，勿手改文件名或索引。

在 V2 根目录使用项目 Python 3.12。日常核验和定位使用以下命令。

```sh
python3.12 -I -B -X utf8 . knowledge status
python3.12 -I -B -X utf8 . knowledge search '单人诊室'
```

用搜索结果中的片段编号运行 `python3.12 -I -B -X utf8 . knowledge read ID`，在本机核对资料版本、原页、适用范围和原文。空格分隔的多个词需全部匹配，建议先用“诊室”等单个短词。

[Analyst 的检索工具](../agents/analyst/tools.py)只把片段编号和页码作为定位返回给模型，版本与范围留在本地。命中记录不等于核实条款或确认设计合规。仅在确需更新活动清单时，核验来源后执行 `python3.12 -I -B -X utf8 . knowledge import knowledge/source`。

主仓库仅跟踪本说明。完整资料由独立仓库管理。旧版签名安装仍引用 `workspace/knowledge/`，该处保留迁移时的兼容快照，不随新版导入更新。旧安装迁移前请保留该目录。
