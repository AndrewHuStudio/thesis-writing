using System.Globalization;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using Eto.Forms;
using Native = System.Windows.Controls;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly Dictionary<string, Dictionary<string, object?>> archivedChats = new();
    private Dictionary<string, object?>? homeDraft;
    private readonly Dictionary<uint, Dictionary<string, object?>> documentViews = new();
    private Dictionary<string, object?>? historicalView;
    private bool switchingDocument;
    private string? activeChat;
    private string chatTitle = "";

    private void UpdateCaption() => caption?.Update(activeChat == null ? "" : chatTitle,
        pinnedByPanel != 0, activeChat != null, !HasActiveRequest);

    private void StartConversation(string message)
    {
        if (activeChat != null) return;
        var first = string.Join(" ", message.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        var title = new StringInfo(first);
        chatTitle = title.LengthInTextElements == 0 ? "新对话" : title.SubstringByTextElements(0, Math.Min(32, title.LengthInTextElements));
        activeChat = Guid.NewGuid().ToString("N");
        homeDraft = null;
        UpdateCaption();
    }

    private void SaveCurrentConversation()
    {
        if (historicalView != null) return;
        var snapshot = CaptureDesignSnapshot();
        if (activeChat == null && !conversationArea.CenterWelcome) StartConversation("设计对话");
        if (activeChat == null) homeDraft = snapshot;
        else
        {
            snapshot["chatTitle"] = chatTitle;
            archivedChats[activeChat] = snapshot;
        }
    }

    private void GoHome() => OpenConversation(null);

    private void OpenConversation(string? id)
    {
        SyncDocument();
        if (HasActiveRequest || (id == activeChat && (id != null || conversationArea.CenterWelcome)))
        {
            if (!HasActiveRequest && id == null) composer.Focus();
            return;
        }
        SaveCurrentConversation();
        var next = id == null ? homeDraft : archivedChats[id];
        ResetView();
        activeChat = id;
        chatTitle = next?.GetValueOrDefault("chatTitle") as string ?? "";
        if (next != null) RestoreSession(next, fromHistory: true);
        UpdateButtons();
        if (id == null) composer.Focus();
    }

    private void ResetView()
    {
        DismissSuggestions();
        RetireDraft();
        RemoveBoundaryCard();
        ClearPlan();
        ClearFloor();
        preview.Boundary = null;
        preview.SetSite(null, null, null);
        preview.Enabled = false;
        preview.ShowOverlays = false;
        activeSiteMap = null;
        chat.ClearConversation();
        session = new DesignSession();
        historicalView = null;
        activeChat = null;
        chatTitle = "";
        RenderDecisionCard();
        composer.Text = "";
        briefUpload.Clear();
        useAdvice.Checked = false;
        ShowStatus("");
        conversationArea.ReturnHome();
    }

    // A switched document acquires a fresh executable session even when the user
    // leaves another document's transcript on screen.
    private void PrepareInput()
    {
        SyncDocument();
        if (historicalView != null && !HasActiveRequest) ResetView();
    }

    private void SyncDocument()
    {
        var current = Rhino.RhinoDoc.ActiveDoc?.RuntimeSerialNumber ?? 0;
        if (current == session.Document || switchingDocument || IsDisposed) return;
        if (session.Running != null)
        {
            session.Running.Cancel();
            return;
        }
        switchingDocument = true;
        try
        {
            SaveCurrentConversation();
            documentViews[session.Document] = CaptureCurrentView();
            ResetView();
            homeDraft = null;
            if (!documentViews.TryGetValue(current, out var next) && session.DocumentFile is { } file)
                next = documentViews.Values.LastOrDefault(view => Equals(view.GetValueOrDefault("documentFile"), file));
            if (next != null)
                RestoreConversationSnapshot(next, fromHistory: true);
            UpdateButtons();
        }
        finally { switchingDocument = false; }
    }

    private static Native.ContextMenu Menu(Native.Button anchor) => new()
    {
        PlacementTarget = anchor,
        Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom
    };

    private void AddCommand(Native.ContextMenu menu, string name, Action invoke)
    {
        var item = new Native.MenuItem { Header = name };
        item.Click += (_, _) => Safely(invoke);
        menu.Items.Add(item);
    }

    private void ShowHistory(Native.Button anchor)
    {
        var menu = Menu(anchor);
        if (activeChat != null)
            menu.Items.Add(new Native.MenuItem { Header = chatTitle, IsCheckable = true, IsChecked = true, IsEnabled = false });
        foreach (var (id, data) in archivedChats.Reverse())
            if (id != activeChat) AddCommand(menu, (string)data["chatTitle"]!, () => OpenConversation(id));
        if (menu.Items.Count == 0) menu.Items.Add(new Native.MenuItem { Header = "暂无对话", IsEnabled = false });
        menu.IsOpen = true;
    }

    private void ShowConversationMenu(Native.Button anchor)
    {
        if (activeChat == null || HasActiveRequest) return;
        var menu = Menu(anchor);
        AddCommand(menu, "重命名", RenameConversation);
        AddCommand(menu, "复制整个对话", () => System.Windows.Clipboard.SetText(ConversationMarkdown()));
        AddCommand(menu, "导出对话…", ExportConversation);
        AddCommand(menu, "保存当前调试快照", () =>
        {
            var recording = BeginReview("手动保存当前对话", snapshot: true);
            if (recording == null) ShowStatus("尚未启用本机调试记录。");
            else recording.Dispose();
        });
        menu.IsOpen = true;
    }

    private void RenameConversation()
    {
        if (Rhino.UI.Dialogs.ShowEditBox("重命名对话", "对话名称", chatTitle, false, out var value)
            && !string.IsNullOrWhiteSpace(value))
        {
            chatTitle = value.Trim();
            UpdateCaption();
        }
    }

    private void ExportConversation()
    {
        using var dialog = new SaveFileDialog { Title = "导出整个对话", FileName =
            string.Concat(chatTitle.Take(80).Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c)) + ".md" };
        dialog.Filters.Add(new FileFilter("Markdown", ".md"));
        if (dialog.ShowDialog(composer) == DialogResult.Ok)
            File.WriteAllText(dialog.FileName, ConversationMarkdown(), new UTF8Encoding(false));
    }

    private string ConversationMarkdown()
    {
        var text = new StringBuilder().Append("# ").AppendLine(chatTitle);
        foreach (var row in chat.Capture(briefAnalysis))
        {
            var (role, content) = (row["kind"], row["value"]) switch
            {
                ("user", string message) => ("你", message),
                ("attachment", string[] parts) => ("你", string.Join(Environment.NewLine, parts.Where(s => s.Length > 0))),
                ("reply" or "note", string message) => ("MediPlan", message),
                ("reply", Dictionary<string, object?> answer) => (
                    answer.GetValueOrDefault("author") is string agent ? CrewPulseState.Name(agent) : "MediPlan",
                    answer.GetValueOrDefault("text") as string ?? ""),
                ("suggestions", var data) => ("后续建议", MarkdownData(data)),
                (_, var data) => ("工作记录", MarkdownData(data))
            };
            text.AppendLine().Append("## ").AppendLine(role).AppendLine().AppendLine(content);
        }
        void Appendix(string name, object value) =>
            text.AppendLine().Append("## ").AppendLine(name).AppendLine().AppendLine(MarkdownData(value));
        if (session.Boundary is { } boundary) Appendix("建筑边界", new { boundary.Area, boundary.Ring });
        if (session.Program != null) Appendix("空间清单", session.Program);
        if (HasFloor) Appendix("首层需求草稿", session.FloorDraft);
        if (session.Report.ValueKind == JsonValueKind.Object) Appendix("方案与评估", session.Report);
        return text.ToString();
    }

    private static string MarkdownData(object? value) => "```json\n" + JsonSerializer.Serialize(value,
        new JsonSerializerOptions { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }) + "\n```";
}
