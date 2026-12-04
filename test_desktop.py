import io
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import app
from pypdf import PdfWriter

class DesktopLibrary(unittest.TestCase):
    def test_pdf_without_pages_does_not_create_a_record(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "DATABASE", Path(folder) / "papers.sqlite3"):
            app.initialize()
            out = io.BytesIO()
            PdfWriter().write(out)
            with self.assertRaisesRegex(ValueError, "页面"):
                app.import_pdf(out.getvalue(), "empty.pdf")
            self.assertEqual(app.desktop_action({"action": "list"}), [])

    def test_archive_after_original_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(app, "DATABASE", root / "library" / "papers.sqlite3"):
                app.initialize()
                out = io.BytesIO()
                writer = PdfWriter()
                writer.add_blank_page(400, 500)
                writer.write(out)
                pdf = root / "测试样本.pdf"
                pdf.write_bytes(out.getvalue())
                item = app.desktop_action({"action":"import","path":str(pdf)})
                self.assertTrue(item["added"])
                self.assertFalse(app.desktop_action({"action":"import","path":str(pdf)})["added"])
                pdf.unlink()
                self.assertEqual(app.desktop_action({"action":"list"})[0]["filename"], pdf.name)
                copy = app.desktop_action({"action":"read","id":item["id"]})
                self.assertEqual(Path(copy).read_bytes(), out.getvalue())

    def test_notes_follow_paper_id_and_survive_reopening(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "DATABASE", Path(folder) / "papers.sqlite3"):
            with closing(app.connect()) as db, db:
                db.execute("CREATE TABLE papers (id TEXT PRIMARY KEY, filename TEXT NOT NULL, info TEXT NOT NULL)")
                info = json.dumps({"title": "同名论文"})
                db.executemany("INSERT INTO papers VALUES (?,?,?)", [("a", "one.pdf", info), ("b", "two.pdf", info)])
            app.initialize()
            app.desktop_action({"action": "save_notes", "notes": {"a": "我的理解\n第二行", "b": "另一篇的笔记"}})
            app.initialize()
            notes = {p["id"]: p["note"] for p in app.desktop_action({"action": "list"})}
            self.assertEqual(notes, {"a": "我的理解\n第二行", "b": "另一篇的笔记"})
            app.desktop_action({"action": "save_notes", "notes": {"a": ""}})
            notes = {p["id"]: p["note"] for p in app.desktop_action({"action": "list"})}
            self.assertEqual(notes, {"a": "", "b": "另一篇的笔记"})

    def test_edited_fields_are_per_paper_and_persist(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "DATABASE", Path(folder) / "papers.sqlite3"):
            app.initialize()
            original = {"title": "Shared title", "abstract": "Original text", "keywords": "original keyword"}
            with closing(app.connect()) as db, db:
                db.executemany("INSERT INTO papers VALUES (?,?,?)", [
                    ("a", "first.pdf", json.dumps(original)), ("b", "second.pdf", json.dumps(original))
                ])
                db.execute("INSERT INTO title_translations VALUES (?,?)", ("Shared title", "自动译名"))
            app.desktop_action({"action": "save_notes", "notes": {"a": "保留笔记"}})
            edits = {"title_zh": "仅此篇的译名", "abstract": "改过的摘要\n第二段", "keywords": "时序 · 分类"}
            result = app.desktop_action({"action": "save_fields", "id": "a", "fields": edits})
            self.assertEqual(result["keyword_source"], "手动编辑关键词")
            self.assertEqual(result["note"], "保留笔记")
            app.initialize()
            papers = {paper["id"]: paper for paper in app.desktop_action({"action": "list"})}
            for key, value in edits.items():
                self.assertEqual(papers["a"][key], value)
            self.assertEqual(papers["b"]["title_zh"], "自动译名")
            self.assertEqual(papers["b"]["abstract"], original["abstract"])
            with self.assertRaises(ValueError):
                app.desktop_action({"action": "save_fields", "id": "a", "fields": {"title": " "}})

    def test_delete_removes_archive_and_edits_but_retains_import_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(app, "DATABASE", root / "library" / "papers.sqlite3"):
                app.initialize()
                out = io.BytesIO()
                writer = PdfWriter()
                writer.add_blank_page(400, 500)
                writer.write(out)
                source = root / "来自下载目录.pdf"
                source.write_bytes(out.getvalue())
                item = app.desktop_action({"action": "import", "path": str(source)})
                key = item["id"]
                app.desktop_action({"action": "save_notes", "notes": {key: "测试笔记"}})
                app.desktop_action({"action": "save_fields", "id": key, "fields": {"title_zh": "测试译名"}})
                cache = Path(app.desktop_action({"action": "read", "id": key}))
                self.assertTrue(cache.is_file())

                with patch.object(Path, "unlink", side_effect=PermissionError):
                    with self.assertRaisesRegex(ValueError, "PDF"):
                        app.desktop_action({"action": "delete", "id": key})
                self.assertEqual(app.desktop_action({"action": "list"})[0]["note"], "测试笔记")
                self.assertTrue(app.desktop_action({"action": "delete", "id": key}))
                self.assertEqual(app.desktop_action({"action": "list"}), [])
                self.assertEqual(source.read_bytes(), out.getvalue())
                self.assertFalse(cache.exists())
                with closing(app.connect()) as db:
                    for table in ("originals", "paper_notes", "paper_field_edits"):
                        self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)

                self.assertTrue(app.desktop_action({"action": "import", "path": str(source)})["added"])
                paper = app.desktop_action({"action": "list"})[0]
                self.assertEqual(paper["note"], "")
                self.assertEqual(paper["title_zh"], "")
