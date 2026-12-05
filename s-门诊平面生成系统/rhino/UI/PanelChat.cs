using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly Button generatePlan = WelcomeEntrance.Suggestion("生成平面",
        "M2,2 H14 V14 H2 Z M7,2 V8 H10 M7,11 V14 M12,8 H14");
    private readonly Button attachBrief = WelcomeEntrance.Suggestion("上传任务书",
        "M3,1.5 H9 L13,5.5 V14.5 H3 Z M9,1.5 V5.5 H13 M8,12 V7 M5.8,9.2 L8,7 10.2,9.2");
    private readonly Button selectBoundary = WelcomeEntrance.Suggestion("选择用地红线",
        "M4,3 L11,2 M13,4 L14,11 M12,13 L3,14 M2,12 L2,5 M1,2 H4 V5 H1 Z M11,1 H14 V4 H11 Z M12,11 H15 V14 H12 Z M1,12 H4 V15 H1 Z");
    private readonly ConversationArea conversationArea;
    private PromptSuggestions? activeSuggestions;
    private int suggestionRevision;

    private Control CreateChatPanel()
    {
        var layout = ChatLayout.Column(0);
        var surface = new Panel { Content = layout, BackgroundColor = ChatTimeline.Background };
        var background = (System.Windows.Controls.Border)surface.ControlObject;
        var editor = (System.Windows.Controls.TextBox)composer.ControlObject;
        // Non-focusable text and blank space otherwise leave the caret in the composer.
        background.Focusable = true;
        System.Windows.Input.KeyboardNavigation.SetIsTabStop(background, false);
        background.PreviewMouseDown += (_, e) =>
        {
            if (editor.IsKeyboardFocused && e.OriginalSource != editor &&
                !(e.OriginalSource is System.Windows.Media.Visual hit && editor.IsAncestorOf(hit)))
                background.Focus();
        };
        options.Visible = false;
        settings.Click += (_, _) => { ShowBoundaryCard(); chat.Bottom(); };
        var snapshotMenu = new ButtonMenuItem { Text = "查看需求草稿与待核对事项" };
        snapshotMenu.Click += (_, _) => { if (HasFloor) Safely(() => ShowFloorSnapshot(session.FloorDraft)); };
        var adjustmentsMenu = new ButtonMenuItem { Text = "调整场地或空间配置" };
        adjustmentsMenu.Click += (_, _) => { if (HasFloor) Safely(ShowFloorAdjustments); };
        var entryMenu = new ButtonMenuItem { Text = "调整入口设置" };
        entryMenu.Click += async (_, _) => { if (HasFloor) await SafelyAsync(RequestFloorEntryTypes); };
        layout.ContextMenu = new ContextMenu { Items = { editProgram, settings, select, resumeFloor, snapshotMenu,
            adjustmentsMenu, entryMenu, configure } };
        resumeFloor.Click += async (_, _) => await SafelyAsync(OpenFloorDraft);
        var uploadMenu = new ButtonMenuItem { Text = "上传任务书" };
        var boundaryMenu = new ButtonMenuItem { Text = "选择已有固定轮廓" };
        var setbackMenu = new ButtonMenuItem { Text = "选择建筑退线" };
        setbackMenu.Click += async (_, _) => await SafelyAsync(PickSetback);
        var siteMenu = new ButtonMenuItem { Text = "选择用地红线" };
        uploadMenu.Click += (_, _) => ChooseBriefFile();
        boundaryMenu.Click += (_, _) => Safely(RequestBoundary);
        siteMenu.Click += async (_, _) => await SafelyAsync(PickSiteRedline);
        add.ContextMenu = new ContextMenu { Items = { uploadMenu, siteMenu, setbackMenu, boundaryMenu } };
        add.ToolTip = "上传任务书或选择项目边界";
        add.Click += (_, _) => add.ContextMenu.Show(add);
        var body = ChatLayout.Column(0);
        layout.Items.Add(new StackLayoutItem(new Panel { Content = body }, HorizontalAlignment.Stretch, expand: true));
        body.Items.Add(new StackLayoutItem(conversationArea, HorizontalAlignment.Stretch, expand: true));
        status.Visible = false;
        body.Items.Add(status);
        var composerFrame = ChatChrome.Composer(composer, add, composerAction, briefUpload, conversationArea, decisionCardHost);
        var input = new Panel { Content = composerFrame };
        var suggestions = WelcomeEntrance.SuggestionRow(generatePlan, attachBrief, selectBoundary);
        body.Items.Add(suggestions);
        body.Items.Add(input);
        background.SizeChanged += (_, _) =>
        {
            decisionHeightLimit = Math.Clamp((int)(background.ActualHeight * .45), 64, 350);
            if (decisionCardHost.Content is DecisionCardView card)
                card.SetDockedHeightLimit(decisionHeightLimit);
        };
        var glow = new WelcomeGlow(background, (System.Windows.UIElement)composerFrame.ControlObject,
            (System.Windows.UIElement)generatePlan.ControlObject, (System.Windows.UIElement)attachBrief.ControlObject,
            (System.Windows.UIElement)selectBoundary.ControlObject);
        void ArrangeComposer()
        {
            var centered = conversationArea.CenterWelcome;
            layout.Padding = new Padding(9);
            var column = (System.Windows.FrameworkElement)body.ControlObject;
            column.VerticalAlignment = centered ? System.Windows.VerticalAlignment.Center : System.Windows.VerticalAlignment.Stretch;
            column.MaxWidth = centered ? 456 : double.PositiveInfinity;
            var inset = centered ? 12 : 0;
            body.Padding = new Padding(inset, 0);
            input.Padding = new Padding(0, centered ? 18 : 2, 0, 0);
            suggestions.Visible = conversationArea.ShowingWelcome;
            glow.Show(conversationArea.ShowingWelcome);
        }
        conversationArea.PresentationChanged += ArrangeComposer;
        ArrangeComposer();
        chat.UserMessageAdded += _ => DismissSuggestions();
        attachBrief.Click += (_, _) => Safely(ChooseBriefFile);
        briefUpload.ChooseRequested += ChooseBriefFile;
        briefUpload.SelectionChanged += UpdateButtons;
        selectBoundary.Click += async (_, _) => await SafelyAsync(PickSiteRedline);
        generatePlan.Click += (_, _) => LoadPrompt("请帮我生成门诊平面。");
        return surface;
    }

    private void LoadPrompt(string prompt)
    {
        var draft = composer.Text ?? "";
        if (!draft.Split('\n').Any(line => line.Trim() == prompt))
        {
            draft = string.IsNullOrWhiteSpace(draft) ? prompt : prompt + Environment.NewLine + draft;
            composer.Text = draft;
        }
        composer.CaretIndex = draft.Length;
    }

    private void QueueSuggestions(MarkdownReply reply, JsonElement prompts, int revision)
    {
        if (prompts.ValueKind != JsonValueKind.Array || prompts.GetArrayLength() == 0) return;
        reply.AfterPresented(() =>
        {
            if (!IsDisposed && revision == suggestionRevision) ShowSuggestions(prompts);
        });
    }

    private void ShowSuggestions(JsonElement prompts)
    {
        if (prompts.ValueKind != JsonValueKind.Array || prompts.GetArrayLength() == 0) return;
        DismissSuggestions();
        var revision = suggestionRevision;
        var owner = session;
        activeSuggestions = new PromptSuggestions(prompts, (text, action) =>
        {
            if (IsDisposed || owner != session || revision != suggestionRevision || session.Running != null ||
                owner.Document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber || waitingForBoundary != null) return;
            DismissSuggestions();
            if (action == "collect_site") _ = SafelyAsync(CollectSiteForDesign);
            else if (action == "collect_setback") _ = SafelyAsync(() => CollectSiteForDesignAsync(true));
            else if (action == "analyze_site") _ = SafelyAsync(() => ContinueSiteAnalysis());
            else if (action == "pick_boundary") Safely(RequestBoundary);
            else if (action == "pick_setback") _ = SafelyAsync(PickSetback);
            else if (action == "pick_site_redline") _ = SafelyAsync(PickSiteRedline);
            else if (action == "attach_brief") Safely(ChooseBriefFile);
            else LoadPrompt(text);
        });
        chat.Add(activeSuggestions);
    }

    private void DismissSuggestions()
    {
        suggestionRevision++;
        if (activeSuggestions == null) return;
        chat.RemoveCard(activeSuggestions);
        activeSuggestions = null;
    }

    private Panel? pendingBoundaryCard;

    private void ShowBoundaryCard(bool inChat = true)
    {
        if (session.Boundary is not { } selected) return;
        RemoveBoundaryCard();
        options.Enabled = false;
        options = ChatLayout.Column(6);
        var count = selected.Ring.Length - 1;
        var heading = ChatTimeline.Text(selected.Source == Guid.Empty && selected.BriefGeometry == null
            ? "示例建筑外轮廓 · 概念试排" : "建筑外边界");
        heading.Font = new Font(SystemFont.Bold, 12);
        options.Items.Add(heading);
        options.Items.Add(ChatTimeline.Text($"面积 {selected.Area:0.##} m²  ·  周长 {selected.Perimeter:0.##} m  ·  {count} 条边", muted: true));
        options.Items.Add(new NativeControlHost(new BoundaryDiagram(selected)) { Height = 166 });
        if (selected.BriefGeometry is { } geometry)
            options.Items.Add(ChatTimeline.Text($"任务书 · {geometry.String("scope")} · {geometry.String("coordinate_frame")}", muted: true));
        if (inChat) pendingBoundaryCard = chat.Card(options);
        UpdateButtons();
    }

    private void RemoveBoundaryCard()
    {
        if (pendingBoundaryCard != null) chat.RemoveCard(pendingBoundaryCard);
        pendingBoundaryCard = null;
    }

}
