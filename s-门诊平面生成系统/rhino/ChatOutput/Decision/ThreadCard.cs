using Eto.Forms;
using System.Text.Json;

namespace OutpatientRhino;

internal sealed class ThreadCard : Panel
{
    private DecisionCardView browser;
    private object? state;
    private string token = "";
    private Func<JsonElement, Task>? act;

    internal ThreadCard()
    {
        browser = NewBrowser();
        Content = browser;
    }

    internal void ShowState(object next, Func<JsonElement, Task> action)
    {
        state = next;
        act = action;
        token = Guid.NewGuid().ToString("N");
        browser.PresentInline(next, token);
    }

    private DecisionCardView NewBrowser() => new(message =>
        message.String("type") == "thread_action" && message.String("token") == token && act != null
            ? act(message) : Task.CompletedTask, Reload);

    private void Reload()
    {
        var old = browser;
        browser = NewBrowser();
        Content = browser;
        old.Dispose();
        if (state != null) browser.PresentInline(state, token);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) { act = null; browser.Dispose(); }
        base.Dispose(disposing);
    }
}
