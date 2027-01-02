# MediGraph 正式研究模型的训练与验证

Frequency、MLP 和 GCN 通过同一入口读取冻结的 06 数据。入口只使用训练和验证分区，从数据文件取得固定随机种子。权重和运行记录输出到新目录，目录名由调用方指定。建议使用仓库已忽略的 `.venv/gcn-runs/` 保存本机运行产物。

## 从 Annotation V2 重训 MLP

在 `m-MediGraph` 下使用安装有 PyTorch 和 NumPy 的 Python 3.12 环境，选择尚不存在的输出目录。

```sh
python -B -m training.fit_annotation_v2 --output ../.venv/gcn-runs/mlp-v2-replay
```

该入口根据[样本索引](../../p-平面标注与数据处理/样本索引.json)读取训练和验证平面的 V2 标注。在有审定区域的样本上同时核对 SVG。按既有语义决策重建 74 维特征，与冻结矩阵逐值比较，发现差异即停止。仅用于同口径复验。新增样本或变更特征需要建立新版本的划分和监督。

训练使用 88 张图、8,544 个空间、16,421 个审定空间对。验证使用 10 张图、828 个空间。CPU 单线程运行 30 轮，隐藏层 64，学习率 0.001，种子 20261207。按验证集预算召回率选择最早达到最优值的轮次。输出包含 MLP.pt、run.json、freeze.json，不替换应用中的冻结模型，也不评价测试集。

## 运行

在仓库根目录执行以下命令进行 07 阶段试跑。可选用 `--device cuda:0` 运行 CUDA。

```powershell
Push-Location -LiteralPath 'm-MediGraph'
try {
    & '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.run smoke --output '../.venv/gcn-runs/phase07-smoke'
} finally {
    Pop-Location
}
```

正式训练使用 `fit --epochs 30` 和新的输出目录。该模式读取全部 88 张训练图和 10 张验证图，核验冻结资产与 16,421 个有效训练对。MLP 和 GCN 每轮在验证集同图全部候选上评分，按每图 `K = min(节点数, 候选数)` 计算已知正例微平均召回。边界并列按概率均摊，召回相同取最早轮次。AP 在所有已复核对上汇总计算。精确率、未知占比和无先验边召回同时记录。

`run.json` 保存训练和验证图、来源组、每轮有效对数、验证指标、随机种子、工作树状态、划分、资产与代码指纹以及环境。每个模型生成自己的 `.pt` 文件。入口逐个恢复模型，并验证交换端点后分数完全一致。正式运行结束后用 `freeze.json` 锁定运行记录、评价协议及三份权重。完成冻结后，用独立命令评价 12 张测试图。以下命令从 `m-MediGraph/` 运行。

```powershell
$formalRun = '../.venv/gcn-runs/formal-20261207'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.run fit --epochs 30 --device cuda:0 --output $formalRun
if ($LASTEXITCODE) { throw 'Formal training failed' }
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.heldout $formalRun --device cuda:0 --output "$formalRun/test.json"
```

## 实现

- [模型定义](../models/relation.py) 中的 Frequency 对 74 维语义签名进行无序配对统计，以用途对和全局正例比例依次回退。全局使用 Beta(1,1) 平滑，两级回退的先验权重初始为 4。
- MLP 和 GCN 的编码均为 74→64→64。第一层后接 ReLU，第二层输出嵌入。两者使用 128→64→1 的解码器，将绝对差与逐元素乘积拼接后预测无向边。GCN 在两层线性变换前分别进行归一化邻域聚合，MLP 逐节点独立编码。默认宽度下均有 17,281 个可训练参数。
- [训练引擎](engine.py) 每轮处理完整的有效训练空间对。MLP 和 GCN 使用 Adam，默认初始学习率为 0.001，每张训练图对自身有效空间对取平均 BCE 后更新一次。图顺序由记录的种子确定。正式 `fit` 使用验证预算召回择轮，历史试跑和架构选型入口仍按验证 BCE 择轮。 [评价细则](../evaluation/README.md) · [07 阶段验收](../datasets/07阶段验收.md)

## 07-B 架构选型

增强 GCN 在同一个主干中实现 U、B、C、D 和 D 去残差。普通 GCN 的内部实验代号为 A，现有 Frequency、MLP 与普通 GCN 的 `smoke`、`fit` 入口继续使用 07 结构。增强架构在检查点配置中记录内部代号，统一由 GCN 模型入口恢复。

在 `m-MediGraph/` 下运行三组 U／D 配对。筛查性试跑使用 `selection-smoke`，也应指定新的目录。

```powershell
$seeds07b = 20261207,20261208,20261209
foreach ($seed07b in $seeds07b) {
    & '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.run selection --device cuda:0 --variants U D --initialization-seed $seed07b --output "../.venv/gcn-runs/phase07b-ud-$seed07b"
    if ($LASTEXITCODE) { throw "07-B run failed: $seed07b" }
}
$pairedRuns07b = @($seeds07b | ForEach-Object { "../.venv/gcn-runs/phase07b-ud-$_/run.json" })
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.compare_selection @pairedRuns07b --output '../.venv/gcn-runs/phase07b-ud-summary.json'
```

补充参照时使用同一组初始化种子和 `--variants Frequency MLP A`，输出到不同目录。可将参照运行和 U／D 的 `run.json` 一并交给汇总程序。每份运行记录含划分指纹、代码与权重指纹、逐轮损失、每图与来源指标、三个候选预算及分层诊断。验证集评分分块进行，仍覆盖图内全部候选空间对。

[07-B 预登记](../experiments/07-B选型预登记.md) · [07-B 验收报告](<../docs/07-B GCN完整增强架构研发与选型验收报告.md>)

## 07-C 排序诊断和解码器

在 `m-MediGraph/` 下复用本机 07-B 检查点。以下三个模式依次执行评分诊断、原模型逐轮重放、四个参数匹配解码器对照。每一份训练记录保留逐轮指标，以及按 BCE、AP、预算召回选取的各自检查点。输出命令需要使用新目录。

```powershell
$runs07c = '../.venv/gcn-runs'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.diagnose_ranking audit --output "$runs07c/phase07c-audit"
if ($LASTEXITCODE) { throw '07-C audit failed' }
foreach ($mode07c in 'replay','decoders') {
    foreach ($seed07c in 20261207,20261208,20261209) {
        & '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.diagnose_ranking $mode07c --seed $seed07c --output "$runs07c/phase07c-$mode07c-$seed07c"
        if ($LASTEXITCODE) { throw "07-C run failed: $mode07c/$seed07c" }
    }
}
```

运行默认使用与 07-B 相同的 `cuda:0`。如历史运行目录不在默认位置，使用 `--reference-root`。严格重放要求与原运行设备和浮点环境一致，以逐对复核 BCE 检查点。正式的 `smoke` 和 `fit` 保留既有入口。 [07-C 研究报告](<../docs/07-C GCN性能诊断与空间关系预测优化报告.md>)

## 07-D 排名融合和候选筛选

在 `m-MediGraph/` 下运行以下命令。使用 07-B 的 Frequency 与 07-C 的普通 GCN、MLP 的预算召回检查点。默认从仓库的 `.venv/gcn-runs/` 读取，验证每份权重指纹后重算验证候选 logits。若已有本阶段候选缓存，用 `--reuse-predictions <运行目录>` 直接复用。

```powershell
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.fusion_selection --output '../.venv/gcn-runs/phase07d-fusion'
```

运行保存 `run.json`、`predictions.npz` 与 `prediction-manifest.json`。其中包括各分层、逐来源移除敏感性、三个配对种子和门槛判定。07-D 推荐全局 Top-K，正式训练入口已接入验证预算召回择轮。 [07-D 预登记](../experiments/07-D融合与候选筛选预登记.md) · [07-D 报告](<../docs/07-D GCN统计先验融合与候选关系优化报告.md>)

## 07-F 训练策略对照

从 `m-MediGraph/` 在原 CUDA 环境运行预登记的十种配置。每个种子及配置单独保存逐轮结果和四个检查点。重跑同一目录时，入口先核验已有配置和权重指纹，再继续缺少的配置。

```powershell
$output07f = '../.venv/gcn-runs/phase07f-training'
foreach ($seed07f in 20261207,20261208,20261209) {
    & '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.phase07f --seed $seed07f --output $output07f
    if ($LASTEXITCODE) { throw "07-F training failed: $seed07f" }
}
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.compare_strategies $output07f --output "$output07f/summary.json"
if ($LASTEXITCODE) { throw '07-F comparison failed' }
python -B -X utf8 -m evaluation.plot_phase07f $output07f 'docs/figures/gcn-07f-training-strategies.png'
```

检查点仍使用原 GCN 权重加载方式。汇总记录主预算指标、三个配对差值、逐来源留一敏感性、四种择轮对照及预登记判定。绘图使用装有 NumPy 和 Matplotlib 的 Python。 [07-F 预登记](../experiments/07-F训练策略预登记.md)

## 07-G 统计先验残差学习

在 `m-MediGraph/` 下运行。入口从冻结的训练来源生成交叉拟合 Frequency 分数，并以验证 N 预算召回择轮。三种独立对照复用 07-D 缓存。每份残差权重与同目录的 `frequency.pt` 共同构成完整模型。使用 `ResidualNetwork` 恢复神经支路，在评分空间对上附加由 Frequency 生成的固定 logit。

```powershell
$output07g = '../.venv/gcn-runs/phase07g-residual'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.phase07g --output $output07g
if ($LASTEXITCODE) { throw '07-G paired training failed' }
python -B -X utf8 -m evaluation.plot_phase07g "$output07g/summary.json" 'docs/figures/gcn-07g-residual-comparison.png'
```

`cross-fit-audit.json` 记录每个留出来源及其拟合补集。`frequency-offsets.npz` 中的训练向量沿用有效对顺序，验证向量沿用全候选顺序。运行记录保存数据、预登记、代码、得分档案及权重指纹。 [07-G 预登记](../experiments/07-G统计先验残差学习预登记.md) · [研究报告](<../docs/07-G GCN统计先验残差学习报告.md>)

## 08-A 来源分组五折

在 `m-MediGraph/` 运行。原 07-E 外折清单须通过指纹核验。入口先生成全部内层分组，再按外折运行。每折记录三个配对种子的择轮轨迹、重训轮数、检查点及评分，完成的外折可在再次执行时验签复用。

```powershell
$run08a = '../.venv/gcn-runs/phase08a-nested'
$analysis08a = '../.venv/gcn-runs/phase08a-diagnostics'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.phase08a --output $run08a
if ($LASTEXITCODE) { throw '08-A fold fitting failed' }
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m evaluation.phase08a $run08a --output $analysis08a
if ($LASTEXITCODE) { throw '08-A diagnostics failed' }
python -B -X utf8 -m evaluation.plot_phase08a $analysis08a 'docs/figures/gcn-08a-foldout-diagnostics.png'
```

诊断读取冻结的折外预测及表示档案。其产物包含六档预算、节点排序、分层召回、条件领先模型、互补性与语义相似度。 [08-A 协议](../experiments/08-A五折稳健性与差异诊断协议.md)

## 08-B 分区条件专家融合

在 `m-MediGraph/` 依次生成 10 组双折留出缓存、拟合融合权重并用原 08-A 外折预测评价。每次从剩余三折的来源池做内层择轮。生成的专家仅用于内层预测。完整的缓存分组可在重跑时验签复用。

```powershell
$crossfit08b = '../.venv/gcn-runs/phase08b-crossfit'
$analysis08b = '../.venv/gcn-runs/phase08b-fusion'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m training.phase08b_cache --output $crossfit08b
if ($LASTEXITCODE) { throw '08-B cross-fitting failed' }
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m evaluation.phase08b --cache $crossfit08b --output $analysis08b
if ($LASTEXITCODE) { throw '08-B evaluation failed' }
python -B -X utf8 -m evaluation.plot_phase08b $analysis08b 'docs/figures/gcn-08b-fusion.png'
```

分析目录保存逐折逐种子权重、每图入选统计、融合优先分数、配对差与门槛判定。 [08-B 预登记](../experiments/08-B分区条件专家融合预登记.md)
