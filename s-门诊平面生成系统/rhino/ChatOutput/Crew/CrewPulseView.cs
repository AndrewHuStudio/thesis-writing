using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using Eto.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

internal sealed class CrewPulseView : Panel
{
    private static readonly Uri Page = new(Path.Combine(
        Path.GetDirectoryName(typeof(CrewPulseView).Assembly.Location)!, "ChatProgress", "crew.html"));
    private readonly WebView2 view = new()
    {
        CreationProperties = new CoreWebView2CreationProperties
        {
            UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OutpatientRhino", "WebView2")
        }
    };
    internal bool Expanded { get; set; }
    internal Action<Action> ResizeRow { get; set; } = change => change();
    internal Action? ReadingDetails { get; set; }
    private readonly Action<double> scroll;
    private readonly CrewPulseState state = new();
    private readonly System.Windows.Threading.DispatcherTimer timeout = new() { Interval = TimeSpan.FromSeconds(8) };
    private bool ready, released, failed;
    private readonly List<JsonObject> handoffs = [];
    private string? failureDetail;

    internal CrewPulseView(Action<double> scroll)
    {
        this.scroll = scroll;
        Visible = false;
        Height = 36;
        TranscriptClip.Attach(view);
        view.Loaded += Initialize;
        view.IsVisibleChanged += (_, _) => PublishVisibility();
        timeout.Tick += (_, _) => ShowFailure("等待网页就绪超时");
    }

    internal void Coordinating()
    {
        state.Coordinating();
        if (Visible) Publish();
    }

    internal bool Observe(JsonObject transfer, bool animate = true)
    {
        if (!state.Observe(transfer)) return false;
        if (animate && state.LastHandoff is { } handoff) handoffs.Add(handoff);
        Content ??= new NativeControlHost(view);
        Visible = true;
        Publish();
        return true;
    }

    internal bool Matches(string worker, string id, string? parent = null, string? version = null) =>
        state.Matches(worker, id, parent, version);

    internal bool ObserveTool(JsonObject item)
    {
        if (!state.ObserveTool(item)) return false;
        if (Visible) Publish();
        return true;
    }

    internal bool Advance(string worker, string id, string phase, string? version)
    {
        if (!state.Advance(worker, id, phase, version)) return false;
        Publish();
        return true;
    }

    internal void EndActiveWork(string status, string? agent, string? invocation)
    {
        state.EndActiveWork(status, agent, invocation);
        if (Visible) Publish();
    }

    internal void Settle(string status)
    {
        Expanded = false;
        state.Settle(status);
        if (Visible) Publish();
    }

    private void Publish()
    {
        if (ready && !failed)
        {
            view.CoreWebView2.PostWebMessageAsJson(state.Serialize(handoffs, Expanded));
            handoffs.Clear();
        }
        if (failed) Content = ChatTimeline.Text(state.Summary, muted: true);
    }

    private void PublishVisibility()
    {
        if (ready && !released && !failed)
            view.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(new { visible = view.IsVisible }));
    }

    private async void Initialize(object sender, RoutedEventArgs args)
    {
        view.Loaded -= Initialize;
        timeout.Start();
        try
        {
            await view.EnsureCoreWebView2Async();
            if (released || failed) return;
            var core = view.CoreWebView2;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.IsZoomControlEnabled = false;
            core.Settings.AreDefaultScriptDialogsEnabled = false;
            core.NavigationStarting += (_, e) => e.Cancel = !Uri.TryCreate(e.Uri, UriKind.Absolute, out var uri) || uri != Page;
            core.NewWindowRequested += (_, e) => e.Handled = true;
            core.NavigationCompleted += (_, e) => { if (!e.IsSuccess) ShowFailure(e.WebErrorStatus.ToString()); };
            core.GetDevToolsProtocolEventReceiver("Runtime.exceptionThrown").DevToolsProtocolEventReceived += (_, e) =>
                failureDetail = e.ParameterObjectAsJson;
            await core.CallDevToolsProtocolMethodAsync("Runtime.enable", "{}");
            core.ProcessFailed += (_, e) =>
            {
                if (e.ProcessFailedKind is CoreWebView2ProcessFailedKind.BrowserProcessExited or CoreWebView2ProcessFailedKind.RenderProcessExited)
                    ShowFailure(e.ProcessFailedKind.ToString());
            };
            core.WebMessageReceived += OnMessage;
            view.Source = Page;
        }
        catch (Exception error)
        {
            Trace.WriteLine($"Crew: {error.Message}");
            ShowFailure(error.Message);
        }
    }

    private void OnMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (released || failed || !Uri.TryCreate(args.Source, UriKind.Absolute, out var source) || source != Page) return;
        try
        {
            using var json = JsonDocument.Parse(args.WebMessageAsJson);
            var message = json.RootElement;
            switch (message.String("type"))
            {
                case "ready":
                    ready = true;
                    timeout.Stop();
                    PublishVisibility();
                    if (Visible) Publish();
                    break;
                case "height" when message.Number("height") is { } height && double.IsFinite(height):
                    var size = (int)Math.Clamp(height, 1, int.MaxValue);
                    if (Height != size) ResizeRow(() => Height = size);
                    break;
                case "reading":
                    ReadingDetails?.Invoke();
                    break;
                case "details":
                    Expanded = message.Value("expanded").ValueKind == JsonValueKind.True;
                    ReadingDetails?.Invoke();
                    break;
                case "scroll" when message.Number("delta") is { } delta && double.IsFinite(delta):
                    scroll(Math.Clamp(delta, -1200, 1200));
                    break;
            }
        }
        catch (JsonException error) { Trace.WriteLine($"Crew message: {error.Message}"); }
    }

    private void ShowFailure(string reason)
    {
        if (released || failed) return;
        failed = true;
        failureDetail = $"{reason} · {failureDetail}";
        Trace.WriteLine($"Crew unavailable: {failureDetail}");
        timeout.Stop();
        Height = 36;
        Content = ChatTimeline.Text($"{state.Summary} · 协作动画未加载", muted: true);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !released)
        {
            released = true;
            timeout.Stop();
            view.Loaded -= Initialize;
            if (view.CoreWebView2 is { } core) core.WebMessageReceived -= OnMessage;
            view.Dispose();
        }
        base.Dispose(disposing);
    }
}
