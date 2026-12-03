using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

// Display state is derived only from real dispatch/return receipts; tools do not create agents.
internal sealed class CrewPulseState
{
    private readonly Dictionary<string, JsonObject> agents = new();
    private readonly Dictionary<string, string> parents = new();
    private readonly HashSet<string> seen = [];
    private readonly Dictionary<string, (string Id, string From)> pending = [];
    private JsonObject? pulse;
    private string rootId = "mediplan";
    internal string Summary { get; private set; } = "智能体协作";

    private static string Name(string id) => id switch
    {
        "mediplan" => "主智能体", "rhino" => "Rhino 面板", "requirements" => "需求分析智能体", "topology" => "空间拓扑设计智能体",
        "plan_workflow" => "平面生成工作流", "gcn" => "空间关系预测", "generation" => "平面生成智能体", "evaluation" => "方案审查智能体", _ => id
    };

    private JsonObject Agent(string id)
    {
        if (!agents.TryGetValue(id, out var value))
        {
            value = new JsonObject { ["id"] = id, ["name"] = Name(id), ["status"] = "idle" };
            agents[id] = value;
        }
        return value;
    }

    internal void Coordinating()
    {
        var lead = Agent(rootId);
        lead["status"] = "active";
        lead["activity"] = "处理本轮请求";
        Summary = Name(rootId);
    }

    internal bool Observe(JsonObject transfer)
    {
        var from = transfer["from"]?.ToString();
        var to = transfer["to"]?.ToString();
        var id = transfer["id"]?.ToString();
        if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(from) || string.IsNullOrWhiteSpace(to) || from == to)
            return false;
        var key = $"{id}:{from}:{to}";
        if (seen.Contains(key)) return false;
        var label = transfer["summary"]?.ToString() ?? transfer["label"]?.ToString() ?? "处理设计任务";
        var status = transfer["state"]?.ToString();
        var returned = status != null;
        if (returned)
        {
            if (!Matches(from, id, to, transfer["input_version"]?.ToString())) return false;
            pending.Remove(from);
        }
        else
        {
            if (pending.ContainsKey(to)) return false;
            if (pulse == null) rootId = from;
            if (to == rootId) return false;
            pending[to] = (id, from);
            parents[to] = from;
        }
        seen.Add(key);
        var sender = Agent(from);
        sender["status"] = returned ? StatusCode(status ?? "已返回") : "idle";
        sender["activity"] = returned ? sender["task"]?.ToString() ?? Caption(status) : "协调设计任务";
        var recipient = Agent(to);
        recipient["status"] = returned ? "active" : "dispatched";
        recipient["activity"] = returned ? "整理任务回执" : label;
        recipient["task"] = returned ? "整理任务回执" : label;
        var worker = returned ? sender : recipient;
        foreach (var field in new[] { "input_version", "output_version", "parent_task_id" })
            if (transfer[field] != null || !returned) worker[field] = transfer[field]?.DeepClone();
        worker["invocation_id"] = id;
        // A worker can exit via an exception or cancellation before sending its final stage event.
        if (returned)
            foreach (var child in parents.Where(pair => pair.Value == from).Select(pair => agents[pair.Key]))
                if (InFlight(child) && StatusCode(status ?? "") is "failed" or "stopped" or "stale")
                    child["status"] = StatusCode(status!);
        Summary = $"{Name(to)} · {recipient["activity"]}";
        pulse = new JsonObject { ["id"] = key, ["from"] = from, ["to"] = to, ["label"] = label };
        return true;
    }

    internal bool Matches(string worker, string id, string? parent = null, string? version = null) =>
        pending.TryGetValue(worker, out var open) && open.Id == id && (parent == null || parent == open.From) &&
        (version == null || Agent(worker)["input_version"] is not { } input || input.ToString() == version);

    internal bool Advance(string worker, string id, string phase, string? inputVersion)
    {
        if (!Matches(worker, id, version: inputVersion)) return false;
        var agent = Agent(worker);
        var status = agent["status"]?.ToString();
        if (!(phase == "received" && status == "dispatched" || phase == "running" && status is "dispatched" or "received"))
            return false;
        agent["status"] = phase == "received" ? phase : "active";
        if (inputVersion != null) agent["input_version"] = inputVersion;
        Summary = $"{Name(worker)} · {(phase == "received" ? "已接收" : "执行中")}";
        return true;
    }

    private static bool InFlight(JsonObject agent) => agent["status"]?.ToString() is "active" or "received" or "dispatched";

    private static string StatusCode(string status) => status switch
    {
        "已完成" or "已返回" => "done",
        "部分完成" => "partial",
        "已取消" or "已停止" => "stopped",
        "已过期" => "stale",
        "已中断" or "会话已中断" => "paused",
        "未完成" or "运行失败" or "执行失败" => "failed",
        "等待建筑师决定" or "等待答复" or "待确认" or "等待用户" or "待你确认" or "待补资料" or "待确认拓扑" or "初始假设" or "硬约束冲突" => "waiting",
        _ => "idle"
    };

    internal static string Caption(string? status) => StatusCode(status ?? "") switch
    {
        "done" => "已完成", "partial" => "部分完成", "stopped" => "已停止", "paused" => "会话已中断",
        "failed" => "执行失败", "waiting" => "等待用户", "stale" => "已过期", _ => status ?? ""
    };

    internal void EndActiveWork(string status, string? interruptedAgent = null)
    {
        foreach (var (id, agent) in agents)
            if (id != rootId && (InFlight(agent) || id == interruptedAgent))
            {
                agent["status"] = StatusCode(status);
                pending.Remove(id);
            }
    }

    internal void Settle(string status)
    {
        if (agents.Count == 0) return;
        foreach (var (id, agent) in agents)
        {
            if (id != rootId && !InFlight(agent)) continue;
            agent["status"] = id != rootId && StatusCode(status) == "done" ? "paused" : StatusCode(status);
            pending.Remove(id);
            if (id == rootId && StatusCode(status) == "stopped")
                agent["activity"] = "本轮由用户停止";
        }
        Summary = Caption(status);
    }

    internal string Serialize(bool animate, bool expanded = false)
    {
        JsonObject Tree(string id)
        {
            var node = Agent(id).DeepClone().AsObject();
            node["children"] = new JsonArray(agents.Keys.Where(key => key != rootId && parents.GetValueOrDefault(key, rootId) == id)
                .Select(Tree).ToArray());
            return node;
        }
        var root = Tree(rootId);
        return JsonSerializer.Serialize(new { root, pulse, animate, expanded });
    }
}
