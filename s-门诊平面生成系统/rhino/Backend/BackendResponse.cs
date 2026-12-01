using System.Text.Json;

namespace OutpatientRhino;

internal sealed class BackendResponse
{
    private JsonElement result;
    private string? error;

    internal void Accept(string line, Action<JsonElement> progress)
    {
        using var document = JsonDocument.Parse(line);
        var message = document.RootElement;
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

    internal JsonElement Complete(int exitCode)
    {
        if (error != null) throw new InvalidOperationException(error);
        if (result.ValueKind == JsonValueKind.Object && exitCode is 0 or 2) return result;
        throw new InvalidOperationException($"后端退出（代码 {exitCode}）。请检查 Python 依赖、模型权重和 API 配置。");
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
