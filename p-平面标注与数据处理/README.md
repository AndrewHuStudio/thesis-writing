# 门诊平面样本库 · Annotation V2

[样本索引](样本索引.json)是 110 张平面的统一入口。每行样本记录的 `files` 给出相对于本目录的原图、`annotation.json` 和 `标注.svg` 路径。8 份标注在楼层子目录内。部分项目另有其他楼层或版本的原图，只有索引指定的图参加本轮数据处理。

## 读取一个样本

在本目录运行以下 Python 代码。编号保留前导零，跨图关联使用样本编号和空间编号。

```python
import json
from pathlib import Path

samples = json.loads(Path("样本索引.json").read_bytes())["samples"]
sample = next(s for s in samples if s["sample_id"] == "38")
data = json.loads(Path(sample["files"]["annotation"]).read_bytes())
assert data["schema"] == "outpatient.annotation.v2"
space = data["spaces"][0]
review = data["enrichment"]["by_space"][space["id"]]
print(sample["project"], len(data["spaces"]), len(data["relations"]))
```

## 数据边界

| 字段 | 内容和使用范围 |
| --- | --- |
| `metadata` | 样本身份、楼层、来源组、语义分类版本与复核状态。`notes` 保存标注说明文字。原说明截图用旧版提交号和附图编号定位，文字批注保留。 |
| `image`、`spaces`、`relations` | 原始图像信息、空间多边形及分类、空间关系与开口。保留原始字段和值。服务联系与共墙不代表人员可直接通行。 |
| `enrichment.by_space` | 按空间 ID 记录语义与证据、质检状态、候选补全、历史归属与筛选理由。没有新候选的空间可以省略 `candidate`。 |
| `enrichment.regions` | 原图观察区域及成员。全库共 352 个观察区域。 |
| `enrichment.historical_groups`、`organizations` | 分别记录历史推断组团和筛选后的主要组团。推断结果不能替代审定真值。 |
| `enrichment.excluded`、`courtyard` | 额外排除项、庭院复核和候选修正。候选修正没有回写原标注。 |
| `enrichment.reviewed_access`、`supervision_scope` | 审定通行关系与监督范围。没有标注的空间对不能直接当作负例。 |
| `enrichment.relation_review`、`entrance_review` | 关系核查、入口方向及待核状态。 |

索引的 `space_count` 合计 10,523 个原始空间，原始关系共 12,304 条。`training_count` 合计 10,355 个历史筛选候选节点。该数字包含验证与测试样本，不能用作本轮 MLP 的训练节点数。固定划分 `partition` 为训练 88 张、验证 10 张、测试 12 张。历史交叉验证编号 `outer_fold` 与固定划分分开使用。

## 训练与复现

[MLP 训练说明](../m-MediGraph/training/README.md)介绍如何从 V2 重新编码。当前基线使用原始空间和审定语义规则，监督沿用冻结数据。成品几何、真实通行、回顾推断组团及候选标签不能作为设计前的预测输入。

V2 合并了原说明、审核记录与有依据的候选信息。几何统计量、显示补缝、代理图、临时筛选视图与批量图表未逐项并入。需要查旧版中间结果、独立说明文件，或复现依赖原始文件哈希的旧预处理时，请从仓库根目录检出合并前版本。

```sh
git worktree add --detach ../thesis-annotation-v1 d57e8421a2dc2fb8c6123adcca355dcdbedd5059
```

更早的七目录专项实验对应版本为 `535ccb58a198a8f6cf9aae9190546856715f95d1`。本次没有修改历史冻结清单。
