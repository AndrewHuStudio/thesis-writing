# MediPlan V2 · Phase 1.5 性能验收

基线为 `dev/mediplan-v2-phase1` 的 `123916c83566cc109eef59f714e97cd2cb7984d9`。性能优化在独立工作区与分支进行。原项目、模型和原始验收库保持原状。

## 原始记录复核

按 Phase 1 证据包中 A、B、C、D、E、F、G、I 八项初次设计的全部阶段，逐条复核原始事件。合计 978 次模型完成，输入 21,563,761 Token，输出 164,998 Token，用时 2631.73 秒。七题须续办。651 次模型完成仅对应一次 read_artifact，占 66.6%。共 661 次 read_artifact、56 次 read_state、79 次工具未成功。其中读取失败 58 次，同一任务及工具返回相同成功数据的后续读取 74 次。重复不等于无效，证据复核也可能重复。

B 多轮库的检查点 322.77 MiB，写入记录 70.48 MiB，历史版本正文 3.95 MiB。按检查点的消息和证据字段重新编码估算，二者各占 168.93 和 148.48 MiB。字段包含在检查点内，不重复累加。

## 复现入口

在 z-MediPlanAgent 下使用原 Python 3.12 环境。配置 MP_CONFIG_FILE 指向原本机设置文件，MEDIPLAN_GCN_PYTHON 指向原预测环境。每次使用新的组名。数据库仅在关闭后做只读统计。

```powershell
python -m experiments.performance_metrics --original D:/mediplan-phase1/z-MediPlanAgent/workspace/acceptance/phase1
python -m experiments.performance_metrics --db D:/mediplan-phase1/z-MediPlanAgent/workspace/acceptance/phase1/B-2/project.sqlite3 --fields
python -m experiments.performance_run reference B E F I --source D:/mediplan-phase1/z-MediPlanAgent
python -m experiments.performance_run candidate B E F I
python -m experiments.performance_metrics candidate
```
