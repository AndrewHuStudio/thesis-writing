# 归档与复核

**只需解开证据包即可检查任意一道题的委托、失败与首案。** 重新运行生成器还需要现有 MediPlan V2 工程和依赖。路径以 z-MediPlanAgent 为根。请将解包目录与原工作区分开，保留原始成绩。

## 找一张图

例如打开证据包内 workspace/acceptance/layout12/runs/open/Base。request.json 是委托，input.json 是展开的任务书，试排次序在 journal.json，trial01.json 是首试。每次试排保留 plan 和 report，无法放置时 plan 为空。result.json 按排名列出图纸指纹。r01.json 是第一入选图，review01.json 给出实际通行、拒绝原因或改进意见。核对门和路径时，先按 entries 中的 door 查建筑外门，再从 routes 读停靠点、房间和实测折线。

| 证据包内位置 | 用途 |
|---|---|
| manifest.json | 除清单自身外每一项的 SHA-256。外部 [SHA256SUMS](SHA256SUMS) 覆盖交付目录 |
| workspace/acceptance/layout12/locked/ | 冻结时间、114 份文件摘要与 source.zip。包含研究主体、相关旧版依赖、测试、提示词、训练表 |
| 同根的 survey/、prediction/ | 原始资产核对表、分组、逐图测量、训练与留出统计、三个模型推理回执。原始医院文件和模型权重保留在原项目 |
| runs/{historic,heldout,open,off,model,blind}/ | 正式试排、排名、失败、清单和实测结果。盲题原文与独立出题记录另见 blind/ |
| workspace/acceptance/layout11/ | 两批 47 份旧题输入与旧首案，用于等口径复算 |
| review/ | 历史路径、复算记录、实时试验脱敏摘要、实际图纸、全部模型候选与失败图。可恢复数据库、服务地址和追踪信息只留本机 |
| measure/ | CSV、分批表、配对明细和 post.json。归档 Evaluation.md 对应交付 Tables.md，交付 Evaluation.md 另含解释 |
| local/、retry/、workstudy/、return01 至 return04 | 单间改版、限额外重试、医护通道和回收带的失败与结果。未替换正式成绩 |
| plates/ | 四册与追加册的页次、摘要、选择清单、源图核对、CAD 复读。release-audit.json 保存制图时的脚本摘要。后续只对独立出版脚本执行格式整理及等价字典改写，formatted-check.json 记录整理后的独立复印核对 |
| experiments/layout12/、tests/ | 最终实验、补充试验、出版与复核脚本。新工具源码及提示词见 locked/source.zip |

开发阶段保留早期原始样图记录、部分指定测试和日志。体量较大的开发题批次在包内主要保留输入、版本摘要、日志、结果，开发期完整实体与预览仍在本机 workspace/acceptance/layout12。最终六批所有试排原件均在包内。

## 解包和恢复

在空目录解压 evidence.zip，按需把 locked/source.zip 解到这个空目录的根。使用本机 Python 3.12 运行下列命令恢复第二、第三名文件。脚本从逐案原件按摘要恢复，仅补缺失文件，已存在但内容不符即拒绝。首次解包可直接阅读第一名。

```powershell
python -B -X utf8 experiments/layout12/bundle.py restore
```

交付前已在独立空目录解包。恢复的 267 套图纸和报告共 534 个文件与原件逐字节相同。仅使用恢复的记录重新汇总，651 行 metrics.csv、summary.json 和量化表均与原件逐字节相同。

## 在现有项目中复算

运行环境为 Python 3.12.7、NetworkX 3.7、Shapely 2.2.0、NumPy 2.5.5、LangGraph 1.2.25。数据来源划分种子 20261207。求解器外层变体自 0 开始，非随机噪声。默认选择频率、MLP、GCN 预测模型的原冻结运行，版本、维度及分数语义参见[候选说明](Prediction.md)。下列步骤均使用本机项目虚拟环境，已有档案的批次名禁止复用。

```powershell
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.bundle check
.venv/Scripts/python.exe -B -X utf8 -m pytest -q --tb=line tests
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.bench replay_open open --jobs 6 --tries 1 --limit 3
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.bench replay_blind blind --jobs 4 --tries 1 --limit 3
```

bench 的第一个参数是新的批次目录名，第二个是题源。historic 和 heldout 读取原 Layout11 输入，open 用 15 题加 Resize，off 只对前 15 题关闭先验，model 以 Y09 运行三种预测。blind 必须读取原题集，不能重新命题替代。模型推理还需要 m-MediGraph 中原有只读资产。PDF 对读需要原有标注与图像资产。审计可用 experiments.layout12.survey 重新执行。

以下程序按原批次名读写结果，只在复本中运行，避免覆盖交付目录的报表、图册及证据。复印图册时 PDF 容器的内部标识可能不同，按页复核文本、矢量路径和预览。检查原冻结源时请保留原始换行。

```powershell
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.measure historic heldout open off model blind
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.recheck
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.plate_release
.venv/Scripts/python.exe -B -X utf8 -m experiments.layout12.outcomes
```

追加实验由 change、retry、workstudy、returns 独立运行，各自要求新输出目录。returns 的 return02 表示前后双门，return03 表示交接窗与背门，return04 增加连续回收带接口与柜体位置复核。return01 为初版冲突留档。原始 live 试点、正式首轮与续办不保证同模型再次生成相同文字或图纸。真实试验入口是 experiments.layout12.live，冻结情境采用 --scenario frozen --steps 60，需既有模型配置并会消耗调用额度。复核已存数据无需重新调用模型。
