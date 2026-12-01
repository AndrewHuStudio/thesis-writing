using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Threading;
using System.Reflection;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel : Rhino.UI.IPanel
{
    private WindowCaption? caption;
    private bool floatToPin;
    private bool watchingPin;
    private nint pinnedByPanel;
    private HwndSource? pinnedSource;
    private bool wasTopmost;
    private DispatcherOperation? captionRefresh;
    private bool releasePinOnRefresh;
    private readonly DispatcherTimer pinVisibility = new()
    {
        Interval = TimeSpan.FromMilliseconds(150)
    };
    private FrameworkElement PinElement => (FrameworkElement)ControlObject;

    private nint CurrentPinHost()
    {
        if (PresentationSource.FromVisual(PinElement) is not HwndSource source)
            return 0;
        // The WPF control can live in a child HWND inside Rhino's native container.
        return GetAncestor(source.Handle, 2 /* GA_ROOT, excluding the owner */);
    }

    private void TogglePin()
    {
        var host = CurrentPinHost();
        if (host == 0)
            throw new InvalidOperationException("未找到当前面板窗口。");
        if (pinnedByPanel != 0)
            ReleasePin();
        else if (host == RhinoApp.MainWindowHandle())
        {
            FloatForPin();
            return;
        }
        else
        {
            PinFloatingHost(host);
        }
        ScheduleRefresh();
    }

    private void FloatForPin()
    {
        if (HasActiveRequest)
            throw new InvalidOperationException("当前任务结束后即可将停靠面板移到浮动窗口。");
        var data = CaptureLiveSession();
        var id = typeof(OutpatientPanel).GUID;
        var doc = RhinoDoc.ActiveDoc;
        // A live-reloaded view is nested in the panel registered by the startup RHP.
        var shell = Parent as Eto.Forms.Panel;
        var live = shell?.GetType().GUID == id && ReferenceEquals(shell.Content, this);
        if (live) shell!.Content = null;
        try
        {
            // With an already-visible tab FloatPanel(Show) can be a no-op. Opening
            // in a fresh container moves only this tab and keeps the Rhino model docked.
            var destination = Rhino.UI.Panels.OpenPanel(Guid.NewGuid(), id, true);
            if (destination == Guid.Empty)
                throw new InvalidOperationException("Rhino 未能创建浮动面板。");
            var panels = Rhino.UI.Panels.GetPanels(id, doc).OfType<Eto.Forms.Panel>().ToArray();
            var target = panels.FirstOrDefault(p => !ReferenceEquals(p, live ? shell : this)
                && ((FrameworkElement)p.ControlObject).IsVisible) ?? panels.LastOrDefault();
            if (target == null) throw new InvalidOperationException("未找到浮动面板。");
            OutpatientPanel view;
            if (live)
            {
                if (!ReferenceEquals(target, shell)) SuspendLiveShell(target);
                target.Content = this;
                view = this;
            }
            else
            {
                view = (OutpatientPanel)target;
                if (!ReferenceEquals(view, this)) view.RestoreConversationSnapshot(data);
            }
            view.floatToPin = true;
            view.ScheduleRefresh();
        }
        catch
        {
            if (live && Parent == null && !shell!.IsDisposed) shell.Content = this;
            throw;
        }
    }

    private void PinFloatingHost(nint host)
    {
        var source = HwndSource.FromHwnd(host);
        if (source?.RootVisual is not System.Windows.Window { IsLoaded: true }) return;
        wasTopmost = IsTopmost(host);
        if (!SetTopmost(host, true))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        floatToPin = false;
        pinnedByPanel = host;
        pinnedSource = source;
        pinVisibility.Start();
    }

    private void WatchPinHost()
    {
        ConnectBoundaryFrame();
        watchingPin = true;
        pinVisibility.Tick += KeepPinnedWindowVisible;
        PinElement.IsVisibleChanged += PinVisibilityChanged;
        PinElement.Loaded += PinLoaded;
        PinElement.Unloaded += PinLoaded;
        PresentationSource.AddSourceChangedHandler(PinElement, PinSourceChanged);
        RhinoApp.Closing += RhinoClosing;
        ScheduleRefresh();
    }

    private void StopWatchingPinHost()
    {
        if (!watchingPin) return;
        DisconnectBoundaryFrame();
        watchingPin = false;
        captionRefresh?.Abort();
        captionRefresh = null;
        pinVisibility.Tick -= KeepPinnedWindowVisible;
        RemoveCaption();
        PinElement.IsVisibleChanged -= PinVisibilityChanged;
        PinElement.Loaded -= PinLoaded;
        PinElement.Unloaded -= PinLoaded;
        PresentationSource.RemoveSourceChangedHandler(PinElement, PinSourceChanged);
        RhinoApp.Closing -= RhinoClosing;
        ReleasePin();
    }

    private void ReleasePin()
    {
        var host = pinnedByPanel;
        var source = pinnedSource;
        pinnedByPanel = 0;
        pinnedSource = null;
        pinVisibility.Stop();
        if (host != 0 && !wasTopmost && ReferenceEquals(HwndSource.FromHwnd(host), source) && IsTopmost(host))
            SetTopmost(host, false);
    }

    private static void SuspendLiveShell(Eto.Forms.Panel shell)
    {
        shell.GetType().GetMethod("StopWatchingPinHost", BindingFlags.Instance | BindingFlags.NonPublic)?.Invoke(shell, null);
        (LiveStateValues.Read(shell, "refreshTimer") as UITimer)?.Stop();
    }

    private static bool OtherAppHasFocus()
    {
        var foreground = GetForegroundWindow();
        if (foreground == 0)
            return false;
        GetWindowThreadProcessId(foreground, out var pid);
        return pid != (uint)Environment.ProcessId;
    }

    private void KeepPinnedWindowVisible(object? sender, EventArgs args)
    {
        var host = pinnedByPanel;
        if (host == 0 || !OtherAppHasFocus() || GetCapture() != IntPtr.Zero)
            return;
        if (CurrentPinHost() != host || !ReferenceEquals(HwndSource.FromHwnd(host), pinnedSource))
        {
            ReleasePin();
            return;
        }
        if (pinnedSource?.RootVisual is not System.Windows.Window { IsLoaded: true } window ||
            IsWindowVisible(host) && IsTopmost(host))
            return;
        // Rhino hides floating containers when it deactivates. Restore only this
        // pinned container and leave keyboard focus with the foreground application.
        if (!window.IsVisible)
        {
            var activate = window.ShowActivated;
            window.ShowActivated = false;
            try { window.Show(); }
            finally { window.ShowActivated = activate; }
        }
        if (pinnedByPanel == host && CurrentPinHost() == host)
            SetWindowPos(host, -1, 0, 0, 0, 0, 0x53); // SHOWWINDOW | NOSIZE | NOMOVE | NOACTIVATE
    }

    private void PinSourceChanged(object sender, SourceChangedEventArgs args) => ScheduleRefresh();
    private void PinLoaded(object sender, RoutedEventArgs args) => ScheduleRefresh();
    private void PinVisibilityChanged(object sender, DependencyPropertyChangedEventArgs args) => ScheduleRefresh();

    private void ScheduleRefresh()
    {
        if (!watchingPin || captionRefresh != null) return;
        // Docking updates the native host and the WPF tree in the same operation.
        captionRefresh = PinElement.Dispatcher.InvokeAsync(() =>
        {
            captionRefresh = null;
            if (watchingPin) Safely(RefreshPin);
        }, DispatcherPriority.ContextIdle);
    }

    private void RemoveCaption()
    {
        var previous = caption;
        caption = null;
        previous?.Remove();
    }
    private void RhinoClosing(object? sender, EventArgs args) => ReleasePin();

    void Rhino.UI.IPanel.PanelShown(uint serial, Rhino.UI.ShowPanelReason reason)
    {
        if (watchingPin) EnsureBoundaryFrame();
        ScheduleRefresh();
    }
    void Rhino.UI.IPanel.PanelHidden(uint serial, Rhino.UI.ShowPanelReason reason)
    {
        if (reason == Rhino.UI.ShowPanelReason.Hide && !OtherAppHasFocus())
        {
            releasePinOnRefresh = true;
            ScheduleRefresh();
        }
    }
    void Rhino.UI.IPanel.PanelClosing(uint serial, bool documentClosing)
    {
        CloseBoundaryFrame();
        releasePinOnRefresh = true;
        ScheduleRefresh();
    }

    private void RefreshPin()
    {
        var host = CurrentPinHost();
        if (releasePinOnRefresh || pinnedByPanel != 0 && pinnedByPanel != host)
        {
            releasePinOnRefresh = false;
            ReleasePin();
        }
        if (host == 0 || !PinElement.IsLoaded || !PinElement.IsVisible) { RemoveCaption(); return; }
        var floating = host != RhinoApp.MainWindowHandle();
        if (floating && floatToPin) PinFloatingHost(host);
        var strip = WindowCaption.FindDockedStrip(PinElement, out var inset, out var dockHeader);
        var root = strip ?? (floating ? (HwndSource.FromHwnd(host)?.RootVisual as System.Windows.Window)?.Content as FrameworkElement : null);
        var anchor = dockHeader == null ? root : VisualTreeHelper.GetParent(dockHeader) as FrameworkElement;
        if (caption?.Strip != root || caption?.AdornedElement != anchor)
            RemoveCaption();
        if (caption is null && root is not null && anchor is not null && AdornerLayer.GetAdornerLayer(anchor) is { } layer)
            caption = new WindowCaption(root, anchor, layer, strip == null ? new Thickness(0, 2, 42, 0) : inset, dockHeader,
                () => Safely(GoHome), () => Safely(TogglePin), b => Safely(() => ShowConversationMenu(b)),
                b => Safely(() => ShowHistory(b)), () => Safely(ClosePanel));
        UpdateCaption();
    }

    private static bool IsTopmost(nint host) => (GetWindowLong(host, -20) & 0x8) != 0;

    private static bool SetTopmost(nint host, bool active) =>
        SetWindowPos(host, active ? -1 : -2, 0, 0, 0, 0, 0x13); // NOSIZE | NOMOVE | NOACTIVATE

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(nint host);

    [DllImport("user32.dll")]
    private static extern nint GetForegroundWindow();
    [DllImport("user32.dll")]
    private static extern nint GetCapture();

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(nint window, out uint processId);

    [DllImport("user32.dll")]
    private static extern nint GetAncestor(nint window, uint flags);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongW")]
    private static extern int GetWindowLong(nint window, int index);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetWindowPos(nint window, nint after, int x, int y, int width, int height, uint flags);
}
