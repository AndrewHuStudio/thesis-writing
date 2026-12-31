# V2 的本地知识加工与实验复核

在 `z-mediplanagent-v2/` 下运行以下命令。研究工具用于离线准备和复核。四个角色通过[专业工具](../agents/knowledge.py)查询结构索引，按权限接收检查提示。原件和转录保留在本机。Analyst 还可使用原来的页码定位。Topology 经 [MediGraph 接口](../services/medigraph.py)获取候选关系。

## 对照同一版拓扑与整层平面

[plan_sheets.py](plan_sheets.py) 读取有房表、场地和拓扑的本地任务快照。下面的 `STATE` 是已核对轮次的 JSON 文件路径，`OUT` 是准备写入的新目录。每次生成 `topology.svg` 和 `plan.svg`，不覆盖原图或更新任务。未给 `--trial` 时要求已有候选并通过原有回读。用 A3 横向原尺寸打印，检查总尺寸与标注比例。正式选案和出图仍走应用入口。

```sh
python -I -B research/plan_sheets.py "$STATE" "$OUT" --scale 100
```

缺少候选时，可用 [contact_trial.py](contact_trial.py) 检查整层接面。变量 `CP` 指向单独安装了 `ortools==9.15.6755` 的研究环境解释器。使用两个尚不存在的目录。有 `trial.json` 才能执行第二步。

```sh
"$CP" -I -B research/contact_trial.py "$STATE" "$OUT/contact"
python -I -B research/plan_sheets.py "$STATE" "$OUT/sheets" --trial "$OUT/contact/trial.json"
```

离线搜索按矩形房间、入口来向和已选室内行程取样，优先满足更多接面，再比较包围框内空余面积。默认步长取柱宽，可用 `--step-mm` 指定。单线程，种子 0，确定性时间上限 44，另限 90 秒。记录每次中间解和原始构造检查结果。网格无样本不能证明原题无解，预算也不能与正式试排直接比较。

做方向对照时，给每组使用不同的新目录，保持房表、拓扑、步长、种子和时间上限一致。下例的 `DIRECTIONS` 指向 Layout 的 JSON 数组文件。每项用 `anchor` 和 `room` 填同版拓扑中需要共墙的两个房间 ID，`side` 填后者相对前者的方位（`x_min`、`x_max`、`y_min`、`y_max`）。同一对房间只能指定一次。

```sh
"$CP" -I -B research/contact_trial.py "$STATE" "$OUT/free" --seconds 45
"$CP" -I -B research/contact_trial.py "$STATE" "$OUT/directed" --seconds 45 --placements "$DIRECTIONS"
"$CP" -I -B research/contact_trial.py "$STATE" "$OUT/waiting" --seconds 45 --protect-waiting
"$CP" -I -B research/contact_trial.py "$STATE" "$OUT/gates" --seconds 45 --protect-controlled
"$CP" -I -B research/contact_trial.py "$STATE" "$OUT/all" --seconds 45 --strict
```

方向要求会进入取样约束，按输入顺序回量共墙长度 `contact_mm`。常规取样允许保留缺少部分接面的诊断图。`--protect-controlled` 将所有受控门列为必需，`--strict` 要求全部直接接面并复核原始构造，可分别与方向要求组合。`summary.json` 的 `controlled_outside_routes` 单列已选行程未经过的受控门，并不表示门可删。`outcomes` 统计中间样本的复核结果，`checked` 仅指该试排通过原始几何检查。请另核实际门位与使用权限，区分求解限时、网格不可行和几何复核拒绝。

`--protect-waiting` 在搜索中要求每个候诊区沿患者有权经过的门到达其全部服务对象。允许中转，不强制各设一扇直通门。这个条件只涉及可达性，不能推定候诊容量、距离或隐私合格。无论是否启用，均按实测开口复核行程和候诊关系，失败样本保留在 `attempts.jsonl`。

复画时只认同版输入摘要和毫米坐标，按原拓扑重算开口，标出缺口。部分坐标只画已放置空间。即使所有房间、门和行程齐全，离线图也不能写入候选、代替 Lead 复核或用于选案。输入、记录与图纸留在本机。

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
python -I -B . knowledge import knowledge/source
python -I -B . knowledge status
python -I -B . knowledge search "综合医院 单人诊室"
```

从搜索结果选取片段 ID 后运行 `python -I -B . knowledge read ID`，回到原页核对适用条件、表格和尺寸。在用户授权范围内引用。导入规则见 [knowledge_import.py](../services/knowledge_import.py)。

**只有原始 PDF 时**，在独立环境中安装加工依赖。以下使用 Python 3.12。Windows 将 `bin/python` 换成 `Scripts/python.exe`。本地 MinerU 工具及其权重需要另备，版本检查无需启动 MinerU。

```sh
uv venv --python 3.12 workspace/temp/research
PY=workspace/temp/research/bin/python
uv pip install --python "$PY" -r requirements.txt -r research/requirements-knowledge.txt pytest
"$PY" -B -m research.knowledge --check-sources
```

将合法持有的原件放入 `knowledge/source/documents/`。核验命令匹配 [两个历史版本](knowledge/profiles.json)，原件缺失或字节变化时返回状态码 2。它只检查这两份原件的身份，其他文献仍可按单份处理。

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

`--pilot` 只处理两份历史原件。单份处理示例为 `--file papers/example.pdf`。查看 `knowledge/source/processed/metadata/quality-report.md` 和原页，确认通过后再执行导入。`--visual-index` 列出应复核的图表及页码，不调用外部视觉模型。V2 运行库可以单独检索关键词。四角色结构化查询还需要同批次的来源库 SQLite 索引及其版本清单。旧版外部重排、向量服务和密钥不随本次迁移启用。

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

## 本地核对模型输入与协作时间线

在与任务发送时相同的源码及依赖下，等待任务停止写入，从 V2 目录使用同一 Python 环境运行。以下示例将 TASK_ID 替换为实际任务名，输出目录须已存在。两个工具都拒绝覆盖已有文件。

```sh
python -B research/verify_requests.py TASK_ID --output workspace/TASK_ID-audit.json
python -B research/collaboration.py TASK_ID --audit workspace/TASK_ID-audit.json --output workspace/TASK_ID.html
```

核对工具只在内存读检查点，使用与正式发送一致的请求构造函数，逐轮比较请求摘要和可用的分段摘要。它不取服务凭据，也不调用模型。服务回执是否成功与请求能否重建分开统计。部分轮次未匹配时保留不一致报告并返回非零。若运行中更换过程序，按每次启动时的源码分别核对并记录范围。请勿把跨版本不一致当成数据损坏，或靠重发修复。

不提供 `--audit` 仍可按本地发送清单和服务回执生成时间线。回读页只显示白名单字段名、工具、版本、脱敏事件和问题文本，可能涉及本地设计内容。核验文件、页面、检查点和账本均须留在本机。送达未明时保留原占位并核对服务记录，禁止自动重发。异常退出后旧版本的 result.json 可能滞后，先核对检查点。

### 区分问题答复、复核和人工输入

[phase3_evidence.py](phase3_evidence.py) 提供 `evidence(state)`。仅从已保存的事件生成计数和时间线，不运行设计，不读模型消息。可在 V2 本机 Python 环境使用。

```python
from pathlib import Path
import json
from research.phase3_evidence import evidence

task = Path("workspace/langgraph") / "TASK_ID"
report = evidence(json.loads((task / "result.json").read_bytes()))
print(report["current_versions"], report["issue_counts"], report["human"])
```

`opened` 表示登记，`refer` 为原号改派，`rulings` 为裁决，`answers` 为答复，`reopen` 为退回，`checks` 为记录复核。一个问题可多次往返。旧记录只有 `resolved` 时单列为 `legacy_resolved`，不得计作独立复核。处理动作与实际内容分开核查，复核人仍可能引用错误的版本或误读接面。是否在保护触发前主动协商，要再核对该次发送清单中的可用工具。判断是否接受了设计提示时，区分带新意见的 `feedback`、图中断恢复 `resume` 和单纯在节点边界暂停后继续。
