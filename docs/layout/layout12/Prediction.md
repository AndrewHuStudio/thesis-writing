# Layout12 D · 冻结的空间连通候选怎样参与组团试排

**三种模型都已通过原推理接口运行。高分候选在 Y09 上影响了部分房间次序，另一份 34 间委托的矩形排布完全不变。** 这里测试模型能否向研究算法提供候选及影响初排。试验由脚本调用专业工具，实际大语言模型是否选择调用、如何采用，另以[协作回执](Agents.md)为准。

[输入、回执和源码快照](../../../z-MediPlanAgent/workspace/acceptance/layout12/prediction) · [数值汇总](../../../z-MediPlanAgent/workspace/acceptance/layout12/prediction/comparison.json) · [研究接口](../../../z-MediPlanAgent/tools/layout12/predict.py) · [原推理工具](../../../z-MediPlanAgent/tools/topology_gcn.py) · [冻结记录](../../../m-MediGraph/experiments/phase09-independent/frozen/20261207/freeze.json)

## 五项语义与证据边界

研究适配器读取 `develop` 生成的清单，按 `partition.instances` 展开，有行键用 `brief:键:序号`，否则使用行号与实例号。模型输入仅含实例 ID 和五项语义。挂号、药房、候诊等输入名称不用于猜测科室或建立通行。场地、面积、开门与家具不送入模型。公共大厅、通廊和风除空间若未在清单列出，则不进入本轮预测。原正式流程仍由已发布、经过版本检查的专业成果构造实例，两个入口各自承担状态校验。

| 字段 | 研究输入规则 |
|---|---|
| 用途 | 按 `0.4.0` 用途词典核对清单类型。词典外用途保留未知 |
| 层级 | 候诊按开放空间，分诊、护士站、服务台按半开放，交通核按交通核块，其他已知原型按房间 |
| 功能确认 | 记录清单已明确的用途，未明用途保留未知。此处只指功能识别 |
| 业务 | 普通门诊、公共服务与共享医技依清单用途映射。实际业务不符时应显式纠正 |
| 功能分区 | 公共服务与候诊 Z01、诊察 Z02、医技 Z03、治疗 Z04、药事 Z05、手术 Z10、医护 Z11、辅助 Z12、交通核 Z14。无法判断的字段保持未知 |

调用者可提供每行 `semantics`，字段必须符合正式词典。上述分类是针对普通门诊的研究假设，不足以自动识别独立急诊、感染或住院业务。同类空间跨科室可能有相同编码。模型采用原有五项语义、74 维特征、先验图生成和冻结检查，不重新训练。候选表示同层直接人员通行的原始 logit，只在同一次推理内排序。截断位置同分时按稳定 ID 顺序保留，不能将靠前编号解读为更强的医疗需求。

`predict(case, model="GCN")` 返回模型版本、训练种子、输入摘要、原始候选、待核字段和筛后的 `pairs`。保护清单上显式 `separate` 的实例对以及 `no_direct_access` 接口。指定服务接口的关系单独留待判断，避免将服务窗口当作穿行门。功能未确认者一并搁置，不向后补位。其余硬约束仍须单独审核。模型不可用时抛出错误，禁止伪造分数或冒充其他模型。

## 两份委托、六次实际推理

使用 [20261207 冻结运行](../../../m-MediGraph/experiments/phase09-independent/frozen/20261207/run.json)，CPU 单线程，种子 20261207，训练划分 SHA-256 与[统计先验](Priors.md)相同。Frequency 使用冻结频次表，MLP 最优轮为 3，GCN 为 5。下表列出检查点 SHA-256 前 12 位，完整值在各回执。候选预算取实例数，所有无序对均评分。

| 委托 | 模型 | 保留 / 预算 | 截断同分数 / 可用位置 | 诊室与候诊对 / 其中同科 | 跨组对 |
|---|---|---:|---:|---:|---:|
| 两科 34 间 + 2 厅 | Frequency ea96fb7d76dd | 36 / 36 | 22 / 22 | 22 / 11 | 22 |
| 同题 | MLP 3690bdc56e45 | 36 / 36 | 22 / 21 | 21 / 10 | 24 |
| 同题 | GCN 614d6aed88ed | 36 / 36 | 22 / 1 | 1 / 1 | 28 |
| Y09 124 间 + 6 厅 | Frequency ea96fb7d76dd | 129 / 130 | 288 / 66 | 66 / 11 | 110 |
| 同题 | MLP 3690bdc56e45 | 130 / 130 | 288 / 49 | 49 / 8 | 111 |
| 同题 | GCN 614d6aed88ed | 130 / 130 | 36 / 13 | 0 / 0 | 111 |

两科清单有 630 对，原先验图含 99 条边，业务规则截断 118 对，两处卫生间的业务及分区未指定。Y09 有 8,385 对，先验图含 237 条边，业务规则截断 2,108 对、局部规则截断 288 对。6 处卫生间、1 间辅助用房与 1 间患者准备空间的业务和分区未指定。Frequency 的门诊药房与取药窗口候选得分 2.362，因既有服务接口而搁置。两案三模型各自的输入摘要一致。

**对组团初排的影响。** 对同份已策划清单、相同统计先验、`forum` 构思和变体 0，显式把筛后的模型候选交给 [departments](../../../z-MediPlanAgent/tools/layout12/compose.py)。匹配同组候诊厅和实例后，把最早的候选排名作为[分排](../../../z-MediPlanAgent/tools/layout12/banks.py)中同类排序的次级偏好，不强制开门。比较各实例四个坐标与关闭候选时是否相同。

| 委托 | 项目 | Frequency | MLP | GCN |
|---|---|---:|---:|---:|
| [两科试题](../../../z-MediPlanAgent/workspace/acceptance/layout12/prediction/clinic/projection_effect.json) | 匹配到排名的实例 | 13 | 12 | 5 |
| 同题 | 矩形有变化 / 36 | 0 | 0 | 0 |
| [Y09](../../../z-MediPlanAgent/workspace/acceptance/layout12/prediction/Y09/projection_effect.json) | 匹配到排名的实例 | 19 | 19 | 19 |
| 同题 | 矩形有变化 / 130 | 7 | 7 | 17 |

同分、跨科、同一用途重复都会限制筛选意义。Y09 的 GCN 前 130 条中没有诊室与候诊的组合，仍有 48 条厅与处置的组合。测量矩形差异只能验证输入能否改变排序，不能证明门洞存在、可通行或整体质量提高。未用生成图作真实临床标签计算模型准确率。研究智能体的 `predict_access` 提供简要候选供判断，单次查看不会自动改写清单或触发此次脚本试排。

## 复查

在 `z-MediPlanAgent` 下使用现有研究环境，保留原有 `.venv/gcn-win` 推理环境和冻结目录。`prediction/clinic` 与 `prediction/Y09` 各保存 `request.json`、`case.json`、三份完整回执和初排坐标。使用归档清单可隔离后来生成工具的变化。下面的短程序只读归档并核对真实推理，可在 V2 环境中执行。

```python
import json
from core.workspace import ACCEPTANCE
from tools.layout12.predict import predict

for trial in ("clinic", "Y09"):
    root = ACCEPTANCE / "layout12" / "prediction" / trial
    case = json.loads((root / "case.json").read_bytes())
    for model in ("Frequency", "MLP", "GCN"):
        expected = json.loads((root / (model + ".json")).read_bytes())
        assert predict(case, model) == expected
```

实验局限在同层直接通行。`tests/test_layout12_predict.py` 以替身检查高分冲突、未知用途、实例稳定性和失败传播，六次真实推理独立保留。默认研究入口使用 GCN，现有正式预测工具仍以 Frequency 为默认值。
