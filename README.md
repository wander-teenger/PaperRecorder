# PaperRecorder

[English README](README.en.md)

PaperRecorder 是一个面向科研阅读的 Windows 桌面论文库。把 PDF 导入后，可以快速找回论文摘要、发表信息、论文提出的模型，以及自己上次阅读时记下的想法。论文、笔记和检索数据都保存在电脑上。

## 功能

- **归档和去重** · 多选或拖入 PDF。按文件内容计算 SHA-256，重复导入时列出已入库的论文，点击标题可定位到原记录。
- **提取和检索** · 提取题名、摘要、关键词、期刊或会议、时间，以及模型名称和原文依据。可以按关键词、模型或全部字段搜索。
- **校正和笔记** · 点击字段旁的铅笔修改提取结果。个人笔记按论文保存，输入后自动保存，也可以按 Ctrl+S。
- **阅读和整理** · 用系统默认 PDF 阅读器打开归档副本。标题旁的垃圾桶可在确认后删除库里的归档、笔记和手动修改。
- **可选双语标题** · 安装英中模型后，英文标题旁会显示中文译名，也可以按译名搜索。

## 从源码运行

需要 **64 位 Windows、.NET Framework 4.8 和 64 位 Python 3.11**。请确保能在 PowerShell 中运行 Python，或用 `-Python` 指定 Python 3.11 的可执行文件。

```powershell
git clone https://github.com/wander-teenger/PaperRecorder.git
cd PaperRecorder
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
.\PaperRecorder.exe
```

也可以从 GitHub 下载源码 ZIP，解压后在该目录运行后两条命令。安装脚本会创建项目内的 `.venv`、安装 PDF 解析依赖并构建桌面应用。此后可以双击 `PaperRecorder.exe`，或通过启动脚本打开应用。

如需自动翻译英文标题，先关闭应用，再运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -WithTranslation
```

该选项会下载翻译依赖和 Argos 英中模型，并校验模型包的 SHA-256。联网用于首次获取依赖和模型。导入、检索、编辑、保存笔记及已配置的翻译都可离线完成，无需 API Key。

## 本地数据与提取范围

- 数据库在 `library/papers.sqlite3`，其中包含归档 PDF、提取信息、译名、笔记和手动修改。阅读副本在 `library/reading/`。备份时先关闭应用，再复制整个 `library` 目录。
- 提取基于 PDF 元数据及前四页。复杂排版、缺少出版信息、作者未明确命名模型等情形可能出现漏提，详情页可手动补录。有文本层的 PDF 可以直接解析；纯扫描件需要在 PATH 中配置 `pdftoppm` 和 `tesseract`，并安装适当的 OCR 语言包。
- 同一内容的 PDF 改名后仍可识别为重复件。出版社版本、预印本或其他字节内容不同的文件会分别入库。

## 命令行与测试

```powershell
.\.venv\Scripts\python.exe -B -X utf8 app.py --import-dir "path-to-pdfs"
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s . -v
```

批量导入命令扫描指定目录的顶层 PDF。

## 第三方组件

桌面界面使用 WPF，PDF 解析使用 [pypdf](https://github.com/py-pdf/pypdf)。可选英中翻译使用 [Argos Translate 语言包](https://github.com/argosopentech/argospm-index)、[CTranslate2](https://github.com/OpenNMT/CTranslate2) 和 [SentencePiece](https://github.com/google/sentencepiece)。该语言包基于 Jörg Tiedemann 和 Santhosh Thottingal 的 [OPUS-MT](https://aclanthology.org/2020.eamt-1.61/)，原始模型按 CC BY 4.0 授权。安装器保留语言包自带的出处说明。
