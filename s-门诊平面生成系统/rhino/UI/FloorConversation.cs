using System.Text.Json;
using Eto.Forms;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private JsonElement presentedFloorDraft;

    private void ShowFloorCard()
    {
        var draft = session.FloorDraft;
        if (presentedFloorDraft.ValueKind == JsonValueKind.Object && JsonElement.DeepEquals(presentedFloorDraft, draft))
        {
            briefAnalysis?.SetFloorState(draft);
            return;
        }
        if (floorCard is FloorStreamMessage previous)
        {
            var before = previous.Draft.Value("approvals");
            var after = draft.Value("approvals");
            var cases = draft.Value("cases");
            var receipt = before.String("site") == null && after.String("site") != null ? "已确认用地红线与进场点"
                : before.String("standards") == null && after.String("standards") != null ? "已核对规范依据"
                : before.String("release") == null && after.String("release") != null ? "已确认首层需求配置"
                : previous.Draft.Value("cases").String("status") != cases.String("status") ? cases.String("status") switch
                {
                    "skipped" => "已跳过参考案例", "selected" => $"已采用 {cases.Items("selected").Count()} 项案例做法",
                    _ => "参考案例资料已更新"
                } : "需求草稿已更新";
            previous.Archive(receipt);
        }
        AddFloorMessage("prompt", draft, active: true);
        presentedFloorDraft = draft.Clone();
        briefAnalysis?.SetFloorState(draft);
        chat.Follow();
    }

    private static bool SameFloorValue(JsonElement a, JsonElement b) => a.ValueKind == b.ValueKind &&
        (a.ValueKind == JsonValueKind.Undefined || JsonElement.DeepEquals(a, b));

    private void AddFloorMessage(string kind, JsonElement draft, bool active = false, string? receipt = null)
    {
        var row = new FloorStreamMessage(kind, draft, active, ShowFloorSnapshot);
        if (kind != "prompt" || !active)
            row.Archive(receipt ?? (kind == "prompt" ? "历史需求确认" : "历史需求资料"));
        else
        {
            floorCard = row;
            BindFloorPrompt(row);
        }
        conversationArea.Enter();
        chat.Add(row);
    }

    private void BindFloorPrompt(FloorStreamMessage row)
    {
        var serial = session.FloorDocument;
        var view = new FloorReviewView(Invoke);
        view.AddHandler(System.Windows.Controls.Expander.ExpandedEvent,
            new System.Windows.RoutedEventHandler((_, _) => chat.HoldReadingPosition()));
        BuildFloorPrompt(view, row.Draft);
        presentedFloorDraft = row.Draft;
        row.Content = new NativeControlHost(view);
        view.BindHostHeight(row, () => row.Active);

        Task Invoke(Func<Task> action) => SafelyAsync(async () =>
        {
            if (!row.Active || floorCard != row || session.FloorDocument != serial || session.Running != null)
                return;
            FloorDocument();
            await action();
        });
    }

    private void RestoreFloorMessage(Dictionary<string, object?> saved)
    {
        if (saved.GetValueOrDefault("draft") is not JsonElement { ValueKind: JsonValueKind.Object } draft) return;
        var kind = saved.GetValueOrDefault("kind") as string;
        if (kind is not ("summary" or "readings" or "readingNote" or "prompt")) return;
        AddFloorMessage(kind, draft,
            saved.GetValueOrDefault("active") is true && session.FloorDocument != 0,
            saved.GetValueOrDefault("receipt") as string);
    }
}
