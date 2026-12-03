using System.Text.Json;
using OutpatientRhino;

internal static class ReceiptChecks
{
    internal static void Run()
    {
        var scope = new ExecutionScope("document-a", "turn-2", "new-call", "turn-2");
        string Event(int sequence, string? call = null, string version = "draft-2") =>
            JsonSerializer.Serialize(new { kind = "stage", draft = new { id = "M01", count = 3 }, execution = new {
                scope.session_id, scope.turn_id, scope.parent_task_id, invocation_id = call ?? scope.invocation_id,
                sequence, input_version = version } });
        var response = new BackendResponse(scope, "draft-2");
        int applications = 0;
        void Apply(JsonElement item)
        {
            if (item.Value("draft").Number("count") == 3) applications++;
        }
        response.Accept(Event(1), Apply);
        response.Accept(Event(1), Apply);
        response.Accept(Event(2, "old-call"), Apply);
        response.Accept(Event(2, version: "draft-1"), Apply);
        try { response.Accept(Event(3), Apply); throw new Exception("Sequence gap accepted"); }
        catch (InvalidOperationException) { }
        if (applications != 1) throw new Exception("A stale or duplicate event applied a design twice");
        response.Accept(Event(2), Apply);
        if (applications != 2) throw new Exception("Expected next valid receipt");
        Console.WriteLine("old invocation, replaced input, replay and missing sequence all blocked before application");
    }
}
