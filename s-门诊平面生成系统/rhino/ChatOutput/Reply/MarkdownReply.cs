using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

internal sealed class MarkdownReply : Eto.Forms.Panel
{
    private static readonly Uri Page = new(Path.Combine(Path.GetDirectoryName(typeof(MarkdownReply).Assembly.Location)!,
        "ChatProgress", "reply.html"));
    private readonly TextBlock fallback = new() { TextWrapping = TextWrapping.Wrap, FontSize = 14 };
    private readonly System.Windows.Threading.DispatcherTimer startupTimeout = new() { Interval = TimeSpan.FromSeconds(4) };
    private readonly WebView2 view = new()
    {
        Height = 24, Visibility = Visibility.Hidden, DefaultBackgroundColor = System.Drawing.Color.Transparent,
        CreationProperties = new CoreWebView2CreationProperties
        {
            UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OutpatientRhino", "WebView2")
        }
    };
    private readonly Action<Action> resize;
    private readonly Action<double> scroll;
    private readonly Grid body;
    private readonly ReplyPlayback playback;
    private string text = "";
    private StringBuilder? streamed;
    private string? author;
    private string sentPrefix = "";
    internal string TranscriptText => streamed?.ToString() ?? text;
    private JsonElement? cases;
    private CasePresentation[]? casePresentation;
    private string? caseNotice;
    private bool complete, ready, plainOnly, disposed, fullyPresented;
    private int frameId;
    private Action? afterPresented;

    internal MarkdownReply(Action<Action> resize, Action<double> scroll)
    {
        this.resize = resize;
        this.scroll = scroll;
        playback = new ReplyPlayback(DisplayPrefix);
        TranscriptClip.Attach(view);
        body = new Grid { MinHeight = 24, ClipToBounds = true, Background = ChatChrome.TranscriptGround,
            Children = { fallback, view } };
        body.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        body.RowDefinitions.Add(new RowDefinition());
        Grid.SetRow(fallback, 1);
        Grid.SetRow(view, 1);
        Content = new Eto.Forms.NativeControlHost(body);
        fallback.SizeChanged += (_, args) =>
        {
            if (fallback.IsVisible && !disposed)
                SetReplyHeight(args.NewSize.Height);
        };
        startupTimeout.Tick += StartupTimedOut;
        view.Loaded += Initialize;
    }

    internal void Update(string value, bool done)
    {
        if (disposed || (streamed == null && text == value && complete == done)) return;
        streamed = null;
        text = value;
        complete = done;
        fullyPresented = false;
        playback.Update(text, complete);
        if (done && playback.VisibleText == text) DisplayPrefix(text);
    }

    internal void Append(string chunk)
    {
        if (disposed || chunk.Length == 0) return;
        streamed ??= new StringBuilder(text);
        streamed.Append(chunk);
        complete = fullyPresented = false;
        playback.Append(streamed);
    }

    internal void AfterPresented(Action callback)
    {
        if (disposed) return;
        if (fullyPresented) callback();
        else
        {
            afterPresented += callback;
            if (!plainOnly && !startupTimeout.IsEnabled) startupTimeout.Start();
        }
    }

    private void CompletePresentation()
    {
        if (!complete || playback.VisibleText != text || fullyPresented) return;
        fullyPresented = true;
        startupTimeout.Stop();
        var response = afterPresented;
        afterPresented = null;
        response?.Invoke();
    }

    internal void Finish() => Update(TranscriptText, true);

    internal void SetCases(JsonElement value)
    {
        SetCaseEvidence(value, null);
    }

    internal void SetCaseEvidence(JsonElement options, string? notice, bool present = true)
    {
        JsonElement? next = options.ValueKind == JsonValueKind.Array && options.GetArrayLength() > 0 ? options : null;
        if (caseNotice == notice && (next is null && cases is null ||
            next is { } incoming && cases is { } prior && JsonElement.DeepEquals(incoming, prior))) return;
        cases = next?.Clone();
        casePresentation = cases?.EnumerateArray().DistinctBy(row => row.String("evidence_id") ?? row.String("url") ?? row.String("name")).Select(CasePresentation.From).ToArray();
        caseNotice = notice;
        if (present) DisplayPrefix(playback.VisibleText);
    }

    internal object Capture() => cases != null || caseNotice != null || author != null
        ? new Dictionary<string, object?> { ["text"] = TranscriptText, ["cases"] = cases, ["caseNotice"] = caseNotice,
            ["author"] = author }
        : TranscriptText;

    internal void SetAuthor(string agent)
    {
        if (author != null || disposed) return;
        author = agent;
        resize(() =>
        {
            body.Children.Insert(0, AgentMark.Heading(agent));
            if (Height > 0) Height += AgentMark.HeadingHeight;
        });
    }

    internal void Restore(string value, string? agent = null)
    {
        const string oldLeadHeading = "**Lead**\n\n";
        if (agent == null && value.StartsWith(oldLeadHeading, StringComparison.Ordinal))
        {
            agent = "mediplan";
            value = value[oldLeadHeading.Length..];
        }
        if (agent != null) SetAuthor(agent);
        text = value;
        streamed = null;
        complete = true;
        if (!view.IsLoaded && !ready && body.Children.Contains(view))
        {
            // Keep historical text readable while its off-screen browser stays detached.
            body.Children.Remove(view);
            body.LayoutUpdated += QueueHistoryBrowser;
        }
        playback.Restore(value);
    }

    private bool historyCheckPending;

    private void QueueHistoryBrowser(object? sender, EventArgs args)
    {
        if (historyCheckPending || disposed || !body.IsVisible) return;
        historyCheckPending = true;
        body.Dispatcher.InvokeAsync(() =>
        {
            historyCheckPending = false;
            if (disposed || !body.IsLoaded || !body.IsVisible) return;
            var viewport = TranscriptClip.FindViewport(body);
            if (viewport != null)
            {
                var top = body.TranslatePoint(new Point(), viewport).Y;
                if (viewport.ActualHeight <= 0 || top >= viewport.ActualHeight || top + body.ActualHeight <= 0) return;
            }
            body.LayoutUpdated -= QueueHistoryBrowser;
            body.Children.Add(view);
        }, System.Windows.Threading.DispatcherPriority.Background);
    }

    // Eto's transcript measures its child panel. Resizing only the nested HWND
    // leaves the ScrollViewer with the original one-line extent.
    private void SetReplyHeight(double measuredHeight)
    {
        var height = Math.Max(24, (int)Math.Ceiling(measuredHeight)) + (author == null ? 0 : AgentMark.HeadingHeight);
        if (Height != height) Height = height;
    }

    private void DisplayPrefix(string prefix)
    {
        var done = complete && prefix == text;
        var showCases = prefix.Length != 0 || done;
        if (fallback.Visibility == Visibility.Visible) resize(() => fallback.Text = PlainText(prefix));
        if (ready)
        {
            try
            {
                var extends = prefix.StartsWith(sentPrefix, StringComparison.Ordinal);
                view.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(new
                {
                    text = extends ? null : prefix,
                    append = extends ? prefix[sentPrefix.Length..] : null,
                    done, cases = showCases ? casePresentation : null, caseNotice = showCases ? caseNotice : null, id = ++frameId
                }));
                sentPrefix = prefix;
            }
            catch (Exception error) when (error is InvalidOperationException or System.Runtime.InteropServices.COMException)
            {
                Trace.WriteLine($"Markdown frame: {error.Message}");
                UsePlainText();
            }
        }
        else
        {
            playback.Presented();
            if (plainOnly) CompletePresentation();
        }
    }

    private string PlainText(string prefix)
    {
        if (prefix.Length == 0 && (!complete || text.Length != 0)) return "";
        var parts = new[] { casePresentation == null ? null :
            "参考案例\n" + string.Join("\n", casePresentation.Select(item => $"{item.name} · {item.summary} {item.url}".TrimEnd())),
            caseNotice, prefix };
        return string.Join("\n\n", parts.Where(part => !string.IsNullOrWhiteSpace(part)));
    }

    private void StartupTimedOut(object? sender, EventArgs args) => UsePlainText();

    private void UsePlainText()
    {
        startupTimeout.Stop();
        if (disposed || plainOnly) return;
        plainOnly = true;
        ready = false;
        view.Visibility = Visibility.Collapsed;
        resize(() =>
        {
            fallback.Visibility = Visibility.Visible;
            fallback.Text = PlainText(playback.VisibleText);
            Height = -1;
        });
        playback.Presented();
        CompletePresentation();
    }

    private async void Initialize(object sender, RoutedEventArgs args)
    {
        view.Loaded -= Initialize;
        startupTimeout.Start();
        try
        {
            await view.EnsureCoreWebView2Async();
            if (disposed || plainOnly) return;
            var core = view.CoreWebView2;
            core.NavigationCompleted += (_, e) => { if (!e.IsSuccess) UsePlainText(); };
            core.ProcessFailed += (_, e) =>
            {
                if (e.ProcessFailedKind is Microsoft.Web.WebView2.Core.CoreWebView2ProcessFailedKind.BrowserProcessExited
                    or Microsoft.Web.WebView2.Core.CoreWebView2ProcessFailedKind.RenderProcessExited)
                    UsePlainText();
            };
            core.Settings.IsZoomControlEnabled = false;
            core.Settings.AreDefaultScriptDialogsEnabled = false;
            core.NavigationStarting += (_, e) => e.Cancel = !Uri.TryCreate(e.Uri, UriKind.Absolute, out var uri) || uri != Page;
            core.NewWindowRequested += (_, e) =>
            {
                e.Handled = true;
                if (!e.IsUserInitiated || !Uri.TryCreate(e.Uri, UriKind.Absolute, out var uri) ||
                    uri.Scheme is not ("http" or "https")) return;
                try { Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true }); }
                catch (System.ComponentModel.Win32Exception error) { Trace.WriteLine(error.Message); }
            };
            core.WebMessageReceived += (_, e) =>
            {
                if (disposed || plainOnly || new Uri(e.Source) != Page) return;
                var value = e.TryGetWebMessageAsString();
                if (value == "ready")
                {
                    if (ready) return;
                    ready = true;
                    view.Visibility = Visibility.Visible;
                    if (playback.VisibleText.Length != 0 || cases != null || caseNotice != null || complete) DisplayPrefix(playback.VisibleText);
                    playback.Presented();
                }
                else if (value == "shown" && ready)
                {
                    startupTimeout.Stop();
                    if (afterPresented != null && !fullyPresented) startupTimeout.Start();
                    fallback.Visibility = Visibility.Collapsed;
                    view.Visibility = Visibility.Visible;
                    playback.Presented();
                }
                else if (value == $"settled:{frameId}")
                    CompletePresentation();
                else if (value.StartsWith("height:") && int.TryParse(value.AsSpan(7), out var height) &&
                    height > 4 && view.Height != Math.Max(24, height))
                    resize(() =>
                    {
                        view.Height = Math.Max(24, height);
                        SetReplyHeight(height);
                    });
                else if (value.StartsWith("scroll:") && double.TryParse(value.AsSpan(7), CultureInfo.InvariantCulture, out var dy) && double.IsFinite(dy))
                    scroll(dy);
            };
            view.Source = Page;
        }
        catch (Exception error)
        {
            Trace.WriteLine($"Markdown reply: {error.Message}");
            UsePlainText();
        }
    }

    internal void ReleaseBrowser()
    {
        if (disposed) return;
        disposed = true;
        afterPresented = null;
        playback.Dispose();
        startupTimeout.Stop();
        startupTimeout.Tick -= StartupTimedOut;
        view.Loaded -= Initialize;
        body.LayoutUpdated -= QueueHistoryBrowser;
        view.Dispose();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) ReleaseBrowser();
        base.Dispose(disposing);
    }
}
