using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

internal sealed partial class CoordinatorTurn
{
    internal bool LocalDispatch { get; set; }
    internal string? LastDesignOutcome { get; private set; }
    internal JsonElement? LastDesignExecution { get; private set; }
    private string Dispatcher => LocalDispatch ? "rhino" : "mediplan";
    private bool HasCompletedStep => LastReceipt != null || entries.Any(entry =>
        entry["kind"]?.ToString() == "handoff" && entry["state"]?.ToString() is "已完成" or "已返回");

    internal void ObserveCrewTools(JsonElement item)
    {
        foreach (var tool in item.Items("crew_tools"))
        {
            if (JsonNode.Parse(tool.GetRawText()) is not JsonObject record) continue;
            if (tool.String("name") is not { Length: > 0 } name) continue;
            record["name"] = RequirementAnalysisCard.NameOf(name);
            record["kind"] = "crew_tool";
            if (!crew.ObserveTool(record)) continue;
            entries.Add(record);
        }
    }

    internal void ObserveWorkflow(JsonElement item)
    {
        if (item.String("task_ref") is { } task && item.String("stage") is { } agent && item.String("status") is { } phase)
            AdvanceDesign(agent, task, phase, item.String("task_input_version"));
        var status = item.String("status") switch { "completed" => "已完成", "failed" => "执行失败", _ => null };
        if (RecordHandoff(item.Value("handoff"), status, item.String("task_name")) && item.String("status") == "running" &&
            item.String("stage") is { } worker && HandoffId(item.Value("handoff")) is { } legacyCall)
            AdvanceDesign(worker, legacyCall, "running", null);
        if (item.String("analysis_note") is { Length: > 0 } note)
            AgentNote(item.String("stage"), note);
    }

    internal string BeginDesign(string agent, string label)
    {
        var id = Guid.NewGuid().ToString("N");
        LastDesignExecution = null;
        var registered = RecordHandoff(JsonSerializer.SerializeToElement(new { id, from = Dispatcher, to = agent, parent_task_id = TurnId }), summary: label);
        if (registered && agent == "topology")
            Busy(label);
        return id;
    }

    internal void InterruptDesign(string agent, string id, string status, JsonElement execution)
    {
        if (!crew.Matches(agent, id, Dispatcher, execution.String("input_version"))) return;
        LastDesignExecution = execution.ValueKind == JsonValueKind.Object ? execution.Clone() : null;
        LastDesignOutcome = status;
        RecordInterruption(status, agent, id);
    }

    private void RecordInterruption(string status, string? agent = null, string? invocation = null)
    {
        entries.Add(new JsonObject { ["kind"] = "interrupted", ["state"] = status, ["agent"] = agent, ["invocation_id"] = invocation });
        crew.EndActiveWork(status, agent, invocation);
    }

    internal void EndDesign(string agent, string id, string status, JsonElement execution = default)
    {
        if (!crew.Matches(agent, id, Dispatcher, execution.String("input_version"))) return;
        LastDesignOutcome = status;
        LastDesignExecution = execution.ValueKind == JsonValueKind.Object ? execution.Clone() : null;
        RecordHandoff(JsonSerializer.SerializeToElement(new { id, from = agent, to = Dispatcher,
            input_version = execution.String("input_version"), output_version = execution.String("output_version") }), status, status);
    }
}
