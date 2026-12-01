using System.Text.Json;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private object? RestoreTranscript(Dictionary<string, object?>[] rows)
    {
        object? generation = null;
        foreach (var row in rows)
        {
            var value = row["value"];
            switch (row["kind"], value)
            {
                case ("coordinator", Dictionary<string, object?> turnData):
                    conversationArea.Enter();
                    var turn = new CoordinatorTurn();
                    chat.Add(turn);
                    briefAnalysis = turn.Restore(turnData, null) ?? briefAnalysis;
                    break;
                case ("requirements", Dictionary<string, object?> card):
                    var owner = NewAnalysis();
                    owner.Restore(card);
                    if (card["active"] is true) briefAnalysis = owner;
                    break;
                case ("resultRun", Dictionary<string, object?> result):
                    currentResultRun = BeginProgress("平面生成记录");
                    generation = result;
                    break;
                case ("generation", Dictionary<string, object?> progress):
                    BeginProgress("执行记录").RestoreGeneration(progress, progress["title"] as string ?? "执行记录");
                    break;
                case ("reply", string answer): conversationArea.Enter(); chat.RestoreMessage(answer, false); break;
                case ("user", string text): chat.RestoreMessage(text, true); break;
                case ("attachment", string[] parts): chat.SayAttachment(parts[0], parts[1], false); break;
                case ("note", string note): chat.Explain(note); break;
                case ("suggestions", JsonElement suggestions): ShowSuggestions(suggestions); break;
            }
        }
        return generation;
    }
}
