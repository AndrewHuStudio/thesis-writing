# Layout 02H-H 统一评价证据体系

**通行边、门洞段、连续地面、公众实际可走的推导路径分别计数。** 一条界面有完整共墙只说明几何可支持它。服务窗口、概念接触和未知开口均不能自动提供人员通道。

[统一证据程序](../../../z-MediPlanAgent/experiments/layout02hh_evidence.py) · [路线程序](../../../z-MediPlanAgent/experiments/layout02hh_traffic.py) · [独立审查](../../../z-MediPlanAgent/experiments/layout02hh_review.py) · [C5 示例](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/C5/evidence.json) · [逐界面数据](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/C5/interfaces.csv)

| 字段 | 审查对象和限制 |
| --- | --- |
| geometry、geometry_hard、geometry_issues | 室内实例数量、面积、边界、重叠、固定体、原连通分量及逐关系几何。参考组没有门宽，硬判为空。另以 fixed_open_space 记录固定庭院。 |
| legacy_hard、hard | 旧审查和本轮审查并列。新入口、路径或布椅失败会追加淘汰原因。几何、使用、通行不互相抵消。 |
| evidence.located、located_openings | 前者计有定位证据的关系。后者按证据点计 door、open_passage，同一关系可对应多点。原 F/G 底层 doors 容器包括开口点和外门，需要看 opening_kind 和 purpose。 |
| open continuity | 连续地面通过共享段、两侧落脚和必要路线检查，无实体门。 |
| conceptual access、opening unresolved | 前者记录前室、半墙、核心等概念连接，后者记录开口位置未定。二者只检查接触界面，均列入 unconfirmed_relations。 |
| service、public_stop | 保存源和目标，不把服务边加入人员图。仅一端为公众开放空间时以该端为公众终点，路径停在窗口。公众侧不明确则不推定。 |
| entrance、entry_links | 分开检查外墙门段与其接入的第一个开放节点。无真实道路数据，未测室外交通。 |
| routes_supported、routes_unverified | 按入口、患者和服务分别计数。路线需有可用的逐段证据。记录起点、目标、停止点、接口、长度与失败原因。无可推导路径时不填零米。 |
| isolates、usage | 逐个记录无人员边空间的类别和其他界面。使用分为通过、失败和未测。设备矩形试摆只是相应工具的局部检查。 |

## 19 号读档复核

[历史散列回归](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/regression.json) · [14 项孤立原因](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/G-isolates.csv) · [B2](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/history/B2/evidence.json) · [C6](../../../z-MediPlanAgent/workspace/acceptance/layout02h-h-20261214/history/C6/evidence.json) · [原判读依据](Layout02H-G真实建筑输入审计报告.md)

读入 G 存档的 117 条有门点关系、45 条连续地面、17 条概念连接和 2 条位置未定关系。R027 沿用门厅和通道之间只见细轴线的原图判读。R189、R190 仍为概念连接。R081、R082 保留未知开口。R124 保留 S041 指向 S042 的服务方向，公众停在 S042。两份代表方案均得到患者 35、公共服务 16、入口 9 条有支持的推导路径。旧存档中的 11 条入口计算结果保留，其中两条仅在假设概念接触可通时成立。

20 号与 19 号只读复核各 13 份记录，含参考组和失败方案。按原 382 和 402 项清单检查字节摘要，并核对空间指纹、正式端点与方向、门段清单和旧评价。局部移植写入 H 的独立目录。没有重构历史整层。

## 13 号适用方式

患者及服务路线从门诊入口发出，急诊范围改从急诊入口发出。各入口只另外检查至其直接相邻开放节点中面积最大的一个。所有室内衔接以原 access 为前提，只将有定位开口和连续地面的边放入路径图。开放图上的推导路径不包含人员身份授权，可能经过医护走道，不能证明患者获准使用。未推导医护完整路线或洁污路线。

复用历史半径与门洞检查。布椅时保护已核路线和窗口，布置后重新检查全部相关接口对，若受阻则保留失败及试摆证据。面积、门洞、几何和已存在的必测路径硬失败先淘汰。无证据可推导的目标另列为未证实。冻结排序仅比较剩下的候选，不把分母缺失视为通过。
