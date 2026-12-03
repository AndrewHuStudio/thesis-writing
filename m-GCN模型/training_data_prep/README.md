# 单层医院训练数据准备

本模块从逐图原始标注和已核验的概念边界导出布局监督数据。[米制标定数据包](../../p-平面标注与数据处理/训练数据/单层医院_米制标定_v1/README.md) 包含标定台账、复核口径、房间面积示意图和验证结果。[单层医院_v1](../../p-平面标注与数据处理/训练数据/单层医院_v1/README.md) 提供原始共享词表、核验边界、几何有效标记与反馈记录。

- `calibration.py` 按原审计哈希在当前仓库定位源文件，核对端点、尺度、复核差及标注坐标系。
- `geometry.py` 处理等比例归一化、坐标还原及边界几何。
- `export.py` 将既有标注转为独立的输入、监督目标和有效掩码。
- `build.py` 读取台账、原标注及 v1 核验记录，导出新边界、词表、JSON、NPZ 和索引。
- `preview.py --metric` 为已标定样本绘制测量与面积证据，输出全图核查表和需补资料清单。
- `validate_dataset.py` 核验源文件、尺度、面积、JSON/NPZ 和 v1 字段一致性。
- `test_preparation.py` 覆盖坐标、房间范围与关系掩码、尺度未知和平方米换算。

从仓库根目录运行以下命令。默认读取米制数据包的 `calibration.json` 并向该包导出。

```powershell
python -X utf8 -m unittest discover -s "m-GCN模型/training_data_prep" -p "test_preparation.py" -v
python -X utf8 "m-GCN模型/training_data_prep/build.py" --stage export
python -X utf8 "m-GCN模型/training_data_prep/validate_dataset.py"
python -X utf8 "m-GCN模型/training_data_prep/preview.py" --metric
```

`--stage boundaries` 可单独生成携带尺度的已核验边界；发布整包时直接使用 `--stage export`。两者均支持 `--output` 与 `--calibrations`。验证和米制示意图支持 `--output`。示意图需要中文字体，Windows 默认使用微软雅黑，其他环境可用 `PLAN_PREVIEW_FONT` 指定字体文件。
