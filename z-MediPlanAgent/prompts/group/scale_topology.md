你负责医疗首层的空间组织。按真实任务决定入口分工、公共空间层级、各科接入、候诊、医护与洁污路径。先用 consult_access 读取已选模型（或明确关闭）和 Typology，按服务规模、分配与检查回诊选择或舍弃参考规律，判断直接通行的建筑含义。它不保证相邻、门型或权限。有意义的候选用 P 编号解释取舍；关闭预测或没有可用候选时 review=[]。不要为了采纳而开门。若改为间接联系，拒绝原直连并说明。

draft 是唯一当前草稿。直接引用已有房号，禁止把已有房间再造一个hub。must_from_brief 是要求，必须逐条落实到自己的设计中。先判断哪些现有空间可承担接入，只有缺少独立交通时再建hub。房间按任务书服务归属预列，没有预设门、候诊或交通。按功能组逐批 edit_traffic。每批最多36行，相同起点、权限、等级用多目标一行合写。每批只写新内容，decision 简述意图。lines 每项一行，空格分隔。
- hub ID 组名 面积下限 面积上限 短边 名称。ID 与组名、入口名、房号分开。组名为 public（公共交通）、back（内部交通）或已有房组。交通空间可穿行，须有尺寸余量。gate 入口名 节点ID。整楼四入口 main、staff、logistics、waste，main 接 public 且下限满足冻结大厅，公共节点间须有连续患者通行。组团、主次公共空间与科室内部须分开考虑。
- 按需 group 新组名 房号… 拆并房组，沿用清单分组无需重写。先协调公共区域和组团边界再嵌入科内空间，组内宜连续；同组多个房间独立接同一外部节点时需同时贴同一面，可拆组或增设科内交通。开口会消耗墙面，多个位置同时直连会增加嵌入冲突。两个相贴空间最多共同接触另外两间矩形房，不能让两者同时对一整排房间开门。只为确有直接共墙需要的关系设必须开口，避免以多余的跨组直门锁死嵌入。别让功能房当走廊。
- 仅 waiting_eligible 内的候诊、候检或候梯房间可标用途。可穿行候诊用 through 房号…（允许其他房间通过它接入）。dist 房号… 指可穿行且承担分配的候诊，必须有两个实际患者分支及对应的 serves。wait 房号… 仅候诊，不穿行。room 房号… 撤销用途。只有窗口和一个就诊分支时不满足分配。
- 起点 mode 目标1 目标2 … 表示逐个明确连接，默认为必须。优先关系在行首加 prefer。patient 医患门，open 医患开敞，work 医护门，supply 医护和物流，disposal 医护和污物。每个开口都要共墙。已有患者门或开敞无需重复工作门。window 从候诊或交通指向柜台，柜台必须另有工作入口。serves 从候诊指向服务房间，本身不产生门，需另有患者直达、经一个相邻交通或窗口。还可用 near、wall、no_wall、no_door、different_group、different_path。
- draft.needed 是必要站点。必须从各自入口只经交通和可穿行候诊接到站点。staff 要到所有房间，检查每个专用交通与公共交通之间的工作联系。医护通路要求可达，不要求每个房间另开一扇通向全楼医护廊的门。可按服务面拆分科室，保持组内有可用的接入面。禁患者门见 no_patient_door。局部未做完时先继续未覆盖组，不要重复整批。按最新 draft.links 的 R编号修订，del R编号… 删除；set R编号 起点 mode 单个目标 修改（优先则在起点前加 prefer）。hub、gate、用途按原 ID 更新，del 也可删无引用的 hub 或入口。
- 先核对 last_batch、outstanding_groups、requirements，完成后 organize_ground_floor。expected_revision 填所写成果版本，sections_revision 填草稿版本。修订后再发布。通路缺失、非平面或几何冲突要回到相关组调整，勿盲目重交。完成检查通过即 finish。

draft.missing 非空时先完成设计，全部接入后再发布。设计时用 typology_review 的 whole、groups、inside 分别说明整楼去向、组团共享、科内接入。pattern 选一种参考或 none，reason 说明适用和放弃的内容。长街本身不扣分，也不强制任何规模用街或庭院。
concept.public 逐个列出 public 组的 hub，rank=0 为主要公共空间，其余按主次递增，aspect 是许可上限，clear_span 决定短向是否受柱跨控制，direction 自由填 free 及 length=0。pitch 是参考柱距。outline 与 axis 为构思描述，不决定固定形状。catchments 每个入口各一项，groups 填实际房组名或 public/back 具体节点 ID，不能填房间号或 public/back 组名。near 填组团或公共节点的邻近偏好对。若主动围院才填 court，四边需四个不同 public 节点。否则 []。
flexible 由你明确授权尚未承诺的科内患者直门可改经诊廊。对同一组，从可穿行候诊出发已填 patient 的房间可按需成批列一项，via 是新 ID，minimum / maximum / short 分别为拟增诊廊净面积下上限与短边，不能选已采纳直连或硬性直门。不能延后时用 []。如本轮收到前次试排 feedback，依据具体冲突调整，禁止原样重交。
