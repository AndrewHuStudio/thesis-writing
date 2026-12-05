using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

internal sealed class CrewPulseState
{
    private readonly Dictionary<string, JsonObject> agents = [];
    private readonly Dictionary<string, string> parents = [];
    private readonly HashSet<string> pending = [];
    private readonly List<JsonObject> transfers = [];
    private readonly Dictionary<string, (string Owner, JsonObject Node)> tools = [];
    private string rootId = "mediplan";
    internal JsonObject? LastHandoff { get; private set; }
    internal string Summary { get; private set; } = "智能体协作";

    internal static string Name(string role) => role switch
    {
        "mediplan" => "Lead", "rhino" => "Rhino", "requirements" => "Analyst", "topology" => "Topology",
        "plan_workflow" => "Plan Workflow", "gcn" => "GCN", "generation" => "Builder", "evaluation" => "Reviewer", _ => role
    };

    private static string Text(JsonObject item, string key) => item[key]?.ToString() ?? "";
    private static JsonObject NewAgent(string id, string role) =>
        new() { ["id"] = id, ["role"] = role, ["name"] = Name(role), ["status"] = "idle" };

    private JsonObject Root()
    {
        if (!agents.TryGetValue(rootId, out var root))
            agents[rootId] = root = NewAgent(rootId, rootId);
        return root;
    }

    private string Role(string id) => agents.TryGetValue(id, out var agent) ? Text(agent, "role") : "";

    internal void Coordinating()
    {
        var lead = Root();
        lead["status"] = "active";
        lead["activity"] = "处理本轮请求";
        Summary = Name(rootId);
    }

    private string? Parent(string role, string reference)
    {
        if (role == rootId) return rootId;
        if (pending.Contains(reference) && Role(reference) == role) return reference;
        if (reference.Length != 0) return null;
        var candidates = pending.Where(id => Role(id) == role).Take(2).ToArray();
        return candidates.Length == 1 ? candidates[0] : null;
    }

    internal bool Observe(JsonObject transfer)
    {
        var from = Text(transfer, "from");
        var to = Text(transfer, "to");
        var id = Text(transfer, "id");
        if (id.Length == 0 || from.Length == 0 || to.Length == 0 || from == to) return false;
        var label = transfer["summary"]?.ToString() ?? transfer["label"]?.ToString() ?? "处理设计任务";
        var status = transfer["state"]?.ToString();
        string senderId, recipientId;
        if (status == null)
        {
            if (agents.ContainsKey(id)) return false;
            if (parents.Count == 0 && rootId != from)
            {
                agents.Remove(rootId);
                rootId = from;
            }
            if (Parent(from, Text(transfer, "parent_invocation_id")) is not { } parent || id == rootId) return false;
            senderId = parent;
            recipientId = id;
            agents[id] = NewAgent(id, to);
            pending.Add(id);
            parents[id] = parent;
            Root();
        }
        else
        {
            if (!Matches(from, id, to, transfer["input_version"]?.ToString())) return false;
            senderId = id;
            recipientId = parents[id];
            CloseBranch(id, StatusCode(status));
        }

        var sender = agents[senderId];
        var recipient = agents[recipientId];
        sender["status"] = status == null ? "active" : StatusCode(status);
        sender["activity"] = status == null ? "协调设计任务" : sender["task"]?.ToString() ?? Caption(status);
        recipient["status"] = status == null ? "dispatched" : "active";
        recipient["activity"] = status == null ? label : "整理任务回执";
        if (status == null) recipient["task"] = label;
        var worker = status == null ? recipient : sender;
        foreach (var field in new[] { "input_version", "output_version", "parent_task_id" })
            if (transfer[field] != null) worker[field] = transfer[field]?.DeepClone();
        worker["invocation_id"] = id;
        Summary = $"{Name(to)} · {recipient["activity"]}";
        LastHandoff = new JsonObject { ["id"] = $"{id}:{(status == null ? "out" : "back")}", ["from"] = senderId,
            ["to"] = recipientId, ["label"] = label, ["status"] = status == null ? "dispatched" : StatusCode(status) };
        transfers.Add(LastHandoff);
        return true;
    }

    internal bool Matches(string worker, string id, string? parent = null, string? version = null) =>
        pending.Contains(id) && Role(id) == worker && (parent == null || parent == Role(parents[id])) &&
        (version == null || agents[id]["input_version"] is not { } input || input.ToString() == version);

    internal bool Advance(string worker, string id, string phase, string? inputVersion)
    {
        if (!Matches(worker, id, version: inputVersion)) return false;
        var agent = agents[id];
        var status = Text(agent, "status");
        if (!(phase == "received" && status == "dispatched" || phase == "running" && status is "dispatched" or "received"))
            return false;
        agent["status"] = phase == "received" ? phase : "active";
        if (inputVersion != null) agent["input_version"] = inputVersion;
        Summary = $"{Name(worker)} · {(phase == "received" ? "已接收" : "执行中")}";
        return true;
    }

    internal bool ObserveTool(JsonObject item)
    {
        var id = Text(item, "id");
        var role = Text(item, "worker");
        var reference = Text(item, "owner_id");
        var name = Text(item, "name");
        var state = Text(item, "state");
        if (id.Length == 0 || name.Length == 0 || role.Length == 0) return false;
        var key = $"tool:{id}";
        if (state == "running")
        {
            var owner = role == rootId ? rootId : pending.Contains(reference) && Role(reference) == role ? reference : null;
            if (owner == null || tools.ContainsKey(key)) return false;
            Root();
            var node = new JsonObject { ["id"] = key, ["kind"] = "tool", ["name"] = name, ["status"] = "active",
                ["activity"] = item["summary"]?.ToString(), ["children"] = new JsonArray() };
            tools[key] = (owner, node);
            agents[owner]["status"] = "active";
            Summary = $"{agents[owner]["name"]} · {name}";
            return true;
        }
        if (state is not ("done" or "failed" or "waiting") || !tools.TryGetValue(key, out var tool) ||
            Text(tool.Node, "status") != "active" || Text(tool.Node, "name") != name ||
            Role(tool.Owner) != role || (tool.Owner != rootId && tool.Owner != reference)) return false;
        EndTool(tool.Owner, tool.Node, state, item["summary"]?.ToString());
        return true;
    }

    private void EndTool(string owner, JsonObject node, string state, string? summary)
    {
        node["status"] = state;
        node["activity"] = summary;
        var receipts = (agents[owner]["toolReceipts"] ??= new JsonArray()).AsArray();
        receipts.Add(node.DeepClone());
    }

    private void CloseBranch(string owner, string state)
    {
        var incomplete = state is "done" or "waiting" or "partial" ? "paused" : state;
        foreach (var (parent, node) in tools.Values)
            if (parent == owner && Text(node, "status") == "active")
                EndTool(parent, node, incomplete, null);
        foreach (var child in pending.Where(id => parents[id] == owner).ToArray())
            CloseBranch(child, incomplete);
        agents[owner]["status"] = state;
        pending.Remove(owner);
    }

    private static string StatusCode(string status) => status switch
    {
        "已完成" or "已返回" => "done",
        "部分完成" => "partial",
        "已取消" or "已停止" => "stopped",
        "已过期" => "stale",
        "已中断" or "会话已中断" => "paused",
        "未完成" or "运行失败" or "执行失败" => "failed",
        "等待建筑师决定" or "等待用户" => "waiting",
        "待确认" or "待补资料" or "待确认拓扑" or "初始假设" or "硬约束冲突" => "done",
        _ => "idle"
    };

    internal static string Caption(string? status) => StatusCode(status ?? "") switch
    {
        "done" => "已完成", "partial" => "部分完成", "stopped" => "已停止", "paused" => "会话已中断",
        "failed" => "执行失败", "waiting" => "等待用户", "stale" => "已过期", _ => status ?? ""
    };

    internal void EndActiveWork(string status, string? interruptedAgent = null, string? invocation = null)
    {
        if (agents.Count == 0) return;
        if (invocation != null)
        {
            if (pending.Contains(invocation) && Role(invocation) == interruptedAgent)
                CloseBranch(invocation, StatusCode(status));
            return;
        }
        if (interruptedAgent == null)
            CloseBranch(rootId, StatusCode(status));
        else
            foreach (var id in pending.Where(id => Role(id) == interruptedAgent).ToArray())
                if (pending.Contains(id)) CloseBranch(id, StatusCode(status));
    }

    internal void Settle(string status)
    {
        if (agents.Count == 0) return;
        var endState = StatusCode(status);
        CloseBranch(rootId, endState);
        if (endState == "stopped") agents[rootId]["activity"] = "本轮由用户停止";
        Summary = Caption(status);
    }

    internal string Serialize(IReadOnlyList<JsonObject> handoffs, bool expanded)
    {
        Root();
        JsonObject Tree(string id)
        {
            var node = agents[id].DeepClone().AsObject();
            node["children"] = new JsonArray(parents.Where(pair => pair.Value == id).Select(pair => Tree(pair.Key))
                .Concat(tools.Values.Where(tool => tool.Owner == id && Text(tool.Node, "status") == "active")
                    .Select(tool => tool.Node.DeepClone())).ToArray());
            return node;
        }
        return JsonSerializer.Serialize(new { root = Tree(rootId), handoffs, transfers, expanded });
    }
}
