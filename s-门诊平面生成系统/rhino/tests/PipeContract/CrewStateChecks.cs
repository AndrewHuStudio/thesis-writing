using System.Text.Json.Nodes;
using OutpatientRhino;

internal static class CrewStateChecks
{
    internal static void Run()
    {
        var state = new CrewPulseState();
        var call = new JsonObject { ["id"] = "task-1", ["from"] = "mediplan", ["to"] = "requirements", ["summary"] = "解读任务书" };
        Check(state.Observe(call), "a real delegation must appear");
        Check(!state.Observe(call), "repeated event must not replay the animation");
        Check(!state.Observe(new JsonObject { ["tool"] = "read_brief" }), "a tool must not create a new agent");
        var live = JsonNode.Parse(state.Serialize(true))!;
        Check(live["root"]!["children"]![0]!["status"]!.ToString() == "dispatched", "dispatch pretended the worker was running");
        Check(!state.Observe(new JsonObject { ["id"] = "old", ["from"] = "requirements", ["to"] = "mediplan",
            ["state"] = "已完成" }), "a different invocation completed this task");
        Check(state.Advance("requirements", "task-1", "received", "first-input"), "receipt of matching input lost");
        Check(!state.Advance("requirements", "task-1", "running", "replaced-input"), "ran on a replaced input");
        Check(state.Advance("requirements", "task-1", "running", "first-input"), "production start lost");
        Check(!state.Advance("requirements", "task-1", "received", "first-input"), "old event moved running work backwards");
        Check(live["root"]!["children"]!.AsArray().Count == 1, "only dispatched agents should appear");
        Check(live["root"]!["children"]![0]!["context"] == null, "unknown usage must remain absent");
        Check(state.Observe(new JsonObject { ["id"] = "task-1", ["from"] = "requirements", ["to"] = "mediplan",
            ["state"] = "运行失败", ["summary"] = "原文读取失败" }), "the reverse receipt is a distinct handoff");
        state.Settle("部分完成");
        var failed = JsonNode.Parse(state.Serialize(false))!;
        Check(failed["root"]!["children"]![0]!["status"]!.ToString() == "failed", "failed work must remain failed");
        Check(failed["animate"]!.ToString() == "false", "restored state must not animate");
        var success = new CrewPulseState();
        success.Observe(call);
        success.Observe(new JsonObject { ["id"] = "task-1", ["from"] = "requirements", ["to"] = "mediplan", ["state"] = "已返回" });
        success.Settle("等待建筑师决定");
        var waiting = JsonNode.Parse(success.Serialize(false))!;
        Check(waiting["root"]!["status"]!.ToString() == "waiting", "waiting for a person must not be shown as running");
        Check(waiting["root"]!["children"]![0]!["status"]!.ToString() == "done", "completed specialist work stays complete");
        Check(failed["root"]!["status"]!.ToString() == "partial", "partial completion must be distinct from failure");
        var topology = new JsonObject { ["id"] = "task-2", ["from"] = "mediplan", ["to"] = "topology", ["summary"] = "设计拓扑" };
        success.Observe(topology);
        success.Settle("已取消");
        var stopped = JsonNode.Parse(success.Serialize(false, true))!;
        Check(stopped["root"]!["status"]!.ToString() == "stopped", "cancelled orchestration was not stopped");
        var children = stopped["root"]!["children"]!.AsArray();
        Check(children.Count == 2 && children[0]!["status"]!.ToString() == "done", "stopping lost completed work");
        Check(children[1]!["status"]!.ToString() == "stopped", "active specialist misclassified on stop");
        Check(stopped["expanded"]!.GetValue<bool>(), "manual detail preference lost");
        Check(stopped["history"] == null && stopped["summary"] == null && children.All(n => n!["last"] == null),
            "the view payload must not reintroduce a route transcript");
        Check(stopped["pulse"]!["from"]!.ToString() == "mediplan" && stopped["pulse"]!["to"]!.ToString() == "topology",
            "stopping invented a return handoff");
        Check(children.All(n => n!["context"] == null), "invented progress");
        var flow = new CrewPulseState();
        static JsonObject Edge(string id, string from, string to, string? status = null) =>
            new() { ["id"] = id, ["from"] = from, ["to"] = to, ["state"] = status };
        flow.Observe(Edge("design", "mediplan", "plan_workflow"));
        flow.Observe(Edge("gcn", "plan_workflow", "gcn"));
        flow.Observe(Edge("gcn", "gcn", "plan_workflow", "已完成"));
        flow.Observe(Edge("layout", "plan_workflow", "generation"));
        flow.Observe(Edge("design", "plan_workflow", "mediplan", "已取消"));
        flow.Settle("已取消");
        var workers = JsonNode.Parse(flow.Serialize(false))!["root"]!["children"]![0]!["children"]!.AsArray();
        Check(workers.Count == 2 && workers[0]!["status"]!.ToString() == "done" &&
            workers[1]!["status"]!.ToString() == "stopped", "nested dispatch marked the wrong executor");
        Console.WriteLine("crew dispatch, return, node reuse, waiting, failure, partial, cancellation and retained work passed");
    }

    private static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }
}
