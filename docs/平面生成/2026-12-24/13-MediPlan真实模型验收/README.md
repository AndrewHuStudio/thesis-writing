# 13　MediPlan 真实模型验收｜预检停止

**尚未启动真实模型。** 现有凭证无法证明 10 元硬上限。模型请求 0 次，任务用步 0/68，模型费用 0 元，唯一冷启动机会保留。[预检图册](测试平面图.pdf) 第 1 页是匿名场地，第 2 页是费用证据和断网算例。没有生成平面。

## 费用证据

指定 Tokease `deepseek-v4.1-flash-1214/bd3`。只读查询当前令牌可见的常规档，每百万 token 输入 ¥0.699997、输出 ¥2.799998、缓存读 ¥0.013994。与官网卡片尾数略有差异，均低于算例采用的 0.70 和 2.80。官方[报价说明](https://www.tokease.cn/zh/docs/api/management/token-management/v1-pricing-get)明确不含分组倍率。

[令牌查询](https://www.tokease.cn/zh/docs/api/management/token-management/usage-token-get)返回 `unlimited_quota=true`。[账户查询](https://www.tokease.cn/zh/docs/api/management/token-management/usage-user-get)未见正可用授信，未证明禁透支、禁自动充值与结算不超额。没有改动账户或密钥。

## 做了什么

用正式命令行导入同一匿名 300 床空房表委托，原项目入口装配 11/11B 选项。断网环境下检查首个 Lead 请求的结构与数据范围，在分配工作步和调用模型前停止。仅预检库有委托 r1。未测试后续动态负载、真实协作、Frequency 取舍、选案或重载。未用脚本作答，未沿用旧几何。

下一步需要可核验的服务端独立硬限额，余额至多 10 元并能保证不超支，或获得覆盖有效倍率、所有计费输入输出、失败重试和最低收费等的最坏费用规则。当前离线预留测试不可直接用于付费放行。

[进度和复现步骤](../../../../z-MediPlanAgent/workspace/acceptance/13-1224/progress.md#复现与边界) · [首包拦截证据](../../../../z-MediPlanAgent/workspace/acceptance/13-1224/check1/gate.json) · [断网模拟](../../../../z-MediPlanAgent/workspace/acceptance/13-1224/check1/simulation.json)
