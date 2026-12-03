using System.Diagnostics;
using System.Text.Json;
using System.Windows;
using System.Windows.Threading;
using Eto.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

internal sealed class DecisionCardView : Panel
{
    private static readonly Uri Page = new(Path.Combine(
        Path.GetDirectoryName(typeof(DecisionCardView).Assembly.Location)!, "ChatProgress", "decision.html"));

    private readonly WebView2 view = new()
    {
        CreationProperties = new CoreWebView2CreationProperties
        {
            UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OutpatientRhino", "WebView2")
        }
    };
    private readonly DispatcherTimer timeout = new() { Interval = TimeSpan.FromSeconds(10) };
    private readonly Func<JsonElement, Task> receive;
    private readonly Action retry;
    private bool ready, failed, released, hasDecision;
    private string? payload;

    internal DecisionCardView(Func<JsonElement, Task> receive, Action retry)
    {
        this.receive = receive;
        this.retry = retry;
        Height = 44;
        Content = new NativeControlHost(view);
        timeout.Tick += OnTimeout;
        view.Loaded += Initialize;
    }

    internal bool HasKeyboardFocus => view.IsKeyboardFocusWithin;

    internal void Present(JsonElement pending, bool folded, string draft, bool busy, string? message, int reveal)
    {
        hasDecision = pending.ValueKind == JsonValueKind.Object;
        if (hasDecision) Visible = true;
        if (!hasDecision && (!ready || failed)) Visible = false;
        var json = JsonSerializer.Serialize(new
        {
            decision = hasDecision ? (JsonElement?)pending : null, folded, draft, busy, message, reveal
        });
        if (json == payload) return;
        payload = json;
        if (ready && !failed) view.CoreWebView2.PostWebMessageAsJson(json);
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
            core.NavigationCompleted += (_, e) => { if (!e.IsSuccess) ShowFailure(); };
            core.ProcessFailed += (_, e) =>
            {
                if (e.ProcessFailedKind is CoreWebView2ProcessFailedKind.BrowserProcessExited or CoreWebView2ProcessFailedKind.RenderProcessExited)
                    ShowFailure();
            };
            core.WebMessageReceived += OnMessage;
            view.Source = Page;
        }
        catch (Exception error)
        {
            Trace.WriteLine($"Decision card: {error.Message}");
            ShowFailure();
        }
    }

    private async void OnMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (released || failed || !Uri.TryCreate(args.Source, UriKind.Absolute, out var source) || source != Page) return;
        using var json = JsonDocument.Parse(args.WebMessageAsJson);
        var message = json.RootElement;
        switch (message.String("type"))
        {
            case "ready":
                timeout.Stop();
                ready = true;
                if (payload != null) view.CoreWebView2.PostWebMessageAsJson(payload);
                break;
            case "height" when message.Number("height") is { } height && double.IsFinite(height):
                if (hasDecision && height > 10) Height = (int)Math.Clamp(height, 11, 350);
                break;
            case "closed":
                if (!hasDecision) Visible = false;
                break;
            default:
                if (ready && hasDecision) await receive(message);
                break;
        }
    }

    private void OnTimeout(object? sender, EventArgs args) => ShowFailure();

    private void ShowFailure()
    {
        if (released || failed) return;
        timeout.Stop();
        failed = true;
        view.Visibility = Visibility.Collapsed;
        var button = ChatChrome.Button("重新加载", false);
        button.Click += (_, _) => retry();
        Height = 48;
        Content = ChatLayout.Row(new TableCell(ChatTimeline.Text("决策卡加载失败。", muted: true), true), button);
        Visible = hasDecision;
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !released)
        {
            released = true;
            timeout.Stop();
            timeout.Tick -= OnTimeout;
            view.Loaded -= Initialize;
            if (view.CoreWebView2 is { } core) core.WebMessageReceived -= OnMessage;
            view.Dispose();
        }
        base.Dispose(disposing);
    }
}
