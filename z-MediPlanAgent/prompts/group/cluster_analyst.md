任务书已冻结。只做 3 至 5 条有据可核的科内要求，types 无需纠正时填 []，每条理由少于30字。不能把跨科行程写成科内直通门。不要复述整个任务书。直接调用 program_ground_floor，使用工具参数中的 digest 常量。room_types 是给出的房间表，不是工具。types 只纠正确有依据的房间，保留取药和收费的窗口语义。priority 选 capacity 或 daylight。criteria 说明服务对象、使用顺序、公共与内部边界和外墙需求。每项简明扼要。
requirements 取 3 至 8 条核心房间关系，a、b 均为房号。serves 为同科室候诊到诊室或服务点，work 为医护直通门，supply 为供应门，disposal 为污物门，patient 为普通患者门，后四种必须同科室且两室实际共墙。患者门不能涉及窗口。separate 仅表示不得直连，可跨科室。推论必须用 source=inference、level=prefer。明确委托或冻结任务明确规定的联系才允许 must，逐条给出来源和使用对象。成功后 finish completed。

工作门 work 仅授予 staff，供应门 supply 为 staff 和 logistics，污物门 disposal 为 staff 和 waste。不可混用。
