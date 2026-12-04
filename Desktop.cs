using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Threading;
using Microsoft.Win32;

public class Paper {
    public string id { get; set; }
    public string title { get; set; }
    public string title_zh { get; set; }
    public string display_title {
        get { return String.IsNullOrWhiteSpace(title_zh) ? title : title + "（" + title_zh + "）"; }
    }
    public string journal { get; set; }
    public string venue_kind { get; set; }
    public string published { get; set; }
    public string model { get; set; }
    public string evidence { get; set; }
    public int? page { get; set; }
    public string keywords { get; set; }
    public string keyword_source { get; set; }
    public string @abstract { get; set; }
    public bool abstract_edited { get; set; }
    public string filename { get; set; }
    public string note { get; set; }
    public bool text_available { get; set; }
}

class Reply<T> { public T result { get; set; } public string error { get; set; } }
class ImportResult { public bool added { get; set; } public string id { get; set; } }

class Desktop {
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    Window window;
    ListBox list;
    TextBox query;
    ComboBox scope;
    List<Paper> library = new List<Paper>();
    bool importing;
    bool deleting;
    readonly Dictionary<string, string> noteDrafts = new Dictionary<string, string>();
    readonly Dictionary<string, string> savedNotes = new Dictionary<string, string>();
    readonly DispatcherTimer noteTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(700) };
    readonly DispatcherTimer importNoticeTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(6) };
    TextBox noteEditor;
    bool loadingNote;
    bool savingNotes;
    bool noteSaveFailed;
    bool closeAfterSave;

    [STAThread]
    public static void Main() {
        try {
            var app = new Application();
            var desktop = new Desktop();
            app.Run(desktop.window);
        } catch (Exception ex) {
            MessageBox.Show(ex.Message, "PaperRecorder", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    T Get<T>(string name) where T : FrameworkElement { return (T)window.FindName(name); }
    void Text(string name, string value) { Get<TextBlock>(name).Text = value; }
    void Status(string value) { Text("Status", value); }
    void Error(Exception ex) { MessageBox.Show(window, ex.Message, "PaperRecorder", MessageBoxButton.OK, MessageBoxImage.Warning); }

    Desktop() {
        using (var source = Assembly.GetExecutingAssembly().GetManifestResourceStream("Desktop.xaml"))
            window = (Window)XamlReader.Load(source);
        list = Get<ListBox>("Papers");
        query = Get<TextBox>("Query");
        scope = Get<ComboBox>("Scope");
        noteEditor = Get<TextBox>("Note");
        noteEditor.TextChanged += delegate {
            var paper = list.SelectedItem as Paper;
            if (loadingNote || paper == null) return;
            noteDrafts[paper.id] = noteEditor.Text;
            noteSaveFailed = false;
            UpdateNoteStatus();
            noteTimer.Stop();
            noteTimer.Start();
        };
        noteTimer.Tick += async delegate { await SaveNotes(); };
        Get<Button>("SaveNote").Click += async delegate { await SaveNotes(); };
        window.Closing += async delegate(object sender, System.ComponentModel.CancelEventArgs e) {
            if (deleting) { e.Cancel = true; return; }
            if (noteDrafts.Count == 0 && !savingNotes) return;
            e.Cancel = true;
            closeAfterSave = true;
            await SaveNotes();
        };
        window.Loaded += async delegate {
            try { await Reload(null); Status("可拖入 PDF 文件"); query.Focus(); }
            catch (Exception ex) { Status("读取论文库失败"); Error(ex); }
        };
        query.TextChanged += delegate { Filter(null); };
        scope.SelectionChanged += delegate { Filter(null); };
        list.SelectionChanged += delegate { ShowPaper(); };
        list.MouseDoubleClick += async delegate(object sender, MouseButtonEventArgs e) {
            var source = e.OriginalSource as DependencyObject;
            var row = source == null ? null : ItemsControl.ContainerFromElement(list, source) as ListBoxItem;
            var paper = row == null ? null : row.Content as Paper;
            if (paper == null || e.ChangedButton != MouseButton.Left) return;
            e.Handled = true;
            await OpenPaper(paper);
        };
        Get<Button>("Open").Click += async delegate { await OpenPaper(list.SelectedItem as Paper); };
        Get<Button>("DeletePaper").Click += async delegate { await DeleteSelectedPaper(); };
        Get<Button>("Clear").Click += delegate { query.Clear(); query.Focus(); };
        importNoticeTimer.Tick += delegate { HideImportNotice(); };
        Get<Button>("CloseBatchImportNotice").Click += delegate { HideBatchImportNotice(); };
        var editors = new Dictionary<string, string> {
            {"EditTitle", "title"}, {"EditJournal", "journal"}, {"EditPublished", "published"},
            {"EditModel", "model"}, {"EditKeywords", "keywords"}, {"EditAbstract", "abstract"}
        };
        foreach (var editor in editors) {
            Get<Button>(editor.Key).Click += delegate { EditPaperField(editor.Value); };
        }
        Get<Button>("Import").Click += async delegate {
            var dialog = new OpenFileDialog { Multiselect = true, Filter = "论文 PDF (*.pdf)|*.pdf", Title = "导入论文" };
            if (dialog.ShowDialog(window) == true) await Import(dialog.FileNames);
        };
        window.PreviewDragOver += delegate(object sender, DragEventArgs e) {
            e.Effects = !importing && !deleting && e.Data.GetDataPresent(DataFormats.FileDrop) ? DragDropEffects.Copy : DragDropEffects.None;
            e.Handled = true;
        };
        window.Drop += async delegate(object sender, DragEventArgs e) {
            if (e.Data.GetDataPresent(DataFormats.FileDrop)) await Import((string[])e.Data.GetData(DataFormats.FileDrop));
        };
        window.PreviewKeyDown += async delegate(object sender, KeyEventArgs e) {
            if (e.Key == Key.F && Keyboard.Modifiers == ModifierKeys.Control) { query.Focus(); query.SelectAll(); e.Handled = true; }
            if (e.Key == Key.S && Keyboard.Modifiers == ModifierKeys.Control) { e.Handled = true; await SaveNotes(); }
        };
        ShowPaper();
    }

    static Task<T> Worker<T>(object request) {
        return Task.Run(() => {
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            string python = Path.Combine(Root, ".venv", "Scripts", "python.exe");
            if (!File.Exists(python)) python = Path.Combine(Root, "runtime", "python.exe");
            if (!File.Exists(python)) {
                throw new FileNotFoundException("找不到 PaperRecorder 的 Python 环境。请按 README 运行 setup.ps1。");
            }
            var start = new ProcessStartInfo(python, "-B -X utf8 app.py --desktop-worker") {
                WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
            };
            using (var worker = Process.Start(start)) {
                var output = worker.StandardOutput.ReadToEndAsync();
                var errors = worker.StandardError.ReadToEndAsync();
                byte[] bytes = Encoding.UTF8.GetBytes(serializer.Serialize(request));
                worker.StandardInput.BaseStream.Write(bytes, 0, bytes.Length);
                worker.StandardInput.Close();
                worker.WaitForExit();
                if (String.IsNullOrWhiteSpace(output.Result))
                    throw new IOException("本地论文处理程序未返回结果。\n" + errors.Result);
                var reply = serializer.Deserialize<Reply<T>>(output.Result);
                if (reply.error != null) throw new IOException(reply.error);
                return reply.result;
            }
        });
    }

    async Task Reload(string selection) {
        library = await Worker<List<Paper>>(new { action = "list" });
        foreach (var paper in library) {
            string saved;
            if (savedNotes.TryGetValue(paper.id, out saved)) paper.note = saved;
        }
        Filter(selection);
    }

    void Filter(string selection) {
        var current = list.SelectedItem as Paper;
        if (selection == null && current != null) selection = current.id;
        var words = query.Text.Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
        int field = scope.SelectedIndex;
        var found = library.Where(p => {
            var value = field == 1 ? p.keywords : field == 2 ? p.model :
                String.Join(" ", p.title, p.title_zh, p.filename, p.keywords, p.model, p.@abstract, p.journal, p.published);
            return words.All(w => (value ?? "").IndexOf(w, StringComparison.OrdinalIgnoreCase) >= 0);
        }).ToList();
        list.ItemsSource = found;
        list.SelectedItem = found.FirstOrDefault(p => p.id == selection) ?? found.FirstOrDefault();
        Text("Count", String.Format("论文　{0} / {1}", found.Count, library.Count));
        Get<TextBlock>("Hint").Visibility = query.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
        ShowPaper();
    }

    void ShowPaper() {
        var paper = list.SelectedItem as Paper;
        Get<Button>("Open").IsEnabled = paper != null && !deleting;
        Get<StackPanel>("TitleActions").Visibility = paper == null ? Visibility.Collapsed : Visibility.Visible;
        Get<StackPanel>("Detail").Visibility = paper == null ? Visibility.Collapsed : Visibility.Visible;
        Text("TitleText", paper != null ? paper.display_title : library.Count == 0 ? "导入第一篇论文" : "没有匹配的论文");
        if (paper == null) return;
        string venueLabel = paper.venue_kind == "conference" ? "会议" :
            String.IsNullOrWhiteSpace(paper.journal) ? "出版信息" : "期刊";
        Text("Journal", venueLabel + "　" + Or(paper.journal, "未注明"));
        Text("Published", "时间　" + Or(paper.published, "未识别到发表时间"));
        Text("Model", Or(paper.model, String.IsNullOrEmpty(paper.evidence) ? "未识别到明确的模型声明" : "模型名称待确认"));
        Text("Evidence", paper.evidence);
        Get<TextBlock>("Evidence").Visibility = String.IsNullOrEmpty(paper.evidence) ? Visibility.Collapsed : Visibility.Visible;
        Text("EvidencePage", paper.page.HasValue ? "原文第 " + paper.page.Value + " 页" : "");
        Text("KeyLabel", paper.keyword_source);
        var tags = Get<WrapPanel>("Tags");
        tags.Children.Clear();
        foreach (var term in (paper.keywords ?? "").Split(new string[]{" · "}, StringSplitOptions.RemoveEmptyEntries)) {
            var tag = new Button { Content = term, Margin = new Thickness(0,2,5,2), Padding = new Thickness(7,3,7,3) };
            tag.Click += delegate { scope.SelectedIndex = 1; query.Text = term; };
            tags.Children.Add(tag);
        }
        Text("AbstractLabel", paper.abstract_edited ? "摘要（已编辑）" : "摘要原文");
        Get<TextBox>("Abstract").Text = paper.abstract_edited ? paper.@abstract :
            Or(paper.@abstract, paper.text_available ? "未识别到摘要" : "未提取到文本，可先用本地 OCR 识别扫描件。");
        Text("Filename", paper.filename);
        string draft;
        loadingNote = true;
        try { noteEditor.Text = noteDrafts.TryGetValue(paper.id, out draft) ? draft : (paper.note ?? ""); }
        finally { loadingNote = false; }
        UpdateNoteStatus();
        Get<ScrollViewer>("Scroller").ScrollToTop();
    }
    static string Or(string text, string fallback) { return String.IsNullOrWhiteSpace(text) ? fallback : text; }

    void EditPaperField(string field) {
        var paper = list.SelectedItem as Paper;
        if (paper == null || importing || deleting) return;
        var scroller = Get<ScrollViewer>("Scroller");
        double offset = scroller.VerticalOffset;
        var editor = new MetadataEditor(window, paper, field, async changes => {
            var updated = await Worker<Paper>(new { action = "save_fields", id = paper.id, fields = changes });
            string savedNote;
            if (savedNotes.TryGetValue(paper.id, out savedNote)) updated.note = savedNote;
            library[library.FindIndex(p => p.id == paper.id)] = updated;
            foreach (var button in Get<StackPanel>("DuplicatePaperButtons").Children.OfType<Button>()) {
                if (!Equals(button.Tag, updated.id)) continue;
                ((TextBlock)button.Content).Text = updated.display_title;
                AutomationProperties.SetName(button, updated.display_title);
            }
            Filter(updated.id);
            var selected = list.SelectedItem as Paper;
            if (selected == null || selected.id != updated.id) {
                query.Clear();
                Filter(updated.id);
            }
            ScrollToSelectedPaper(updated.id);
            Status("论文信息已保存");
        });
        if (editor.ShowDialog() == true) {
            window.Dispatcher.BeginInvoke(DispatcherPriority.Loaded,
                new Action(() => scroller.ScrollToVerticalOffset(offset)));
        }
    }

    void UpdateNoteStatus() {
        var paper = list.SelectedItem as Paper;
        bool pending = paper != null && noteDrafts.ContainsKey(paper.id);
        Get<TextBlock>("NoteHint").Visibility = noteEditor.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
        Get<Button>("SaveNote").IsEnabled = noteDrafts.Count > 0 && !savingNotes && !deleting;
        if (!pending) Text("NoteStatus", String.IsNullOrEmpty(paper == null ? null : paper.note) ? "自动保存到本机" : "已保存到本机");
        else if (noteSaveFailed) Text("NoteStatus", "保存失败，点击「保存笔记」重试");
        else Text("NoteStatus", savingNotes ? "正在保存…" : "等待自动保存…");
    }

    async Task SaveNotes() {
        noteTimer.Stop();
        if (savingNotes || deleting) return;
        while (noteDrafts.Count > 0) {
            var batch = new Dictionary<string, string>(noteDrafts);
            savingNotes = true;
            noteSaveFailed = false;
            UpdateNoteStatus();
            try {
                await Worker<bool>(new { action = "save_notes", notes = batch });
                foreach (var entry in batch) {
                    savedNotes[entry.Key] = entry.Value;
                    string draft;
                    if (noteDrafts.TryGetValue(entry.Key, out draft) && draft == entry.Value)
                        noteDrafts.Remove(entry.Key);
                }
                foreach (var paper in library) {
                    string saved;
                    if (batch.TryGetValue(paper.id, out saved)) paper.note = saved;
                }
            } catch (Exception ex) {
                noteSaveFailed = true;
                if (closeAfterSave) Error(ex);
                closeAfterSave = false;
                return;
            } finally {
                savingNotes = false;
                UpdateNoteStatus();
            }
            if (!closeAfterSave) {
                if (noteDrafts.Count > 0) noteTimer.Start();
                return;
            }
        }
        if (closeAfterSave) {
            closeAfterSave = false;
            window.Close();
        }
    }

    async Task Import(string[] paths) {
        if (importing || deleting || paths.Length == 0) return;
        importing = true;
        HideImportNotice();
        HideBatchImportNotice();
        Get<Button>("Import").IsEnabled = false;
        int added = 0;
        var duplicateIds = new List<string>();
        string selection = null;
        var failures = new List<string>();
        try {
            for (int i = 0; i < paths.Length; i++) {
                string path = paths[i];
                Status(String.Format("正在导入 {0}/{1}　{2}", i + 1, paths.Length, Path.GetFileName(path)));
                try {
                    var result = await Worker<ImportResult>(new { action = "import", path = path });
                    selection = result.id;
                    if (result.added) {
                        added++;
                    } else {
                        duplicateIds.Add(result.id);
                    }
                } catch (Exception ex) { failures.Add(Path.GetFileName(path) + "　" + ex.Message); }
            }
            string targetId = duplicateIds.LastOrDefault() ?? selection;
            if (targetId != null) {
                query.Clear();
                if (added > 0 || duplicateIds.Except(library.Select(paper => paper.id)).Any()) {
                    if (added > 0) Status("正在翻译新论文标题…");
                    await Reload(targetId);
                } else {
                    Filter(targetId);
                }
            }
            var summary = new List<string>();
            if (added > 0) summary.Add(String.Format("新增 {0} 篇", added));
            if (duplicateIds.Count > 0) summary.Add(String.Format("跳过 {0} 份重复文件", duplicateIds.Count));
            if (failures.Count > 0) summary.Add(String.Format("{0} 份文件导入失败", failures.Count));
            Status("本次导入：" + String.Join("，", summary) + "。");
            if (failures.Count > 0) MessageBox.Show(window, String.Join("\n", failures), "导入结果");
            if (duplicateIds.Count > 0) {
                if (paths.Length == 1) ShowImportNotice(Path.GetFileName(paths[0]));
                else ShowBatchImportNotice(duplicateIds.Distinct());
            }
            ScrollToSelectedPaper(targetId);
        } catch (Exception ex) { Status("未能刷新本次导入结果"); Error(ex); }
        finally { importing = false; Get<Button>("Import").IsEnabled = true; }
    }

    void ScrollToSelectedPaper(string id) {
        var target = list.SelectedItem as Paper;
        if (target != null && target.id == id) list.ScrollIntoView(target);
    }

    void ShowImportNotice(string filename) {
        Text("ImportNoticeTitle", "该论文已在库中");
        Text("ImportNoticeDetail", filename);
        Get<Border>("ImportNotice").Visibility = Visibility.Visible;
        importNoticeTimer.Start();
    }

    void HideImportNotice() {
        importNoticeTimer.Stop();
        Get<Border>("ImportNotice").Visibility = Visibility.Collapsed;
    }

    void ShowBatchImportNotice(IEnumerable<string> ids) {
        var papers = library.ToDictionary(paper => paper.id);
        var buttons = Get<StackPanel>("DuplicatePaperButtons");
        foreach (string id in ids) {
            var paper = papers[id];
            var button = new Button {
                Style = (Style)window.FindResource("DuplicatePaperButton"),
                Tag = paper.id,
                Content = new TextBlock { Text = paper.display_title, TextWrapping = TextWrapping.Wrap }
            };
            AutomationProperties.SetName(button, paper.display_title);
            button.Click += delegate {
                query.Clear();
                Filter(paper.id);
                ScrollToSelectedPaper(paper.id);
            };
            buttons.Children.Add(button);
        }
        RefreshBatchImportNotice();
    }

    void HideBatchImportNotice() {
        Get<Border>("BatchImportNotice").Visibility = Visibility.Collapsed;
        Get<StackPanel>("DuplicatePaperButtons").Children.Clear();
    }

    void RefreshBatchImportNotice() {
        int count = Get<StackPanel>("DuplicatePaperButtons").Children.Count;
        Text("BatchImportNoticeTitle", String.Format("{0} 篇论文已在库中，点击标题定位", count));
        Get<Border>("BatchImportNotice").Visibility = count == 0 ? Visibility.Collapsed : Visibility.Visible;
    }

    async Task DeleteSelectedPaper() {
        var paper = list.SelectedItem as Paper;
        if (paper == null || importing || deleting) return;
        string prompt = "确定从论文库删除这篇论文吗？\n\n" + paper.display_title +
            "\n\n论文库中的 PDF、个人笔记和手动修改将一并删除。";
        var answer = MessageBox.Show(window, prompt, "删除论文", MessageBoxButton.OKCancel,
                                     MessageBoxImage.Warning, MessageBoxResult.Cancel);
        if (answer != MessageBoxResult.OK) return;

        deleting = true;
        noteTimer.Stop();
        noteEditor.IsReadOnly = true;
        Get<Button>("Import").IsEnabled = false;
        Get<Button>("Open").IsEnabled = false;
        Get<Button>("DeletePaper").IsEnabled = false;
        UpdateNoteStatus();
        try {
            while (savingNotes) await Task.Delay(40);
            Status("正在删除论文…");
            await Worker<bool>(new { action = "delete", id = paper.id });
            noteDrafts.Remove(paper.id);
            savedNotes.Remove(paper.id);

            var selected = list.SelectedItem as Paper;
            if (selected != null && selected.id == paper.id) {
                int index = list.SelectedIndex;
                selected = list.Items.Count <= 1 ? null :
                    (Paper)list.Items[index + 1 < list.Items.Count ? index + 1 : index - 1];
            }
            library.RemoveAll(item => item.id == paper.id);
            HideImportNotice();
            var buttons = Get<StackPanel>("DuplicatePaperButtons");
            var duplicate = buttons.Children.OfType<Button>().FirstOrDefault(button => Equals(button.Tag, paper.id));
            if (duplicate != null) {
                buttons.Children.Remove(duplicate);
                RefreshBatchImportNotice();
            }
            Filter(selected == null ? null : selected.id);
            if (selected != null) ScrollToSelectedPaper(selected.id);
            Status("已从论文库删除该论文");
        } catch (Exception ex) {
            Status("删除失败");
            Error(ex);
        } finally {
            deleting = false;
            noteEditor.IsReadOnly = false;
            Get<Button>("Import").IsEnabled = true;
            Get<Button>("DeletePaper").IsEnabled = true;
            Get<Button>("Open").IsEnabled = list.SelectedItem != null;
            UpdateNoteStatus();
            if (noteDrafts.Count > 0) noteTimer.Start();
        }
    }

    async Task OpenPaper(Paper paper) {
        if (paper == null || deleting) return;
        try {
            string path = await Worker<string>(new { action = "read", id = paper.id });
            Process.Start(new ProcessStartInfo(path) { UseShellExecute = true });
        } catch (Exception ex) { Error(ex); }
    }
}
