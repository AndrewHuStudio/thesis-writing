using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private object? RestoreTranscript(Dictionary<string, object?>[] rows, bool readOnly = false)
    {
        object? generation = null;
        JsonElement priorCaseOptions = default;
        foreach (var row in rows)
        {
            var value = row["value"];
            switch (row["kind"], value)
            {
                case ("floorMessage", Dictionary<string, object?> floorMessage):
                    RestoreFloorMessage(floorMessage);
                    break;
                case ("siteMap", JsonElement map):
                    conversationArea.Enter();
                    chat.Add(new SiteMapCard(map));
                    break;
                case ("boundary", _):
                    if (!readOnly) ShowBoundaryCard();
                    break;
                case ("coordinator", Dictionary<string, object?> turnData):
                    conversationArea.Enter();
                    var turn = new CoordinatorTurn(chat.HoldReadingPosition, chat.ScrollBy) { ResizeCrew = chat.ResizeTranscriptRow };
                    chat.Add(turn);
                    var child = turn.Restore(turnData, null);
                    if (!readOnly) briefAnalysis = child ?? briefAnalysis;
                    priorCaseOptions = ReadSavedCaseOptions(turnData);
                    break;
                case ("requirements", Dictionary<string, object?> card):
                    var owner = NewAnalysis();
                    owner.Restore(card);
                    if (!readOnly && card["active"] is true) briefAnalysis = owner;
                    break;
                case ("resultRun", Dictionary<string, object?> result):
                    if (readOnly)
                    {
                        BeginProgress("平面生成记录").RestoreGeneration(result, "历史平面生成记录");
                        break;
                    }
                    currentResultRun = BeginProgress("平面生成记录");
                    generation = result;
                    break;
                case ("generation", Dictionary<string, object?> progress):
                    BeginProgress("执行记录").RestoreGeneration(progress, progress["title"] as string ?? "执行记录");
                    break;
                case ("reply", string or Dictionary<string, object?>):
                    conversationArea.Enter();
                    var answer = value as Dictionary<string, object?>;
                    var reply = chat.AddMarkdownReply();
                    reply.SetCases(answer?.GetValueOrDefault("cases") is JsonElement cases ? cases : priorCaseOptions);
                    reply.Restore(value as string ?? answer?.GetValueOrDefault("text") as string ?? "");
                    priorCaseOptions = default;
                    break;
                case ("user", string text):
                    priorCaseOptions = default;
                    chat.RestoreMessage(text, true);
                    break;
                case ("attachment", string[] parts):
                    priorCaseOptions = default;
                    chat.SayAttachment(parts[0], parts[1], false);
                    break;
                case ("note", string note): chat.Explain(note); break;
                case ("suggestions", JsonElement suggestions) when !readOnly: ShowSuggestions(suggestions); break;
            }
        }
        return generation;
    }

    // Some snapshots stored the completed report in the turn and saved the reply as plain text.
    private static JsonElement ReadSavedCaseOptions(Dictionary<string, object?> turn)
    {
        JsonArray? latest = null;
        foreach (var child in (turn.GetValueOrDefault("children") as IEnumerable<Dictionary<string, object?>> ?? []))
        {
            foreach (var record in (child.GetValueOrDefault("records") as IEnumerable<JsonObject> ?? []))
            foreach (var call in (record["calls"] as JsonArray ?? []).OfType<JsonObject>())
                if (call["tool"]?.ToString() == "recommend_cases" && call["report"] is JsonObject report &&
                    report["options"] is JsonArray options)
                    latest = options;
        }
        return latest == null ? default : JsonSerializer.SerializeToElement(latest);
    }
}
