using System.Text.Json;

namespace OutpatientRhino;

internal sealed record ExecutionScope(string session_id, string turn_id, string invocation_id, string parent_task_id);
internal sealed class StaleExecutionException(string message) : InvalidOperationException(message);

internal sealed class BackendResponse(ExecutionScope? expected = null, string? inputVersion = null)
{
    private JsonElement result;
    private string? error;
    private int sequence;
    private bool discarded;
    private readonly Dictionary<string, (string From, string To, string? Version)> active = [];
    private readonly HashSet<string> closed = [];

    private bool AcceptTask(JsonElement message)
    {
        var edge = message.Value("handoff");
        var id = edge.String("invocation_id");
        if (id != null && edge.String("from") is { } from && edge.String("to") is { } to)
        {
            if (closed.Contains(id) || edge.String("parent_task_id") != expected!.invocation_id) return false;
            var input = edge.String("input_version");
            if (message.String("event") is "returned" or "failed" || to == "plan_workflow")
            {
                if (!active.TryGetValue(id, out var work) || work.To != from || work.From != to ||
                    work.Version != null && work.Version != input) return false;
                active.Remove(id);
                closed.Add(id);
                return true;
            }
            return active.TryAdd(id, (from, to, input));
        }
        if (message.String("task_ref") is not { } task) return true;
        if (!active.TryGetValue(task, out var worker)) return false;
        if (message.String("task_input_version") is { } version)
        {
            if (worker.Version != null && version != worker.Version) return false;
            active[task] = (worker.From, worker.To, version);
        }
        return true;
    }

    internal void Accept(string line, Action<JsonElement> progress)
    {
        using var document = JsonDocument.Parse(line);
        var message = document.RootElement;
        if (expected != null)
        {
            var trace = message.Value("execution");
            if (trace.String("session_id") != expected.session_id || trace.String("turn_id") != expected.turn_id ||
                trace.String("invocation_id") != expected.invocation_id || trace.String("parent_task_id") != expected.parent_task_id ||
                trace.String("input_version") != inputVersion)
            {
                discarded = true;
                return;
            }
            if (!trace.Value("sequence").TryGetInt32(out var index) || index > sequence + 1)
                throw new InvalidOperationException("后端事件序号中断。");
            if (index <= sequence) return;
            sequence = index;
            if (!AcceptTask(message)) return;
        }
        if (error != null || result.ValueKind == JsonValueKind.Object)
            throw new InvalidOperationException("后端在终态之后仍返回了事件。");
        switch (message.String("kind"))
        {
            case "stage":
            case "text_delta":
                progress(message.Clone());
                break;
            case "result":
                result = message.Clone();
                break;
            case "error":
                error = message.String("message");
                break;
        }
    }

    internal JsonElement Complete(int exitCode, string stderr = "")
    {
        if (error != null) throw new InvalidOperationException(error);
        if (result.ValueKind == JsonValueKind.Object && exitCode is 0 or 2) return result;
        if (discarded && result.ValueKind != JsonValueKind.Object && exitCode == 0)
            throw new StaleExecutionException("已忽略过期回执，当前任务未收到匹配的结果。");
        var detail = stderr.Trim();
        if (detail.Length > 1600) detail = detail[^1600..];
        throw new InvalidOperationException($"后端退出（代码 {exitCode}）。" +
            (detail.Length == 0 ? "请检查 Python 依赖、模型权重和 API 配置。" : detail));
    }
}

internal static class JsonValues
{
    internal static JsonElement Value(this JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var property) ? property : default;

    internal static string? String(this JsonElement element, string name) =>
        element.Value(name) is { ValueKind: JsonValueKind.String } value ? value.GetString() : null;

    internal static IEnumerable<JsonElement> Items(this JsonElement element, string name) =>
        element.Value(name) is { ValueKind: JsonValueKind.Array } values ? values.EnumerateArray() : [];

    internal static double? Number(this JsonElement element, string name) =>
        element.Value(name) is { ValueKind: JsonValueKind.Number } value && value.TryGetDouble(out var number) ? number : null;
}
