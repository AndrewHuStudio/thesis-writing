using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Windows.Threading;

namespace OutpatientRhino;

// Send a short run of graphemes per frame; the WebView staggers the ink within that run.
internal sealed class ReplyPlayback : IDisposable
{
    private const int FrameIntervalMs = 32;
    private readonly Action<string> display;
    private readonly DispatcherTimer timer = new();
    private long lastFrame;
    private string target = "";
    private StringBuilder? pendingText;
    private bool finished, waitingForDisplay, disposed;
    internal string VisibleText { get; private set; } = "";

    internal ReplyPlayback(Action<string> display)
    {
        this.display = display;
        timer.Tick += Advance;
    }

    internal void Update(string value, bool done)
    {
        target = value;
        pendingText = null;
        finished = done;
        Schedule();
    }

    internal void Append(StringBuilder value)
    {
        pendingText = value;
        finished = false;
        Schedule();
    }

    internal void Presented()
    {
        waitingForDisplay = false;
        Schedule();
    }

    internal void Restore(string value)
    {
        timer.Stop();
        pendingText = null;
        VisibleText = target = value;
        finished = true;
        waitingForDisplay = false;
        display(value);
    }

    private void Schedule()
    {
        if (disposed || waitingForDisplay || timer.IsEnabled || pendingText == null && VisibleText == target) return;
        // Painting and the frame interval overlap. A busy renderer never incurs a second full wait.
        var elapsed = lastFrame == 0 ? FrameIntervalMs : Stopwatch.GetElapsedTime(lastFrame).TotalMilliseconds;
        timer.Interval = TimeSpan.FromMilliseconds(Math.Max(1, FrameIntervalMs - elapsed));
        timer.Start();
    }

    private void Advance(object? sender, EventArgs args)
    {
        timer.Stop();
        if (pendingText != null)
        {
            target = pendingText.ToString();
            pendingText = null;
        }
        if (VisibleText == target) return;
        var end = VisibleText.Length;
        if (!target.StartsWith(VisibleText, StringComparison.Ordinal))
        {
            // An authoritative final answer can correct a streamed prefix.
            end = 0;
            while (end < Math.Min(target.Length, VisibleText.Length))
            {
                var length = StringInfo.GetNextTextElementLength(target.AsSpan(end));
                if (!VisibleText.AsSpan(end).StartsWith(target.AsSpan(end, length), StringComparison.Ordinal)) break;
                end += length;
            }
        }
        var pending = target.Length - end;
        var glyphsPerSecond = Math.Min(220, 60 + pending * .38);
        var elapsedMs = Math.Min(50, Stopwatch.GetElapsedTime(lastFrame).TotalMilliseconds);
        var budget = lastFrame == 0 ? 1 : Math.Clamp((int)Math.Round(glyphsPerSecond * elapsedMs / 1000), 1, 8);
        for (var count = 0; count < budget && end < target.Length; count++)
        {
            var next = end + StringInfo.GetNextTextElementLength(target.AsSpan(end));
            // The next chunk can extend the trailing grapheme (e.g. a joined emoji).
            if (next == target.Length && !finished) break;
            end = next;
        }
        var prefix = target[..end];
        if (prefix == VisibleText) return;
        VisibleText = prefix;
        lastFrame = Stopwatch.GetTimestamp();
        waitingForDisplay = true;
        display(prefix);
    }

    public void Dispose()
    {
        disposed = true;
        timer.Stop();
        timer.Tick -= Advance;
    }
}
