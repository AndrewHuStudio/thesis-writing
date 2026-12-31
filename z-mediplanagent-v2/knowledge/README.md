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

## 结构化检索与回读

四角色共用 [find_evidence、read_evidence、record_decision](../agents/knowledge.py)。本机的 `knowledge/source/` 需含 `SHA256SUMS`、`indexes/retrieval.sqlite3` 和对应的加工清单，且与运行库版本一致。无需启动外部向量查询或远程重排。没有该索引时，仍可使用旧的片段定位。

在 V2 根目录用配置好的 Python 运行以下命令。先搜索，选取返回记录中的 id，再用 inspect 读取本机原文、关联物理页和检查提示。两种索引的 ID 不混用。

```sh
python -I -B -X utf8 . knowledge find '无障碍 3.6.1'
python -I -B -X utf8 . knowledge inspect ID
```

任务中的 K 编号只在当前任务内有效。原文不进入角色上下文。使用者可在本机 result.json 的 references 中由 ref 查 id。角色本人按编号回读后，才能采纳对应的已核释义。未核条文、图表、指南和专用示例不得直接生成强制要求。设施复核项没有实测证据时仍待核。

主仓库仅跟踪本说明。完整资料由独立仓库管理。旧版签名安装仍引用 `workspace/knowledge/`，该处保留迁移时的兼容快照，不随新版导入更新。旧安装迁移前请保留该目录。
