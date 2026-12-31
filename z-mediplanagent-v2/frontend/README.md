# MediPlan V2 前端

首页支持上传真实资料并在本机离线检查。要查看 Lead 调度 Analyst、Topology、Layout 的交互，点击输入框下方的「多智能体调度演示」。两个入口共用界面，数据独立。

## 运行方式

在仓库根目录执行以下命令。需要 Node.js 22.12 或更高版本、uv 和 Python 3.12。单独体验演示只需要 Node.js 与前端依赖。请保留仓库内的 `m-MediGraph/datasets/taxonomy.json`。

```sh
cd z-mediplanagent-v2/frontend
npm ci
# 已创建专用环境时跳过下一行
uv venv --python 3.12 ../workspace/temp/frontend-venv
uv pip install --python ../workspace/temp/frontend-venv/bin/python -r requirements-dev.txt
npm run dev -- --port 5186 --strictPort
```

Windows 将 `bin/python` 换成 `Scripts/python.exe`。已有 V2 环境时，可将 `MEDIPLAN_PYTHON` 设为安装了上述依赖的解释器绝对路径。预检依赖 V2 的 `app/commission.py`、`app/docx_source.py`、`app/pdf_source.py` 和 `app/dxf_source.py`。

| 入口 | 能看到什么 |
| --- | --- |
| [四角色模拟演示](http://127.0.0.1:5186/?demo=crew) | 自动播放固定样例。点击角色查看待确认问题，完成五项确认后查看示例拓扑。演示禁用真实上传，刷新可重播。 |
| [本机预检](http://127.0.0.1:5186/) | 点击加号或拖入文件，逐份确认用途后发送。表格、正文与场地仅在本机解析。资料完整时预览四个空闲角色，缺少场地时仅展示 Lead 和 Analyst。缺项、失败或取消时可在本页修改并重试。 |

浏览器刷新会清除当前会话。两个入口均不申请模型调用、不启动正式设计任务。演示中的选择红线、退线使用示例边界。实际 Rhino 选取与任务恢复尚待接入。

## 文件交接

- 每次最多 12 个文件，合计 64 MB。只设一份主任务书，最多一份可计算场地，其余改为参考。同名文件独立处理。附件为主任务书时，输入框文字不会拼进原件。未附主任务书时可直接输入正文。
- 任务书可用 DOCX、含文字的 PDF、TXT 或 Markdown。旧版 DOC 会提示另存为 DOCX。PDF 最多 100 页，提取文字不超过 200 KB。没有 OCR，文字提取可能打乱表格，需核对预检结果。
- 场地几何可用符合 V2 要求的 DXF 或场地 JSON。使用米制局部坐标，红线与可建范围必须闭合。JSON 支持可选柱网 `column_grid`，字段为 `max_span` 和 `column_size`。PDF 图纸只作参考，无法替代场地几何。图片等参考附件不参加委托核算。
- 本机服务接受同源 `POST ./api/mediplan/inspect`，表单含 `text` 和按原序重复的 `brief`、`site`、`reference` 文件字段。Vite 将临时文件交给 `dev/inspect_sources.py`，调用 `app.commission.intake` 与 `app.commission.check`。本机核对原文摘要、需求冲突、敏感字段和几何边界。通过预检不会读取 API 密钥、启动 LangGraph 任务或调用模型。回执含逐件用途、字节数、SHA-256、读取情况与总体检查结果。请求结束清理临时附件。

## 验证

```sh
npm test
npm run build
PY=../workspace/temp/frontend-venv/bin/python
"$PY" -I -B tests/test_inspect_sources.py
"$PY" -I -B tests/test_pdf_brief.py
# 下列交互测试还需要本机 Chrome、Playwright 和已启动的开发服务
uv pip install --python "$PY" playwright
"$PY" -I -B tests/verify-crew.py --url http://127.0.0.1:5186/
"$PY" -I -B tests/verify-decision-dock.py 1440 --base-url http://127.0.0.1:5186 --dev-components
"$PY" -I -B tests/verify-intake.py "../../b-任务书/01-大型综合医院门诊首层" --url http://127.0.0.1:5186/ --width 390 --height 874
```

最后一项使用本机龙岗原件目录，需一份 DOCX、一份 DXF、任务书 PDF 和文件名以 `ZP-` 开头的场地 PDF。可传 `--screens` 指向本地证据目录。`npm run preview -- --port 5186 --strictPort` 可在停止开发服务后验证构建版本。直接打开 `dist` 没有本机预检服务。

## 版本与后续接入

前端主体从 `23ab0ea3` 的 `z-MediPlanAgent/frontend` 迁入，四角色事件演示从 `12fadcc2` 恢复。两个历史版本的包版本均为 `0.6.2`。验收时同时检查提交号、页面右上角模式和调度交互。

`src/app/Shell.tsx` 管理展示。`src/contracts/intake.ts` 定义预检输入和回执，`src/bridge/local.ts` 是本机适配器。后续 Rhino 宿主可通过 `useConversation(inspect)` 注入适配器。构建资源使用相对路径。正式调度需单独对接 LangGraph 工作流，按任务 ID、事件顺序与成果版本更新视图，验证中断恢复和重复事件，禁止用演示时间线推断进度。
