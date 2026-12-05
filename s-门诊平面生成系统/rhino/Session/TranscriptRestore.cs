using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void RestoreTranscriptRows(Dictionary<string, object?>[] rows, bool readOnly, string? currentTopology = null, uint? historyOwner = null)
    {
        JsonElement priorCaseOptions = default;
        SiteMapCard? priorSiteMap = null;
        foreach (var row in rows)
        {
            var value = row["value"];
            switch (row["kind"], value)
            {
                case ("floorMessage", Dictionary<string, object?> floorMessage):
                    RestoreFloorMessage(floorMessage, readOnly);
                    break;
                case ("topology", JsonElement graph) when (!readOnly || historyOwner > 0) && graph.String("checksum") != currentTopology:
                    AddTopologyCard(graph, false, historyOwner);
                    break;
                case ("siteMap", JsonElement map):
                    priorSiteMap = AddSiteMapCard(map, readOnly, priorSiteMap);
                    break;
                case ("boundary", _):
                    if (!readOnly) ShowBoundaryCard();
                    break;
                case ("coordinator", Dictionary<string, object?> turnData) when !WasLocalEntryTurn(turnData):
                    conversationArea.Enter();
                    var turn = new CoordinatorTurn(chat.HoldReadingPosition, chat.ScrollBy) { ResizeCrew = chat.ResizeTranscriptRow };
                    chat.Add(turn);
                    var child = turn.Restore(turnData, null);
                    if (readOnly) turn.ReconcileDecision(null);
                    else briefAnalysis = child ?? briefAnalysis;
                    priorCaseOptions = ReadSavedCaseOptions(turnData);
                    break;
                case ("requirements", Dictionary<string, object?> card):
                    var owner = NewAnalysis();
                    owner.Restore(card);
                    if (!readOnly && card["active"] is true) briefAnalysis = owner;
                    break;
                case ("reply", string or Dictionary<string, object?>):
                    conversationArea.Enter();
                    var answer = value as Dictionary<string, object?>;
                    var reply = chat.AddMarkdownReply();
                    reply.SetCaseEvidence(answer == null ? priorCaseOptions :
                        answer.GetValueOrDefault("cases") is JsonElement cases ? cases : default,
                        answer?.GetValueOrDefault("caseNotice") as string);
                    reply.Restore(value as string ?? answer?.GetValueOrDefault("text") as string ?? "",
                        answer?.GetValueOrDefault("author") as string);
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
    }

    private static bool WasLocalEntryTurn(Dictionary<string, object?> turn)
    {
        if (turn.GetValueOrDefault("entries") is not IEnumerable<JsonObject> entries ||
            turn.GetValueOrDefault("children") is not IEnumerable<Dictionary<string, object?>> children)
            return false;
        var work = entries.Where(entry => entry["kind"]?.ToString() == "handoff").ToArray();
        var local = work.Where(entry => entry["from"]?.ToString() == "rhino").ToArray();
        var records = children.SelectMany(child =>
            child.GetValueOrDefault("records") as IEnumerable<JsonObject> ?? []).ToArray();
        return local.Length > 0 && local.All(entry => entry["to"]?.ToString() == "requirements" &&
            entry["summary"]?.ToString() is "提出首层入口类型" or "确认平面入口") &&
            work.All(entry => entry["from"]?.ToString() == "rhino" || entry["to"]?.ToString() == "rhino") &&
            records.Length > 0 && records.All(record => record["action"]?.ToString() is "suggest_entries" or "confirm_entries") &&
            !entries.Any(entry => entry["kind"]?.ToString() == "commentary");
    }

    // Some snapshots stored the completed report in the turn and saved the reply as plain text.
    private static JsonElement ReadSavedCaseOptions(Dictionary<string, object?> turn)
    {
        JsonArray? latest = null;
        foreach (var child in (turn.GetValueOrDefault("children") as IEnumerable<Dictionary<string, object?>> ?? []))
        {
            foreach (var record in (child.GetValueOrDefault("records") as IEnumerable<JsonObject> ?? []))
            foreach (var call in (record["calls"] as JsonArray ?? []).OfType<JsonObject>())
                if (call["tool"]?.ToString() is "recommend_cases" or "interpret_cases" && call["report"] is JsonObject report &&
                    report["options"] is JsonArray options)
                    latest = options;
        }
        return latest == null ? default : JsonSerializer.SerializeToElement(latest);
    }
}
