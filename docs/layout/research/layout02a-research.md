# 概念平面几何验收依据

有孔洞的二维概念平面可以用确定性几何检查验证空间落位、正面积重叠、共边和路径可达性。净宽须依据明确的几何定义与目标值判定。建筑规范结论须有适用条文和相应设计信息。

## 多边形和空间关系

- 对外轮廓、孔洞和房间检查预期类型、非空、有限坐标、正面积和 `is_valid`，失败时记录 `is_valid_reason`。`is_valid` 检查几何是否合法，有效几何仍可能为空，也可能超出项目允许范围。`covers(可用轮廓, 房间)` 和 `covers(可行域, 路径)` 检查整个对象，允许落在合法边界上，并排除孔洞内部。若须留出距离，另按明确距离测量。[Shapely `is_valid`](https://shapely.readthedocs.io/en/stable/reference/shapely.is_valid.html) · [Shapely `covers`](https://shapely.readthedocs.io/en/stable/reference/shapely.covers.html)
- `STRtree` 默认按二维轴对齐包围盒筛选候选，可加几何谓词复筛。对每对候选用 `intersection(A, B).area` 识别正面积重叠，包括一方完全包含另一方的情况。检查共边时计算外边界或约定边界的相交长度，并单独检查重叠。角点接触的长度为零。要求可通行时，以显式门洞或许可开口证据确认连接，并检查开口位置与有效长度。有间距的两房间可以经已建模通行域间接相连。[Shapely `STRtree`](https://shapely.readthedocs.io/en/stable/strtree.html) · [Shapely `intersection`](https://shapely.readthedocs.io/en/stable/reference/shapely.intersection.html)

## 路径和净宽

- 凹边界和孔洞都可能截断起终点连线。可见图使用起终点与外环、孔洞环的顶点，全线被可行域覆盖的线段才入图，以长度为权重求路并复验整条折线。记录路径的端点关联、折点、长度和所用可行域。按通行角色选择可行域，门洞以实际开放范围表达。闭域可见性包含贴边或点接触的退化情况，所以图可达只能直接证明该模型中的零宽路径。路径的存在与最短性依赖端点、障碍物和允许接触边界的假设。[CGAL 2D Visibility](https://doc.cgal.org/latest/Visibility_2/index.html) · [Kapoor 等，1997，含孔多边形最短路](https://link.springer.com/content/pdf/10.1007/PL00009323.pdf) · [Lozano-Pérez 与 Wesley，1979，可见图原文](https://people.csail.mit.edu/tlp/publications/collision-free-planning-cacm.pdf)
- 对已验证位于可行域的折线，求它与阻挡边界的最小距离，可检验给定半径的圆盘能否沿该路径通过。也可在内缩后的可行域上重新找路，再用原几何检查候选路径至阻挡边界的距离。路径端点若位于门槛或入口边界，应以显式可穿越开口建模或声明独立的出入段，并按具体开口验证。记录限制宽度所在的线段或边界。该数值描述圆盘运动模型，墙面间净宽、门扇开启、转弯空间等各需对应的几何数据和指标。Shapely 的 `minimum_clearance` 衡量几何有效性对顶点位移的敏感度。[Shapely `buffer`](https://shapely.readthedocs.io/en/stable/reference/shapely.buffer.html) · [Shapely `minimum_clearance`](https://shapely.readthedocs.io/en/stable/reference/shapely.minimum_clearance.html) · [Lozano-Pérez 与 Wesley，1979，运动对象截面模型](https://people.csail.mit.edu/tlp/publications/collision-free-planning-cacm.pdf)
- 坐标采用统一的平面长度单位，分别声明坐标精度、重叠面积阈值和路径边界判定。`covers` 没有距离容差参数。`intersection(grid_size=...)` 会吸附输入与结果，`set_precision` 可能消除狭窄部分或导致面分裂。建议保留原始几何判定，另报告越界的长度、位置和适用的不确定带。避免用增加外轮廓缓冲、仅测顶点或仅测离散样本的方式把真实断点计为可达。验证同一输入的结果稳定时，固定几何库版本、候选对排序与图路径平局规则。[GEOS FAQ](https://libgeos.org/usage/faq/#robustness) · [Shapely `intersection`](https://shapely.readthedocs.io/en/stable/reference/shapely.intersection.html) · [Shapely `set_precision`](https://shapely.readthedocs.io/en/stable/reference/shapely.set_precision.html)

## SVG 和验收证据

- 一个多边形以一个 `<path fill-rule="evenodd">` 承载外环和各闭合内环。奇偶填充依据同一形状的交叉次数，内环方向无须承担镂空语义。检查浏览器渲染时可选取有孔形状确认孔内未被该路径填色，并核对 SVG 与用于验收的几何采用同一坐标源。[W3C SVG 2 `fill-rule`](https://www.w3.org/TR/SVG2/painting.html#FillRuleProperty)
- 概念几何验收建议归档输入几何的版本或摘要、单位、各项设计阈值及来源、工具和库版本、触发检查的空间或关系 ID、测得的面积或距离、路径折点，以及与相同输入对应的 SVG。用合成样例验证凹角、孔洞、贴边、角点接触、正面积叠压、无门共边、窄缝和阈值附近的表现。满足已声明的验收定义时可报告概念平面几何检查通过。缺少有来源的净宽值、明确开口或适用规范输入时，对依赖这些资料的结论报告未验证。证据字段和用例是基于上述几何语义提出的验收建议。
