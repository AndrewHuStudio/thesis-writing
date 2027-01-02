# 门诊平面样本库

[标注试样](标注试样/)按项目存放原始文件与加工结果。[样本索引](样本索引.json)收录 110 张单层平面、105 个来源组，共 10,523 个原始空间。按编号查图可以从[第 01 例](标注试样/01_山东省立医院儿科综合楼/)开始。按程序读取时以索引为准，8 个案例的标注位于楼层子目录。

## 每个样本怎么读

`files` 中的 `annotation`、`image`、`svg`、`note` 分别指向原始标注、原图、标注矢量图和说明。`data_dir` 指向与 `annotation.json` 同级的「加工数据」。所有路径相对于本 README 所在目录。保留编号前导零，用 `sample_id` 和空间编号共同定位房间。

| 加工数据中的文件 | 用法 |
| --- | --- |
| 质检.json、候选语义.json、综合标注.json | 查看问题、补全建议与整合结果。推断名称和分区仍需人工复核。 |
| 基础几何.json、显示几何.json | 分别提供标注几何与清理后的图面表达。补缝不增加通行边。 |
| 观察层级.json、设计代理.json | 分开记录成品平面的观察结果和历史模拟输入。设计代理没有真实委托书的证据效力。 |
| 历史组团.json、训练资格.json | 查组团依据、成员、筛选结果及排除原因。 |
| 庭院复核.json | `review` 保存本例复核记录，`patch` 保存待确认修正。空列表表示没有对应记录。修正未自动写入训练资格。 |
| 图表/ | 按语义、基础几何、显示几何、组团分开存放图件和表格。 |

[论文图件](论文图件/)单独保存八例高分辨率图。[版本档案](版本档案/)保留原版处理脚本、核查报告、跨样本清单和复核证据。档案内的路径和报告描述的是当时的目录结构。

## 复用训练划分

在本目录用 Python 3.10 或更高版本读取。下例只统计训练分区中的候选节点。

```python
import json
from pathlib import Path

samples = json.loads(Path("样本索引.json").read_bytes())["samples"]
train = [s for s in samples if s["partition"] == "train"]
count = 0
for sample in train:
    path = Path(sample["data_dir"]) / "训练资格.json"
    count += len(json.loads(path.read_bytes())["records"])
print(len(train), count)  # 88 8396
```

- `partition` 沿用 [MediGraph 冻结划分](../m-MediGraph/datasets/splits.json)，训练、验证、测试各 88、10、12 张。`source_group` 标识同源样本。`outer_fold` 属于另一套交叉验证实验，不能与固定分区混用。
- `space_count` 统计原始空间，`training_count` 统计[训练资格筛选](版本档案/organization-eligibility-v1-20261225/110平面最终训练资格报告.md)保留的节点。全库 10,355 个候选节点包含验证与测试样本。庭院修正另见[复核报告](版本档案/courtyard-audit-v1-20261226/REPORT.md)。
- 筛选结果只说明候选范围。预测设计前关系时，不得把目标平面的成品几何、真实通行边和回顾推断组团当成已知输入。监督与评估使用对应实验的审定关系。

## 同步后核验

在仓库根目录运行以下命令。macOS 可将 `py -3` 换成 `python3`。

```powershell
py -3 -B -X utf8 p-平面标注与数据处理/validate_samples.py
py -3 -B -X utf8 -m unittest discover -s p-平面标注与数据处理 -p test_validate_samples.py
```

需要同时检出本目录和 [MediGraph 数据目录](../m-MediGraph/datasets/)。校验器读取冻结清单与划分，检查原始文件、样本归属、空间编号、组团及训练资格。预期为 110 个样本、10,523 个原始空间、10,355 个训练候选节点。

## 旧实验复现

本次迁移保留原始标注路径和冻结训练数据。[常规训练入口](../m-MediGraph/training/README.md)仍使用原有数据。MediGraph 专项实验尚未迁移至新索引。依赖旧路径的几何、层级、组团、庭院修正和三模型对比实验需要先适配，或在独立工作树中使用迁移前的完整版本。

```sh
git worktree add --detach ../thesis-before-sample-merge 535ccb58a198a8f6cf9aae9190546856715f95d1
```

上面的命令从仓库根目录运行。旧脚本中部分绝对路径指向历史 Windows 环境，复现前需核对数据根目录。
