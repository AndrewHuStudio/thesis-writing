using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;

namespace OutpatientRhino;

internal sealed partial class FloorReviewView
{
    internal static Eto.Forms.Panel SearchReceipt(string tool, JsonElement report)
    {
        var view = new FloorReviewView(run => run()) { Padding = new Thickness(0), BorderThickness = new Thickness(0) };
        if (tool == "retrieve_standards") view.StandardSources(view.body, report, atRetrieval: true);
        else view.CaseSources(view.body, report, selectable: false);
        var host = new Eto.Forms.Panel { Content = new Eto.Forms.NativeControlHost(view) };
        view.BindHostHeight(host);
        return host;
    }

    private StackPanel SourceCard(StackPanel group)
    {
        var fields = new StackPanel();
        group.Children.Add(new Border { Child = fields, BorderBrush = Paint("Line"),
            BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(6),
            Padding = new Thickness(10, 7, 10, 6), Margin = new Thickness(0, 3, 0, 4) });
        return fields;
    }

    internal List<(string Id, CheckBox Box)> CaseSources(StackPanel group, JsonElement report, bool selectable)
    {
        var choices = new List<(string Id, CheckBox Box)>();
        foreach (var item in report.Items("options"))
        {
            var card = SourceCard(group);
            var link = Uri.TryCreate(item.String("url"), UriKind.Absolute, out var url) && url.Scheme == Uri.UriSchemeHttps;
            var source = item.String("source") switch
            {
                "project_page" => "项目网页", "reviewed_catalog" => "已整理案例库", _ => "来源类型待核对"
            };
            card.Children.Add(Text(link ? $"{source} · {url!.IdnHost}" : source, 12, muted: true));
            var name = item.String("name") ?? "项目名称待核对";
            if (selectable && item.String("id") is { } id)
            {
                var box = new CheckBox { Content = Text(name, 14, strong: true),
                    HorizontalContentAlignment = HorizontalAlignment.Stretch,
                    IsChecked = report.Items("selected").Any(value => value.ToString() == id) };
                AutomationProperties.SetName(box, name);
                choices.Add((id, box));
                card.Children.Add(box);
            }
            else card.Children.Add(Text(name, 14, strong: true));
            card.Children.Add(Text(item.String("highlight") ?? "设计做法待补充"));
            if (item.String("scale_evidence") is { } scale) card.Children.Add(Text(scale, 12, muted: true));
            if (link) SourceButton(card, "查看项目页", url!.AbsoluteUri);
        }
        if (!report.Items("options").Any() && report.String("status") != "undecided")
            group.Children.Add(Text("没有可展示的参考案例。", muted: true));
        ShowGaps(group, report);
        return choices;
    }

    internal static string? StandardPdf(JsonElement report)
    {
        if (report.String("cached_file") is { } file && Regex.IsMatch(file, @"\A[a-f0-9]{64}\.pdf\z"))
        {
            var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OutpatientRhino", "standards", file);
            if (File.Exists(path)) return path;
        }
        return null;
    }

    internal void StandardSources(StackPanel group, JsonElement report, bool atRetrieval = false)
    {
        if (report.String("status") is not (null or "not_requested"))
            group.Children.Add(Text(StandardSummary(report), strong: true));
        var pdf = StandardPdf(report);
        foreach (var item in report.Items("clauses"))
        {
            var card = SourceCard(group);
            var title = Path.GetFileNameWithoutExtension(item.String("file"));
            card.Children.Add(Text(title ?? item.String("standard") ?? "规范名称待核对", 14, strong: true));
            card.Children.Add(Text($"{item.String("standard")} · {item.String("edition") ?? "版本待核对"}", 12, muted: true));
            card.Children.Add(Text($"条文号　{item.String("article") ?? "待核对"}", strong: true));
            var page = item.Number("pdf_page") is { } n ? $"PDF 第 {n} 页" : "PDF 页码待核对";
            if (item.Number("printed_page") is { } printed) page += $" · 印刷第 {printed} 页";
            card.Children.Add(Text(page, 12, muted: true));
            card.Children.Add(Text($"规则摘要　{item.String("constraint") ?? "待补充"}"));
            card.Children.Add(Text($"适用条件　{item.String("applies_to") ?? "待核对"}"));
            var evidence = item.String("evidence_status") == "page_checked" ? "已定位原页" : "原页待核实";
            var review = item.String("review_status") == "architect_confirmed" ? "设计者已核对" : "待设计者核对";
            card.Children.Add(Text($"{evidence} · {(atRetrieval ? "检索时" : "")}{review}", 12, muted: true));
            if (pdf != null) SourceButton(card, "打开规范 PDF", pdf);
        }
        if (!report.Items("clauses").Any() && pdf != null) SourceButton(group, "打开规范 PDF", pdf);
        if (pdf == null && report.String("cached_file") != null)
            group.Children.Add(Text("本机缺少缓存 PDF，可重新检索。", 12, muted: true));
        ShowGaps(group, report);
    }

    internal static string StandardSummary(JsonElement report)
    {
        var count = report.Items("clauses").Count();
        return report.String("status") switch
        {
            "missing_conditions" or "conditions_checked" => "缺少检索条件",
            "connection_failed" => "知识库连接失败",
            "not_requested" => "尚未检索规范",
            _ when count > 0 => $"已核对 {count} 条原文" +
                (report.String("applicability") == "pending" ? " · 适用性待核对" : ""),
            _ => "已检索，未找到可核对条文"
        };
    }

    private void ShowGaps(StackPanel group, JsonElement report)
    {
        var gaps = report.Items("gaps").ToArray();
        if (gaps.Length == 0) return;
        EvidenceHeading(group, $"检索缺口（{gaps.Length}）");
        foreach (var gap in gaps) group.Children.Add(Text(gap.ToString()));
    }

    private void SourceButton(StackPanel parent, string label, string target)
    {
        Action(Actions(parent), label, () =>
        {
            OpenSource(label, target);
            return Task.CompletedTask;
        });
    }

    internal static void OpenSource(string label, string target)
    {
        try { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }
        catch (Exception e) when (e is Win32Exception or IOException or UnauthorizedAccessException)
        {
            Eto.Forms.MessageBox.Show($"打开失败：{e.Message}", label);
        }
    }
}
