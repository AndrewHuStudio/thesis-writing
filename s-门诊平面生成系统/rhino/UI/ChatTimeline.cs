using Eto.Drawing;
using Eto.Forms;
using DependencyObject = System.Windows.DependencyObject;
using FrameworkElement = System.Windows.FrameworkElement;
using Input = System.Windows.Input;
using Media = System.Windows.Media;
using ScrollBar = System.Windows.Controls.Primitives.ScrollBar;
using ScrollContentPresenter = System.Windows.Controls.ScrollContentPresenter;
using ScrollViewer = System.Windows.Controls.ScrollViewer;
using VisualTreeHelper = System.Windows.Media.VisualTreeHelper;
using System.Windows.Threading;

namespace OutpatientRhino;

internal sealed class ChatTimeline : Scrollable
{
    private readonly StackLayout messages = new()
    {
        Spacing = 10,
        HorizontalContentAlignment = HorizontalAlignment.Stretch
    };
    private readonly List<(FrameworkElement Surface, int Indent)> bubbles = [];
    private readonly StackLayout stream = ChatLayout.Column(2);
    private bool followsLatest = true;
    private bool followPending;
    private bool released;
    private ScrollViewer? wheelViewer;
    private double wheelTarget;
    private DispatcherOperation? wheelApply, wheelReset;

    internal static readonly Color Ink = Color.FromArgb(30, 30, 30);
    internal static readonly Color Muted = Color.FromArgb(76, 76, 76);
    private static readonly Color UserSurface = Color.FromArgb(240, 240, 240);
    internal static readonly Color CardSurface = Color.FromArgb(246, 246, 246);
    private static readonly Color ResultSurface = Color.FromArgb(246, 246, 246);

    internal ChatTimeline()
    {
        Border = BorderType.None;
        BackgroundColor = Colors.White;
        ExpandContentWidth = true;
        MinimumSize = new Size(140, 96);
        stream.Padding = new Padding(8, 5, 8, 10);
        stream.Items.Add(messages);
        Content = stream;
        if (ControlObject is FrameworkElement root)
        {
            root.Loaded += (_, _) => ConfigureScrolling();
            root.Unloaded += (_, _) => StopWheelScroll();
        }
        SizeChanged += (_, _) =>
        {
            foreach (var bubble in bubbles)
                bubble.Surface.MaxWidth = BubbleWidth(bubble.Indent);
        };
    }

    private static readonly System.Windows.Controls.ControlTemplate TranscriptTemplate = ChatChrome.LoadTemplate("TranscriptScroll");

    private void ConfigureScrolling()
    {
        if (NativeViewer is not { } viewer)
            return;
        viewer.HorizontalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Disabled;
        viewer.ClipToBounds = true;
        viewer.CanContentScroll = false;
        viewer.PreviewMouseWheel -= OnWheel;
        viewer.PreviewMouseWheel += OnWheel;
        viewer.PreviewKeyDown -= OnScrollKey;
        viewer.PreviewKeyDown += OnScrollKey;
        viewer.VerticalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Auto;
        viewer.Template = TranscriptTemplate;
        viewer.ApplyTemplate();
        if (viewer.Template.FindName("PART_VerticalScrollBar", viewer) is ScrollBar bar)
        {
            bar.Scroll -= OnScrollBar;
            bar.Scroll += OnScrollBar;
        }
        viewer.ScrollChanged -= UpdateTopFade;
        viewer.ScrollChanged += UpdateTopFade;
        ApplyTopFade(viewer);
    }

    private void OnWheel(object sender, Input.MouseWheelEventArgs args)
    {
        if (args.Delta == 0 || Input.Keyboard.Modifiers != Input.ModifierKeys.None) return;
        ScrollBy(-args.Delta / 120.0 * 48);
        args.Handled = true;
    }

    internal void ScrollBy(double delta)
    {
        if (released || delta == 0 || !double.IsFinite(delta) ||
            NativeViewer is not { IsLoaded: true, IsVisible: true } viewer || viewer.ScrollableHeight <= 0) return;

        if (wheelViewer != viewer) StopWheelScroll();
        var offset = wheelViewer == viewer ? wheelTarget : viewer.VerticalOffset;
        var target = Math.Clamp(offset + delta, 0, viewer.ScrollableHeight);
        followsLatest = viewer.ScrollableHeight - target <= 2;
        if (target == offset) return;

        wheelViewer = viewer;
        wheelTarget = target;
        wheelReset?.Abort();
        wheelReset = null;
        wheelApply ??= viewer.Dispatcher.InvokeAsync(ApplyWheelScroll, DispatcherPriority.Loaded);
    }

    private void ApplyWheelScroll()
    {
        wheelApply = null;
        if (wheelViewer is not { IsLoaded: true, IsVisible: true } viewer)
        {
            StopWheelScroll();
            return;
        }

        var limit = viewer.ScrollableHeight;
        wheelTarget = followsLatest ? limit : Math.Min(wheelTarget, limit);
        if (followsLatest) viewer.ScrollToBottom();
        else viewer.ScrollToVerticalOffset(wheelTarget);
        // ScrollViewer applies its queued offset during layout, at Render priority.
        // Until that layout runs, fresh input must accumulate against this target.
        wheelReset = viewer.Dispatcher.InvokeAsync(() =>
        {
            wheelReset = null;
            wheelViewer = null;
        }, DispatcherPriority.Loaded);
    }

    private void StopWheelScroll()
    {
        wheelApply?.Abort();
        wheelReset?.Abort();
        wheelApply = wheelReset = null;
        wheelViewer = null;
    }

    private void OnScrollBar(object sender, System.Windows.Controls.Primitives.ScrollEventArgs args) => StopWheelScroll();

    private void OnScrollKey(object sender, Input.KeyEventArgs args)
    {
        if (args.Key is Input.Key.Up or Input.Key.Down or Input.Key.PageUp or Input.Key.PageDown or Input.Key.Home or Input.Key.End)
            StopWheelScroll();
    }

    internal event Action<bool>? UserMessageAdded;
    internal event Action<string>? UserTextAdded;
    internal event Action<bool>? HasRowsChanged;

    private void UpdateTopFade(object sender, System.Windows.Controls.ScrollChangedEventArgs args)
    {
        if (sender is ScrollViewer viewer && args.OriginalSource == viewer)
        {
            if (wheelViewer == null && args.VerticalChange != 0 && args.ExtentHeightChange == 0 && args.ViewportHeightChange == 0)
                followsLatest = viewer.ScrollableHeight - viewer.VerticalOffset < 4;
            ApplyTopFade(viewer);
        }
    }

    private static void ApplyTopFade(ScrollViewer viewer)
    {
        if (viewer.Template?.FindName("PART_ScrollContentPresenter", viewer) is not ScrollContentPresenter viewport)
            return;
        var depth = Math.Min(14, viewer.ContentVerticalOffset);
        if (depth <= 0)
        {
            viewport.OpacityMask = null;
            return;
        }
        var end = new System.Windows.Point(0, depth);
        if (viewport.OpacityMask is Media.LinearGradientBrush previous && previous.EndPoint == end)
            return;
        var fade = new Media.LinearGradientBrush(Media.Color.FromArgb(128, 0, 0, 0), Media.Colors.Black,
            new System.Windows.Point(0, 0), end) { MappingMode = Media.BrushMappingMode.Absolute };
        fade.Freeze();
        viewport.OpacityMask = fade;
    }

    internal void Say(string text, bool user = false)
    {
        if (user)
        {
            UserMessageAdded?.Invoke(true);
            AddUserBubble(Text(text));
            return;
        }
        AddMarkdownReply().Update(text, true);
    }

    internal MarkdownReply AddMarkdownReply()
    {
        var reply = new MarkdownReply(change =>
        {
            change();
            Follow();
        }, ScrollBy);
        Add(reply);
        return reply;
    }

    internal HashSet<Control> CurrentRows() => messages.Items.Select(item => item.Control).OfType<Control>().ToHashSet();

    internal IEnumerable<Dictionary<string, object?>> Capture(RequirementAnalysisCard? active, AgentProgressCard? resultRun,
        HashSet<Control>? except = null, Panel? boundaryCard = null)
    {
        foreach (var row in messages.Items.Select(item => item.Control))
        {
            if (row != null && except?.Contains(row) == true) continue;
            var (kind, value) = row switch
            {
                SiteMapCard map => ("siteMap", (object?)map.Snapshot),
                FloorStreamMessage floor => ("floorMessage", floor.Capture()),
                Panel panel when panel == boundaryCard => ("boundary", (object?)null),
                CoordinatorTurn turn => ("coordinator", (object?)turn.Capture(active)),
                RequirementAnalysisCard card => ("requirements", card.Capture(card == active)),
                AgentProgressCard card => (card == resultRun ? "resultRun" : "generation", card.Capture()),
                MarkdownReply reply => ("reply", reply.Capture()),
                PromptSuggestions suggestions when row == messages.Items.LastOrDefault()?.Control => ("suggestions", suggestions.Items),
                StackLayout { Tag: string text } => ("user", text),
                StackLayout { Tag: string[] parts } => ("attachment", parts),
                Label note => ("note", note.Text),
                _ => ("", null)
            };
            if (kind.Length != 0) yield return new() { ["kind"] = kind, ["value"] = value };
        }
    }

    internal void DisposeRows()
    {
        StopWheelScroll();
        released = true;
        var controls = messages.Items.Select(item => item.Control).ToArray();
        // Eto can walk the transcript to update inherited bindings while it detaches the pane.
        messages.Items.Clear();
        foreach (var control in controls)
        {
            if (control is CoordinatorTurn turn) turn.Retire();
            control?.Dispose();
        }
        bubbles.Clear();
    }

    internal void ClearConversation()
    {
        DisposeRows();
        released = false;
        followsLatest = true;
        HasRowsChanged?.Invoke(false);
    }

    internal void SayAttachment(string file, string caption, bool animate = true)
    {
        UserMessageAdded?.Invoke(animate);
        AddUserBubble(AttachmentMessage.Create(file, caption), [file, caption]);
    }

    private void AddUserBubble(Control content, string[]? attachment = null)
    {
        var row = new StackLayout
        {
            Padding = new Padding(32, 0, 0, 0),
            Spacing = 3,
            HorizontalContentAlignment = HorizontalAlignment.Right
        };
        var bubble = ChatChrome.Rounded(content, UserSurface, new Padding(10, 7), 12);
        bubble.Tag = attachment;
        const int indent = 32;
        if (bubble.ControlObject is FrameworkElement surface)
        {
            surface.MaxWidth = BubbleWidth(indent);
            bubbles.Add((surface, indent));
        }
        row.Tag = attachment is null ? (content as Label)?.Text : attachment;
        row.Items.Add(bubble);
        Add(row);
        UserTextAdded?.Invoke(attachment == null ? (content as Label)?.Text ?? "" :
            string.IsNullOrWhiteSpace(attachment[1]) ? attachment[0] : attachment[1]);
    }

    internal void RestoreMessage(string text, bool user)
    {
        if (user)
        {
            UserMessageAdded?.Invoke(false);
            AddUserBubble(Text(text));
        }
        else AddMarkdownReply().Restore(text);
    }

    private double BubbleWidth(int indent) => Math.Clamp(Width > 0 ? Width - indent - 36 : 190, 84, 460);

    internal Panel Card(Control content, bool result = false, AgentProgressCard? owner = null)
    {
        var panel = ChatChrome.Rounded(content, result ? ResultSurface : CardSurface, new Padding(11, 8), 10);
        if (owner is null) Add(panel);
        else { owner.AttachResult(panel); Follow(); }
        return panel;
    }

    internal void RemoveCard(Panel card)
    {
        var item = messages.Items.FirstOrDefault(row => row.Control == card);
        if (item == null) return;
        messages.Items.Remove(item);
        if (messages.Items.Count == 0) HasRowsChanged?.Invoke(false);
    }

    internal void Bottom()
    {
        StopWheelScroll();
        followsLatest = true;
        Follow();
    }
    internal void ResizeTranscriptRow(Action resize)
    {
        if (followsLatest || wheelViewer != null || NativeViewer is not { IsLoaded: true } viewer)
        {
            resize();
            return;
        }
        var anchor = messages.Items.Select(item => item.Control?.ControlObject).OfType<FrameworkElement>()
            .FirstOrDefault(row => row.IsVisible && row.TranslatePoint(new System.Windows.Point(0, row.ActualHeight), viewer).Y > 0);
        var offset = viewer.VerticalOffset;
        var streamRoot = (FrameworkElement)messages.ControlObject;
        var top = anchor?.TranslatePoint(new System.Windows.Point(), streamRoot).Y;
        resize();
        if (anchor == null || top == null) return;
        viewer.UpdateLayout();
        var shift = anchor.TranslatePoint(new System.Windows.Point(), streamRoot).Y - top.Value;
        if (Math.Abs(shift) >= 1) viewer.ScrollToVerticalOffset(offset + shift);
    }

    internal void HoldReadingPosition() => followsLatest = false;
    internal bool FollowsLatest => followsLatest;

    internal void Follow()
    {
        if (released || !followsLatest || followPending || wheelViewer != null) return;
        followPending = true;
        Application.Instance.AsyncInvoke(() =>
        {
            followPending = false;
            if (released || !followsLatest || wheelViewer != null) return;
            if (ControlObject is FrameworkElement surface)
                surface.UpdateLayout();
            if (NativeViewer is { } viewer)
            {
                viewer.ScrollToBottom();
                return;
            }
            var height = Math.Max(0, Math.Max(messages.Height, ScrollSize.Height) - Height);
            ScrollPosition = new Point(0, height);
        });
    }

    private ScrollViewer? NativeViewer => ControlObject is DependencyObject root ? FindViewer(root, 0) : null;

    private static ScrollViewer? FindViewer(DependencyObject node, int depth)
    {
        if (node is ScrollViewer viewer)
            return viewer;
        if (depth >= 5)
            return null;
        for (var index = 0; index < VisualTreeHelper.GetChildrenCount(node); index++)
            if (FindViewer(VisualTreeHelper.GetChild(node, index), depth + 1) is { } found)
                return found;
        return null;
    }

    internal void Add(Control content)
    {
        messages.Items.Add(content);
        if (messages.Items.Count == 1) HasRowsChanged?.Invoke(true);
        Follow();
    }

    internal Action ShowThinking()
    {
        var text = new ThinkingIndicator();
        var row = new StackLayoutItem(text);
        messages.Items.Add(row);
        Follow();
        return () =>
        {
            messages.Items.Remove(row);
            text.Dispose();
        };
    }

    internal static Label Text(string value, bool muted = false) => new()
    {
        Text = value, Wrap = WrapMode.Word, TextColor = muted ? Muted : Ink
    };

    internal void Explain(string message) => Add(Text(message));
}

internal static class ChatLayout
{
    internal static StackLayout Column(int spacing = 6, int padding = 0) => new()
    {
        Orientation = Orientation.Vertical, Spacing = spacing, Padding = new Padding(padding),
        HorizontalContentAlignment = HorizontalAlignment.Stretch
    };

    internal static TableLayout Row(params TableCell[] cells) => new()
    {
        Spacing = new Size(6, 0),
        Rows = { new TableRow(cells) }
    };
}
