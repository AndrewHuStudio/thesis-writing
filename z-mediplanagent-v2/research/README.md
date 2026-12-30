# V2 的本地知识加工与实验复核

在 `z-mediplanagent-v2/` 下运行以下命令。工具只做离线准备和复核，不能签发或恢复设计任务。正式知识读取仍经 [Shared](../shared/knowledge.py)，正式预测仍经 [MediGraph 适配器](../shared/medigraph.py)。

## 用原有 MediGraph 模型验证 V2

保持同级的 [MediGraph](../../m-MediGraph/README.md) 目录和已检出的 Git LFS 权重。使用 [V2 运行说明](../README.md) 中能运行冻结推理的 Python 环境。macOS 的当前解释器需要安装 CPU Torch，Windows 的预测进程使用仓库根目录的 `.venv/gcn-win/Scripts/python.exe`。

```sh
python -I -B research/verify_mlp.py
```

脚本读取 [116 空间教学任务书](../../m-MediGraph/experiments/codex-gcn-design-relations-1226/briefs/Topology-brief-116.json)，只把空间 ID 与五项设计前语义送入预测。用第 3 轮冻结权重评估 6,670 对空间，返回 116 条候选关系。输出是排序分。另一个 290 空间案例未填写这五项语义，仅用于核对任务书。以上均不代表真实设计委托。

## 接入本地知识资料

Git 中只有加工代码、版本指纹和图表复核规则。原件、转录和索引不随源码分发。不要用演示资料填补正式证据。

**已有加工数据包时**，指定含 `documents/` 和 `processed/` 的目录。导入前核对清单是否覆盖需保留的现行文献。导入成功会用整份清单替换活动目录，失败保留原活动目录。不要直接迁移旧数据库。

```sh
python -I -B . knowledge import workspace/knowledge-source
python -I -B . knowledge status
python -I -B . knowledge search "综合医院 单人诊室"
```

从搜索结果选取片段 ID 后运行 `python -I -B . knowledge read ID`，回到原页核对适用条件、表格和尺寸。在用户授权范围内引用。导入规则见 [knowledge_import.py](../shared/knowledge_import.py)。

**只有原始 PDF 时**，在独立环境中安装加工依赖。以下使用 Python 3.12。Windows 将 `bin/python` 换成 `Scripts/python.exe`。本地 MinerU 工具及其权重需要另备，版本检查无需启动 MinerU。

```sh
uv venv --python 3.12 workspace/temp/research
PY=workspace/temp/research/bin/python
uv pip install --python "$PY" -r requirements.txt -r research/requirements-knowledge.txt pytest
"$PY" -B -m research.knowledge --check-sources
```

将合法持有的原件放入 `workspace/knowledge-source/documents/`。核验命令匹配 [两个历史版本](knowledge/profiles.json)，原件缺失或字节变化时返回状态码 2。它只检查这两份原件的身份，其他文献仍可按单份处理。

| 相对位置 | 复核重点 |
| --- | --- |
| `standards/综合医院建筑设计标准.pdf` | 区分正文与条文说明，核对跨页条款和表格 |
| `books/医疗功能房间详图3.pdf` | 核对房间编号、原页与图示 |
| `guidelines/`、`papers/` | 其他指南与论文需逐项查看来源及版本 |

将 `MEDIPLAN_MINERU_ROOT` 设为含 `.venv/` 和 `runtime/` 的本地 MinerU 安装目录，或通过 `--mineru-kit`、`--mineru-home` 指定。默认安装位置为 `workspace/mineru/`。

```sh
"$PY" -B -m research.knowledge --pilot
"$PY" -B -m research.knowledge --visual-index
```

`--pilot` 只处理两份历史原件。单份处理示例为 `--file papers/example.pdf`。查看 `workspace/knowledge-source/processed/metadata/quality-report.md` 和原页，确认通过后再执行导入。`--visual-index` 列出应复核的图表及页码，不调用外部视觉模型。V2 继续按授权范围检索关键词。旧版外部重排、向量服务和密钥不随本次迁移启用。

## 复核原来的两项实验

```sh
uv pip install --python "$PY" -r research/requirements-replay.txt
"$PY" -I -B research/verify_experiments.py
"$PY" -B -m pytest -q -p no:cacheprovider research/tests
```

复核脚本从本地 Git 的 `7526bf6e` 读取固定的任务书、旧版研究代码和记录。需要该提交的完整历史。临时目录与 V2 运行环境分开，完成后清理。旧工作目录可以缺席。原研究文件按发表时的路径留档，今后通过上述脚本复核。

- `brief_graph` 对照原件和三尺度数据，复算 116、290 空间两份任务图，与存档逐项比较。36、113 表示历史关系记录数，和当前 MLP 的候选数量含义不同。
- `large_layout` 重新准备 183 房计划，对照六组组团分配和既有几何，复算宽度、开口与面积检查。既有结果各有 2 处宽度检查失败、29 个开口低于该实验的 2.4 m 阈值。六组均未通过当时的附加筛查。阈值沿用原实验，未据此判定规范合规或重新求解平面。

测试使用独立构造的 PDF 和固定解析样本，可验证版本变化、切分、图表定位及加工到检索的交接。实际文献与本地 MinerU 仍需按原件验收。
