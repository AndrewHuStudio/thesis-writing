using System.Windows.Threading;
using Eto.Forms;
using Rhino;
using Rhino.UI;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void ClosePanel()
    {
        var doc = RhinoDoc.ActiveDoc;
        if (doc == null) return;
        var id = typeof(OutpatientPanel).GUID;
        var serial = doc.RuntimeSerialNumber;
        var shell = Parent as Panel;
        bool live = shell?.GetType().GUID == id && ReferenceEquals(shell.Content, this);
        session.Running?.Cancel();
        var saved = live ? null : CapturePanelState(closing: true);
        var dispatcher = PinElement.Dispatcher;
        bool waiting = true;

        void Forget()
        {
            waiting = false;
            Panels.Show -= Shown;
            RhinoDoc.CloseDocument -= DocumentClosed;
        }
        void DocumentClosed(object? sender, DocumentEventArgs e)
        {
            if (e.Document.RuntimeSerialNumber != serial) return;
            Forget();
            if (live && Parent == null && !IsDisposed) Dispose();
        }
        void Shown(object? sender, ShowPanelEventArgs e)
        {
            if (e.PanelId != id || !e.Show || e.DocumentSerialNumber != serial) return;
            dispatcher.InvokeAsync(() =>
            {
                if (!waiting) return;
                var panels = Panels.GetPanels(id, doc).OfType<Panel>();
                var target = panels.FirstOrDefault(p => ((System.Windows.FrameworkElement)p.ControlObject).IsVisible)
                    ?? panels.LastOrDefault();
                if (target == null) return;
                Forget();
                if (live)
                {
                    if (!ReferenceEquals(target, shell)) SuspendLiveShell(target);
                    target.Content = this;
                    ScheduleRefresh();
                }
                else if (target is OutpatientPanel reopened && !ReferenceEquals(reopened, this))
                    reopened.Safely(() => reopened.RestoreConversationSnapshot(saved!, fromHistory: true));
            }, DispatcherPriority.Loaded);
        }

        floatToPin = false;
        ReleasePin();
        UpdateCaption();
        Panels.Show += Shown;
        RhinoDoc.CloseDocument += DocumentClosed;
        try
        {
            // Rhino may discard its registered panel when the last tab closes.
            // A live view also carries the UI loaded after the startup RHP.
            if (live) shell!.Content = null;
            Panels.ClosePanel(id, doc);
        }
        catch
        {
            Forget();
            if (live && !shell!.IsDisposed) shell.Content = this;
            throw;
        }
    }
}
