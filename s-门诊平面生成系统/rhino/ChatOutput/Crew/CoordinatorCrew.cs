using System.Text.Json;

namespace OutpatientRhino;

internal sealed partial class CoordinatorTurn
{
    internal bool LocalDispatch { get; set; }
    internal string? LastDesignOutcome { get; private set; }
    private string Dispatcher => LocalDispatch ? "rhino" : "mediplan";
    private bool HasCompletedStep => LastReceipt != null || entries.Any(entry =>
        entry["kind"]?.ToString() == "handoff" && entry["state"]?.ToString() is "已完成" or "已返回");

    internal void ObserveWorkflow(JsonElement item)
    {
        if (item.String("task_ref") is { } task && item.String("stage") is { } agent && item.String("status") is { } phase)
            AdvanceDesign(agent, task, phase, item.String("task_input_version"));
        var status = item.String("status") switch { "completed" => "已完成", "failed" => "执行失败", _ => null };
        if (RecordHandoff(item.Value("handoff"), status, item.String("task_name")) && item.String("status") == "running" &&
            item.String("stage") is { } worker && HandoffId(item.Value("handoff")) is { } legacyCall)
            AdvanceDesign(worker, legacyCall, "running", null);
    }

    internal string BeginDesign(string agent, string label)
    {
        var id = Guid.NewGuid().ToString("N");
        RecordHandoff(JsonSerializer.SerializeToElement(new { id, from = Dispatcher, to = agent, parent_task_id = TurnId }), summary: label);
        return id;
    }

    internal void InterruptDesign(string agent, string status)
    {
        LastDesignOutcome = status;
        RecordInterruption(status, agent);
    }

    private void RecordInterruption(string status, string? agent = null)
    {
        entries.Add(new System.Text.Json.Nodes.JsonObject { ["kind"] = "interrupted", ["state"] = status, ["agent"] = agent });
        crew.EndActiveWork(status, agent);
    }

    internal void EndDesign(string agent, string id, string status, JsonElement execution = default)
    {
        if (!crew.Matches(agent, id, Dispatcher, execution.String("input_version"))) return;
        LastDesignOutcome = status;
        RecordHandoff(JsonSerializer.SerializeToElement(new { id, from = agent, to = Dispatcher,
            input_version = execution.String("input_version"), output_version = execution.String("output_version") }), status, status);
    }
}
