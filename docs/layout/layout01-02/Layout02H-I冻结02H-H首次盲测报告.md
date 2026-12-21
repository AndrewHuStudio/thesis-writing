# Layout 02H-I 冻结 02H-H 首次盲测

冻结 02H-H 未能直接生成 09 号平面。首次运行在组织策略分派时退出，未进入房间切割、门洞生成、使用检查或方案排序。

## 版本证据

本地 Git 对象 `41852fc94143af0d3237df3fa7577e0149a04593` 与指定提交一致。先从 Git 导出 MediPlan 项目子树，再做样本审计。[归档](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/frozen.zip)含 490 个文件，包含源码、配置、依赖说明、文档及测试。归档 SHA-256 为 `ce1df65f1ff861da8589396fe2925418cb7041aaf1f4b9aee2b6e6c93c7669cf`。运行前核对 269 个工作区文件。[冻结清单](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/freeze.json)保留文件哈希、历史清单摘要、种子 2029、面积容差 1%、开口宽度 1.20、服务界面 0.90、通行半径 0.60 和净空探针 0.611，数值沿用历史接口。家具与排序规则保留在原始代码中。[环境](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/packages.txt)和[历史摘要原件](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/prior)一并归档。

## 唯一一次冻结构造

2026-12-14 16:03:37 北京时间运行 `python -m experiments.layout02hh_run layout02h-i-20261214 C2`。H 入口为此前 G 首测预留了 C1，只允许从 C2 开始，且检查 `zero/C1/started.json` 存在。复制此前 H 存档的该文件作为前置占位，保留来源摘要，程序只检查存在性。它不是 09 号的生成记录。H 的实际输出目录完整移入 [frozen-first/C2](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/frozen-first/C2)，[本轮 C1 收据](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/C1/receipt.json)指向该次结果。该次失败已占 C 组 1 个名额，后续只有 5 次。首测没有改动 H 源码。

[回执及输入摘要](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/first.json) · [原始输出](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/first.log) · [分析、异常与未落位清单](../../../z-MediPlanAgent/workspace/acceptance/layout02h-i-20261214/frozen-first/C2/generation.json)

## 失败定位

* 外轮廓由输入适配给定，程序读取了 15 个核心、6 个原多边形绿化和 4 个入口。旧接口以接入空间为字典键，只有 3 个目标，S197 的两个入口不能凭该字典分别核验。
* 组织分析从 35 个开放空间中找出共享交通节点，提取 162 个非中继分量。S117 与 S119 共享 S118、S133、S150，S177 与 S179 共享 S178、S194、S197。每一对的两个端点都没有外门。S154 与 S163 仅有一端具备入口。共享节点上的入口不等于两条主线各有入口。
* `layout02hh_network.choice` 对首选配对要求两端均有入口，返回 `prior family`。`layout02hh_run.run` 第 64 行调用 `construct`，第 22 行抛出 `Unsupported: use prior strategy outside the new interface family`。旧入口没有继续调用别的生成器。程序捕获异常并写入 JSON，所以进程码 0 只表示已完成记录。
* 从启动到返回约 1.97 秒。只有 15 个固定核心出现在构造结果中，另有 6 个固定绿化由场地账本持有。216 个可移动空间未落位。核心尚未引导分区，主要门厅、庭院组织、外门接驳和全层交通均未得到几何验证。

失败证据支持扩展“多排房间共享走廊、外门可以位于支路”的组织类型，不能据此判断场地容量不足、曲线几何本身不可解或需要扩大预算。
