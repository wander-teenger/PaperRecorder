using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;

class MetadataEditor : Window {
    readonly StackPanel fields = new StackPanel();
    readonly Dictionary<string, Func<object>> values = new Dictionary<string, Func<object>>();
    Control firstField;
    bool saving;

    public MetadataEditor(Window owner, Paper paper, string field, Func<Dictionary<string, object>, Task> save) {
        Owner = owner;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        ShowInTaskbar = false;
        ResizeMode = ResizeMode.NoResize;
        SizeToContent = SizeToContent.Height;
        Width = 620;
        MaxHeight = SystemParameters.WorkArea.Height * 0.87;
        FontFamily = owner.FontFamily;
        FontSize = 14;
        Background = Brushes.White;
        Configure(paper, field);
        var initial = values.ToDictionary(entry => entry.Key, entry => entry.Value());

        var error = new TextBlock { Foreground = Brushes.DarkRed, TextWrapping = TextWrapping.Wrap, Visibility = Visibility.Collapsed };
        var saveButton = new Button { Content = "保存", IsDefault = true, MinWidth = 80, Padding = new Thickness(14,7,14,7),
                                      Background = new SolidColorBrush(Color.FromRgb(25,85,72)), Foreground = Brushes.White };
        var cancel = new Button { Content = "取消", IsCancel = true, MinWidth = 80, Padding = new Thickness(14,7,14,7),
                                  Margin = new Thickness(0,0,8,0) };
        var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right,
                                       Margin = new Thickness(0,8,0,0) };
        actions.Children.Add(cancel);
        actions.Children.Add(saveButton);
        var footer = new StackPanel();
        footer.Children.Add(error);
        footer.Children.Add(actions);
        var layout = new DockPanel { Margin = new Thickness(20,12,20,16) };
        DockPanel.SetDock(footer, Dock.Bottom);
        layout.Children.Add(footer);
        layout.Children.Add(new ScrollViewer { Content = fields, VerticalScrollBarVisibility = ScrollBarVisibility.Auto });
        Content = layout;

        Loaded += delegate { if (firstField != null) firstField.Focus(); };
        Closing += delegate(object sender, System.ComponentModel.CancelEventArgs e) { e.Cancel = saving; };
        saveButton.Click += async delegate {
            if (saving) return;
            saving = true;
            fields.IsEnabled = cancel.IsEnabled = saveButton.IsEnabled = false;
            error.Visibility = Visibility.Collapsed;
            try {
                var changes = values.Select(entry => new KeyValuePair<string, object>(entry.Key, entry.Value()))
                    .Where(entry => !Equals(entry.Value, initial[entry.Key]))
                    .ToDictionary(entry => entry.Key, entry => entry.Value);
                if (changes.Count > 0) await save(changes);
                saving = false;
                DialogResult = true;
            } catch (Exception ex) {
                error.Text = ex.Message;
                error.Visibility = Visibility.Visible;
            } finally {
                saving = false;
                fields.IsEnabled = cancel.IsEnabled = saveButton.IsEnabled = true;
            }
        };
    }

    void Configure(Paper paper, string field) {
        switch (field) {
            case "title":
                Title = "编辑论文标题";
                AddText("原文标题", "title", paper.title, 62);
                AddText("中文译名", "title_zh", paper.title_zh, 62);
                break;
            case "journal":
                Title = "编辑期刊或会议";
                var kind = new ComboBox { SelectedIndex = -1, Padding = new Thickness(5,3,5,3) };
                kind.Items.Add("期刊");
                kind.Items.Add("会议");
                kind.SelectedIndex = paper.venue_kind == "conference" ? 1 : 0;
                AddField("出版类型", kind);
                values["venue_kind"] = () => kind.SelectedIndex == 1 ? "conference" : "journal";
                AddText("期刊或会议名称", "journal", paper.journal);
                break;
            case "published":
                Title = "编辑发表时间";
                AddText("时间", "published", paper.published);
                break;
            case "model":
                Title = "编辑模型信息";
                AddText("模型名称", "model", paper.model);
                AddText("模型说明", "evidence", paper.evidence, 110);
                var page = AddText("原文页码（可留空）", "page", paper.page.HasValue ? paper.page.Value.ToString() : "");
                values["page"] = () => {
                    if (String.IsNullOrWhiteSpace(page.Text)) return null;
                    int number;
                    if (!Int32.TryParse(page.Text, out number) || number < 1)
                        throw new ArgumentException("原文页码须为正整数。");
                    return number;
                };
                break;
            case "keywords":
                Title = "编辑关键词";
                var keywords = AddText("关键词（每行一个）", "keywords",
                                       (paper.keywords ?? "").Replace(" · ", Environment.NewLine), 160);
                values["keywords"] = () => String.Join(" · ", keywords.Text
                    .Split(new[] {"\r\n", "\n", "\r", " · "}, StringSplitOptions.RemoveEmptyEntries)
                    .Select(word => word.Trim()).Where(word => word.Length > 0).Distinct());
                break;
            case "abstract":
                Title = "编辑摘要";
                AddText("摘要", "abstract", paper.@abstract, 265);
                break;
            default:
                throw new ArgumentException("未知的论文信息字段");
        }
    }

    TextBox AddText(string label, string key, string text, double height = 0) {
        var input = new TextBox { Text = text ?? "", TextWrapping = TextWrapping.Wrap,
                                  AcceptsReturn = height > 0, Padding = new Thickness(7,5,7,5) };
        if (height > 0) {
            input.Height = height;
            input.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
        }
        AddField(label, input);
        values[key] = () => input.Text;
        return input;
    }

    void AddField(string label, Control input) {
        AutomationProperties.SetName(input, label);
        fields.Children.Add(new TextBlock { Text = label, FontWeight = FontWeights.SemiBold,
                                            Margin = new Thickness(0,7,0,4) });
        fields.Children.Add(input);
        if (firstField == null) firstField = input;
    }
}
