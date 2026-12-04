# PaperRecorder

[简体中文 README](README.md)

PaperRecorder is a local-first paper library for Windows. Import academic PDFs to recall their abstracts, publication details, proposed models, and your own reading notes. The application interface is in Simplified Chinese.

## Features

- **Import and deduplicate** · Select or drop multiple PDFs. Files with the same SHA-256 fingerprint share one record. Click a title in the duplicate notice to jump to its existing record.
- **Extract and search** · Extract titles, abstracts, keywords, publication venues and dates, proposed model names, and source excerpts. Search by keyword, model name, or across fields.
- **Edit and annotate** · Use the pencil beside a field to correct it. Private notes are stored per paper and save automatically. Ctrl+S saves them immediately.
- **Read and organize** · Open an archived copy in the default PDF reader. The trash icon beside the title opens a confirmation dialog before deleting the archived paper, notes, and edits.
- **Optional bilingual titles** · Install the English-to-Chinese model to display and search Chinese translations of English paper titles.

## Run from source

Use **64-bit Windows, .NET Framework 4.8, and 64-bit Python 3.11**. Put Python on PATH or pass the Python 3.11 executable with `-Python`.

```powershell
git clone https://github.com/wander-teenger/PaperRecorder.git
cd PaperRecorder
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
.\PaperRecorder.exe
```

You can also download the source ZIP from GitHub and run the last two commands in the extracted folder. The setup script creates a project-local `.venv`, installs the PDF parser, and builds the native desktop application. After setup, launch `PaperRecorder.exe` directly.

For automatic English-to-Chinese title translation, close the app and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -WithTranslation
```

This option downloads the translation dependencies and verifies the Argos model package with SHA-256. Once setup is complete, importing, searching, editing, note-taking, and configured translation work offline without an API key.

## Storage and extraction limits

- The local database, `library/papers.sqlite3`, contains archived PDFs, extracted metadata, translated titles, notes, and edits. Reading copies are generated under `library/reading/`. To back up your library, close the app and copy the entire `library` directory.
- Extraction uses PDF metadata and up to the first four pages. Complex layouts, missing publication details, or unnamed models can leave fields incomplete. You can fill them in manually. Image-only PDFs can use local OCR when `pdftoppm` and `tesseract` are on PATH and the relevant OCR language data is installed.
- A renamed PDF is still recognized as a duplicate when its bytes are identical. Preprints and publisher versions with different bytes are imported as separate records.

## Command line and tests

```powershell
.\.venv\Scripts\python.exe -B -X utf8 app.py --import-dir "path-to-pdfs"
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s . -v
```

The import command reads PDFs from the top level of the specified directory.

## Third-party components

The desktop interface uses WPF and PDF parsing uses [pypdf](https://github.com/py-pdf/pypdf). Optional translation uses an [Argos Translate language package](https://github.com/argosopentech/argospm-index) through [CTranslate2](https://github.com/OpenNMT/CTranslate2) and [SentencePiece](https://github.com/google/sentencepiece). The package derives from [OPUS-MT](https://aclanthology.org/2020.eamt-1.61/) by Jörg Tiedemann and Santhosh Thottingal. The original model is licensed under CC BY 4.0, and the installer preserves the attribution bundled with the language package.
