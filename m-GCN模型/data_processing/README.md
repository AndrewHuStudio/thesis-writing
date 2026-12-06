# GCN V2 数据审计

从仓库根目录运行以下命令。前两条使用配置了 Pillow、Shapely 和 PyTorch 的 GCN 环境，制图使用安装了 Matplotlib 的 Python。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/audit_p0.py'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/audit_p0_history.py'
python -X utf8 'm-GCN模型/data_processing/plot_p0.py'
```

`audit_p0.py` 读取原始图纸和现有标注，对实际审计文件逐一计算 SHA-256 并在结束时复核，结果写入 [P0 档案](../experiments/GCN-V2/P0/)。使用 `--output` 可在其他目录复跑以比对结果。历史复现入口从已记录的 Git 版本读取样本、权重和预测，当前工作树无需恢复历史训练数据。制图读取已存统计，输出 PNG 和 SVG。

P1 第 01 步从当前原始标注刷新清查，结合 P0 候选分类和 107 号图面证据，生成 [入库清单](../datasets/v2/manifest.json) 及 [核对表](../experiments/GCN-V2/P1/分类入库核对表.csv)。第 02 步的 [分类词典](../datasets/v2/taxonomy.json) 作为输入，其用途和层级代码须覆盖实际原值。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/catalog_p1.py'
```

[第 01–02 步核对记录](../experiments/GCN-V2/P1/01-02阶段核对.md) 获确认后，依次开展第 03–06 步。
