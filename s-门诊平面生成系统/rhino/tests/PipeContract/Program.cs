using System.Text.Json;
using OutpatientRhino;

using var cases = JsonDocument.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "pipe-v1.json")));
foreach (var example in cases.RootElement.EnumerateArray())
{
    var name = example.GetProperty("name").GetString();
    var events = example.GetProperty("events").EnumerateArray().ToArray();
    var progress = new List<JsonElement>();
    var response = new BackendResponse();
    foreach (var item in events)
        response.Accept(item.GetRawText(), progress.Add);
    var expected = events.Where(message => message.String("kind") is "stage" or "text_delta");
    if (!progress.Select(message => message.GetRawText()).SequenceEqual(expected.Select(message => message.GetRawText())))
        throw new Exception($"Progress differs for {name}");
    var terminal = events.Last();
    var code = example.GetProperty("exit").GetInt32();
    try
    {
        var result = response.Complete(code);
        if (terminal.String("kind") != "result" || result.GetRawText() != terminal.GetRawText())
            throw new Exception($"Unexpected result for {name}");
    }
    catch (InvalidOperationException error) when (terminal.String("kind") == "error" && error.Message == terminal.String("message")) { }
    Console.WriteLine($"{name} passed");
}

var partial = new BackendResponse();
partial.Accept("""{"kind":"result","status":"no_layout_found","report":{"layout":null}}""", _ => { });
if (partial.Complete(2).String("status") != "no_layout_found") throw new Exception("Lost search failure report");
