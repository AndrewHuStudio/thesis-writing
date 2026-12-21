# Layout 02H-H 冻结 02H-G 首次盲测报告

**零修改迁移失败。13 号两条主要交通线都有独立入口，旧生成器在要求唯一贯通入口时停止。** 这次失败计入 C1。之后的分配、切割、门洞和筛选成果均属于首测之后的开发。

2026-12-14 · [冻结记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/freeze.json) · [源码归档](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/frozen.zip) · [环境版本](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/packages.txt) · [初版输入](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero/input_hashes.json)

## 冻结范围

本地 HEAD 为指定的 `a24ec677a225344b23cddda92426b0d6f161fbe1`。通过 Git 对该提交的 z-MediPlanAgent 子树归档，计 473 个文件，含源码、依赖配置、历史报告及测试。归档 SHA-256 为 `e8ecc8c9511c9a80817a073c352a570b65d5fe5752e75fdba33e5e9cda1bb8d3`。逐项核对 257 个 Python 与文本文件，忽略换行形式后与 Git 版本一致，并保存运行时字节摘要。F、G 以原验收清单作只读对照。未改动冻结目录。

面积误差不得超过 1%，开口试验段 1.20 m，服务界面 0.90 m，路径半径 0.60 m。沿用历史门前条件、试摆和排序代码。单线程 CP-SAT 种子 2029，B、C 各最多 6 次完整构造，失败占位。

## 首测

生成进程调用原 `experiments.layout02hg_run` 的 plan 和 C1，未提前修改策略、核心、房间、门、使用或排序函数。首次输入的 SHA-256 为 `0917795f6232fdae71b91955ab2138cbfe3b7f0890db9edf559d56fe4ea263c4`。运行后将首测文件归档到 zero，命令保留当时实际目录。

| 执行 | 耗时 | 结果 |
| --- | ---: | --- |
| [plan](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero-plan.json) | 1.961 s | [自主分析](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero/organization.json)识别 146 个非开放、非核心分支，含孤立单点。0 组配对界面，选外伸翼。 |
| [C1](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero-C1.json) | 1.905 s | [标准输出](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero-C1.log)与[原始构造记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero/C1/generation.json)保留异常和 183 个未落位空间。程序捕获异常后退出码为 0，构造失败由 rejection 和 trace 确认。 |

- 场地由前置审计取界。冻结程序成功读取外廓、4 个固定庭院、13 个固定核心、7 个入口及 196 个室内任务。没有验证核心能参与有效交通连接。首轮只登记 13 个固定核心，另有场地中 4 个庭院。
- [冻结分类回查](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero/roles.json)按大厅面积和连接度选出 S123 急诊大厅。医院街 S042 的类别是 corridor，不参与该大厅中心排序。S042 与 S154 门诊北侧走道均在 spines，分别接 E007、E004。S043 门诊大厅、S041 住院大厅分列门区。该中心不能代表全部公众活动。
- [G 构造入口](../../../z-MediPlanAgent/experiments/layout02hg_run.py)第 119、81 行进入 [F 的 build](../../../z-MediPlanAgent/experiments/layout02hf_halls.py)第 213 行，[唯一性检查](../../../z-MediPlanAgent/experiments/layout02hf_organize.py)第 21 行抛出 `Unsupported: through entrance requires a unique interface, found 2`。
- 失败来自交通组织的唯一性假设。还没有开始对可动房间做几何搜索，不能据此判断面积不足、关系冲突或预算耗尽。

附加评价时，原 F 审查在零个已生成房间上无法求平均长宽比，[异常日志](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/review-A-C1-B1-B2-C2.log)已保留。C1 [状态](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/zero/C1/evaluation.json)将使用、席位和内门数记为不可评价。冻结构造和评价代码均未为此重写。

## 首测边界

首次输入对 E006 的最近墙面投影落在墙角。E001 的 0.601 m 墙端留边也不足以满足旧路径内退。两项都发生在原几何审查之前，均不是本次唯一性异常的触发因素。前后版本未改变入口所属空间。后续有两次独立输入修订，比较时以相同版本成对，不把后续成功追溯为零修改首测成功。详见[输入审计](Layout02H-H真实建筑输入审计报告.md)。
