using System.Diagnostics;
using System.Windows.Threading;
using Eto.Forms;
using Wpf = System.Windows;

namespace OutpatientRhino;

internal sealed class BriefUpload : Panel
{
    internal static readonly string[] Extensions = [".docx", ".pdf", ".pptx", ".xlsx", ".txt"];
    private readonly Label error = ChatTimeline.Text("", muted: true);
    private readonly BriefAttachmentCard attachment;
    private readonly Wpf.FrameworkElement viewport;
    private CancellationTokenSource? previewLoad;
    private readonly DispatcherTimer resizeTimer = new(DispatcherPriority.Render)
    {
        Interval = TimeSpan.FromMilliseconds(16)
    };
    private readonly Stopwatch resizeTime = new();
    private double startHeight, targetHeight;

    internal event Action? ChooseRequested;
    internal event Action? SelectionChanged;
    internal string? SelectedPath { get; private set; }

    internal BriefUpload()
    {
        attachment = new BriefAttachmentCard(() => ChooseRequested?.Invoke(), Clear);
        error.Visible = false;
        var column = ChatLayout.Column(0);
        column.Items.Add(attachment);
        column.Items.Add(error);
        Content = column;
        viewport = (Wpf.FrameworkElement)ControlObject;
        viewport.ClipToBounds = true;
        resizeTimer.Tick += (_, _) => UpdateHeight();
        Visible = false;
    }

    internal void SetFile(string path)
    {
        if (!Extensions.Contains(Path.GetExtension(path), StringComparer.OrdinalIgnoreCase) || !File.Exists(path))
        {
            error.Text = "请选择一份可读取的 DOCX、PDF、PPTX、XLSX 或 TXT 文件。";
            error.Visible = true;
            if (SelectedPath is null)
            {
                resizeTimer.Stop();
                viewport.MaxHeight = double.PositiveInfinity;
                attachment.Visible = false;
                viewport.IsHitTestVisible = Visible = true;
            }
            return;
        }

        var first = SelectedPath is null;
        SelectedPath = path;
        error.Visible = false;
        attachment.ShowFile(path);
        if (first) Resize(open: true);
        SelectionChanged?.Invoke();
        _ = LoadPreviewAsync(path);
    }

    internal void Clear()
    {
        CancelPreview();
        SelectedPath = null;
        Resize(open: false);
        SelectionChanged?.Invoke();
    }

    private void Resize(bool open)
    {
        resizeTimer.Stop();
        startHeight = Visible ? viewport.ActualHeight : 0;
        targetHeight = open ? BriefAttachmentCard.CardHeight + BriefAttachmentCard.TopSpacing : 0;
        viewport.IsHitTestVisible = open;
        if (open) Visible = true;
        if (!Wpf.SystemParameters.ClientAreaAnimation || Math.Abs(targetHeight - startHeight) < 1)
        {
            FinishResize();
            return;
        }
        viewport.MaxHeight = startHeight;
        resizeTime.Restart();
        resizeTimer.Start();
    }

    private void UpdateHeight()
    {
        var progress = resizeTime.Elapsed.TotalMilliseconds / 210;
        if (progress >= 1)
        {
            FinishResize();
            return;
        }
        var eased = 1 - Math.Pow(1 - progress, 3);
        viewport.MaxHeight = startHeight + (targetHeight - startHeight) * eased;
    }

    private void FinishResize()
    {
        resizeTimer.Stop();
        if (targetHeight == 0) attachment.Visible = error.Visible = Visible = false;
        viewport.MaxHeight = double.PositiveInfinity;
    }

    private async Task LoadPreviewAsync(string path)
    {
        CancelPreview();
        using var request = new CancellationTokenSource(TimeSpan.FromSeconds(8));
        previewLoad = request;
        try
        {
            var root = BackendClient.FindRoot();
            if (root is null) return;
            var result = await Task.Run(() => new BackendClient().InvokeAsync("preview_attachment", new { path }, false,
                _ => { }, request.Token, root), request.Token);
            if (!IsDisposed && previewLoad == request) attachment.ShowPreview(result);
        }
        catch (Exception error) when (error is OperationCanceledException or InvalidOperationException or IOException
            or System.ComponentModel.Win32Exception or System.Text.Json.JsonException or FormatException or NotSupportedException)
        {
            if (!IsDisposed && previewLoad == request) attachment.PreviewUnavailable();
        }
        finally
        {
            if (previewLoad == request) previewLoad = null;
        }
    }

    private void CancelPreview()
    {
        var previous = previewLoad;
        previewLoad = null;
        previous?.Cancel();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            resizeTimer.Stop();
            CancelPreview();
        }
        base.Dispose(disposing);
    }
}
