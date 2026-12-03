using System.Diagnostics;
using System.Globalization;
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
        Height = 24, Visibility = Visibility.Hidden,
        CreationProperties = new CoreWebView2CreationProperties
        {
            UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OutpatientRhino", "WebView2")
        }
    };
    private readonly Action<Action> resize;
    private readonly Action<double> scroll;
    private readonly ReplyPlayback playback;
    private string text = "";
    internal string TranscriptText => text;
    private JsonElement? cases;
    private bool complete, ready, plainOnly, disposed, fullyPresented;
    private int frameId;
    private Action? afterPresented;

    internal MarkdownReply(Action<Action> resize, Action<double> scroll)
    {
        this.resize = resize;
        this.scroll = scroll;
        playback = new ReplyPlayback(DisplayPrefix);
        TranscriptClip.Attach(view);
        var body = new Grid { MinHeight = 24, ClipToBounds = true, Children = { fallback, view } };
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
        if (disposed || (text == value && complete == done)) return;
        text = value;
        complete = done;
        fullyPresented = false;
        playback.Update(text, complete);
        if (done && playback.VisibleText == text) DisplayPrefix(text);
    }

    internal void AfterPresented(Action callback)
    {
        if (disposed) return;
        if (fullyPresented) callback();
        else afterPresented += callback;
    }

    private void CompletePresentation()
    {
        if (!complete || playback.VisibleText != text || fullyPresented) return;
        fullyPresented = true;
        var response = afterPresented;
        afterPresented = null;
        response?.Invoke();
    }

    internal void Finish() => Update(text, true);

    internal void SetCases(JsonElement value)
    {
        if (value is { ValueKind: JsonValueKind.Array } && value.GetArrayLength() > 0) cases = value.Clone();
    }

    internal object Capture() => cases is { } cards
        ? new Dictionary<string, object?> { ["text"] = text, ["cases"] = cards }
        : text;

    internal void Restore(string value)
    {
        text = value;
        complete = true;
        playback.Restore(value);
    }

    // Eto's transcript measures its child panel. Resizing only the nested HWND
    // leaves the ScrollViewer with the original one-line extent.
    private void SetReplyHeight(double measuredHeight) =>
        Height = Math.Max(24, (int)Math.Ceiling(measuredHeight));

    private void DisplayPrefix(string prefix)
    {
        var done = complete && prefix == text;
        if (fallback.Visibility == Visibility.Visible) resize(() => fallback.Text = PlainText(prefix, done));
        if (ready)
        {
            try
            {
                view.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(
                    new { text = prefix, done, cases = done ? cases : null, id = ++frameId }));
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

    private string PlainText(string prefix, bool done)
    {
        if (!done || cases is not { } cards) return prefix;
        return prefix + "\n\n参考案例\n" + string.Join("\n", cards.EnumerateArray()
            .Select(item => $"{item.String("name")} · {item.String("highlight")} {item.String("url")}"));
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
            fallback.Text = PlainText(playback.VisibleText, complete && playback.VisibleText == text);
            Height = -1;
        });
        playback.Update(text, complete);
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
                    if (playback.VisibleText.Length != 0) DisplayPrefix(playback.VisibleText);
                    playback.Update(text, complete);
                }
                else if (value == "shown" && ready)
                {
                    startupTimeout.Stop();
                    fallback.Visibility = Visibility.Collapsed;
                    view.Visibility = Visibility.Visible;
                    playback.Presented();
                }
                else if (value == $"settled:{frameId}")
                    CompletePresentation();
                else if (value.StartsWith("height:") && int.TryParse(value.AsSpan(7), out var height) && height > 4)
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
        view.Dispose();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) ReleaseBrowser();
        base.Dispose(disposing);
    }
}
