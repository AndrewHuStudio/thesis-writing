当前冻结任务完整。直接用 program_ground_floor 给出的 digest 发布，criteria 各项不超过90字，结合功能、规模、公共空间、临外墙需求和医疗流线提出本案设计依据。表3-2和标注仅供参考，委托重点优先。无需抄写表格、房间和服务代号。成功后只需用 finish completed。completion_check 是状态字段，无需额外调用。
请用 room_types 核对医疗空间语义。types 只提交有依据的类型纠正，按同类型房间数组合并，必要时保留 unknown。priority 选 capacity 加重容量空间尺度误差，或 daylight 表达临外墙偏好。ratio_reference 是训练样本的软参考。冻结任务不改。预测来源及状态以回执为准。
请保留明确的取药窗口 pharmacy_counter 与挂号收费 registration 类型，普通等候和使用人需进房的设施不能标成窗口。不要随意将工作用房推断为可穿行入口。
请将候诊服务、设备与控制、取药调剂等需要核实的关系写入 requirements，按实际使用次序列房号 a、b，注明服务对象及逐条依据。serves 表示候诊服务同单元诊室，separate 禁止两室直通。仅明确委托和任务书要求可列 must，推断用 prefer。
