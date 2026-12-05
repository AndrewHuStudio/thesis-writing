using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

internal sealed class TopologyGraphWindow : Window
{
    private static readonly Uri Page = new(Path.Combine(
        Path.GetDirectoryName(typeof(TopologyGraphWindow).Assembly.Location)!, "ChatProgress", "topology.html"));
    private readonly string payload;
    private readonly DispatcherTimer timeout = new() { Interval = TimeSpan.FromSeconds(20) };
    private WebView2? view;
    private bool closed, drawn;

    internal TopologyGraphWindow(JsonElement graph)
    {
        Title = "空间拓扑图谱";
        Width = 1180;
        Height = 790;
        MinWidth = 660;
        MinHeight = 420;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        new WindowInteropHelper(this).Owner = Rhino.RhinoApp.MainWindowHandle();
        payload = JsonSerializer.Serialize(new { graph = ProjectGraph(graph) });
        timeout.Tick += OnTimeout;
        Activated += (_, _) => { if (!closed && !drawn && view != null) timeout.Start(); };
        Deactivated += (_, _) => timeout.Stop();
        Loaded += (_, _) => LoadPage();
        Closed += (_, _) =>
        {
            closed = true;
            timeout.Stop();
            timeout.Tick -= OnTimeout;
            ReleaseBrowser();
        };
    }

    internal static Dictionary<string, JsonElement> ProjectGraph(JsonElement graph)
    {
        var fields = new[] { "checksum", "revision", "nodes", "edges", "room_functions", "constraints" };
        var data = fields.Where(key => graph.TryGetProperty(key, out _))
            .ToDictionary(key => key, key => graph.GetProperty(key));
        var pending = graph.Value("pending_spaces");
        var count = pending.ValueKind == JsonValueKind.Array
            ? pending.GetArrayLength()
            : graph.Value("input").Value("brief").Items("rooms")
                .Count(room => room.Value("count").ValueKind == JsonValueKind.Null && room.String("name") != null);
        data["pending_count"] = JsonSerializer.SerializeToElement(count);
        return data;
    }

    private async void LoadPage()
    {
        ReleaseBrowser();
        drawn = false;
        WebView2? loading = null;
        try
        {
            foreach (var asset in new[] { "topology.html", "topology.js", "topology.css" })
                if (!File.Exists(Path.Combine(Path.GetDirectoryName(Page.LocalPath)!, asset)))
                    throw new FileNotFoundException($"缺少本地图谱资源 {asset}");
            loading = new WebView2 { CreationProperties = new CoreWebView2CreationProperties {
                UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "OutpatientRhino", "WebView2") } };
            view = loading;
            Content = loading;
            if (IsActive) timeout.Start();
            await loading.EnsureCoreWebView2Async();
            if (closed || view != loading) return;
            var core = loading.CoreWebView2;
            core.Settings.IsZoomControlEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.NavigationStarting += (_, e) => e.Cancel = !Uri.TryCreate(e.Uri, UriKind.Absolute, out var uri) || uri != Page;
            core.NewWindowRequested += (_, e) => e.Handled = true;
            core.ProcessFailed += (_, e) => { if (view == loading) Failure($"WebView2 进程异常 · {e.ProcessFailedKind}"); };
            core.NavigationCompleted += (_, e) => { if (!e.IsSuccess && view == loading) Failure(e.WebErrorStatus.ToString()); };
            core.WebMessageReceived += OnMessage;
            loading.Source = Page;
        }
        catch (Exception error) { if (!closed && view == loading) Failure(error.Message); }
    }

    private void OnMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (closed || sender is not CoreWebView2 core || view?.CoreWebView2 != core || !Uri.TryCreate(e.Source, UriKind.Absolute, out var uri) || uri != Page) return;
        using var json = JsonDocument.Parse(e.WebMessageAsJson);
        var message = json.RootElement;
        switch (message.String("type"))
        {
            case "ready": core.PostWebMessageAsJson(payload); break;
            case "drawn": drawn = true; timeout.Stop(); break;
            case "error": Failure(message.String("message") ?? "图谱数据异常"); break;
        }
    }

    private void ReleaseBrowser()
    {
        if (view == null) return;
        var previous = view;
        view = null;
        if (previous.CoreWebView2 is { } core) core.WebMessageReceived -= OnMessage;
        Content = null;
        previous.Dispose();
    }

    private void OnTimeout(object? sender, EventArgs args) => Failure("图谱初始化超时");

    private void Failure(string message)
    {
        timeout.Stop();
        if (closed) return;
        var failedView = view;
        Dispatcher.BeginInvoke(() =>
        {
            if (closed || view != failedView) return;
            ReleaseBrowser();
            var panel = new StackPanel { Margin = new Thickness(24) };
            panel.Children.Add(new TextBlock { Text = "无法显示空间图谱 · " + message, TextWrapping = TextWrapping.Wrap });
            var retry = new Button { Content = "重新加载图谱", Margin = new Thickness(0, 12, 0, 0), Width = 130,
                HorizontalAlignment = HorizontalAlignment.Left };
            retry.Click += (_, _) => LoadPage();
            panel.Children.Add(retry);
            Content = panel;
        });
    }
}
