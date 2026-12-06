# GCN V2 数据处理

从仓库根目录刷新经确认的入库清单，再生成 03 阶段语义成果。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/catalog_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/semantics_p1.py'
```

入库清单是固定数据池的来源与类别台账。刷新时按台账原路径核对四类文件及实际标注统计，并更新分类词典指纹。编号用于定位记录。原始文件发生变化时，需复核源台账后再运行。

阶段 03 读取 [分类词典](../datasets/taxonomy.json) 和 [已保存的判读](../datasets/semantic_decisions.json)。程序从原始 JSON 读取空间名称、用途、层级、scope 和稳定编号，从 SVG 读取已选区域名称及成员。原图和标注说明用于形成与验证判读。逐空间文件保留每个规范值的依据，组团另有成员表。程序读取通过审核的数据表达并输出统计。运行时无需外部识别服务。

`evidence` 中 `annotation.*` 表示原始字段及其映射，`svg:Zxx` 定位同图的已有区域，`local_group:…` 定位追加组团，`name_review:n` 定位按顺序计数的第 n 条名称映射，`space_review` 定位同图同 S 编号的局部判读。用途映射和背景识别也有独立依据值。缺少证据的字段保留 `unknown`，组团保留 `null`。 `not_applicable` 表示字段不适用。覆盖率按全部空间计。

历史 P0 审计与原 53 图基线复放可按 [P0 审计方案](../docs/P0数据集与模型审计方案.md) 执行。其旧输出口径用于回溯历史。
