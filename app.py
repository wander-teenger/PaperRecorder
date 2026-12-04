import argparse
import hashlib
import json
import re
import sqlite3
import os
import sys
import tempfile
import subprocess
from contextlib import closing
from pathlib import Path

from extract import extract
from title_translation import translate_titles

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "library" / "papers.sqlite3"
EDITABLE_FIELDS = {"title", "title_zh", "journal", "venue_kind", "published",
                   "model", "evidence", "page", "keywords", "abstract"}


def connect():
    db = sqlite3.connect(DATABASE, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS papers (
                id TEXT PRIMARY KEY, filename TEXT NOT NULL, info TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS originals (id TEXT PRIMARY KEY, pdf BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS title_translations (
                title TEXT PRIMARY KEY, title_zh TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS paper_notes (
                paper_id TEXT PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
                note TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS paper_field_edits (
                paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                field TEXT NOT NULL,
                value TEXT NOT NULL,
                PRIMARY KEY (paper_id, field)
            );
        """)


def import_pdf(data, filename):
    key = hashlib.sha256(data).hexdigest()
    with closing(connect()) as db:
        if db.execute("SELECT 1 FROM papers WHERE id=?", (key,)).fetchone():
            return key, False
        if b"%PDF-" not in data[:1024]:
            raise ValueError("未识别为 PDF 文件。")
        info = extract(data, filename)
        with db:
            added = db.execute("INSERT OR IGNORE INTO papers VALUES (?,?,?)",
                               (key, filename, json.dumps(info, ensure_ascii=False))).rowcount
            if added:
                db.execute("INSERT INTO originals VALUES (?,?)", (key, data))
        return key, bool(added)


def list_papers(db, paper_id=None):
    params = () if paper_id is None else (paper_id,)
    paper_filter = "" if paper_id is None else "WHERE p.id = ?"
    papers = [dict(json.loads(row["info"]), id=row["id"], filename=row["filename"], note=row["note"])
              for row in db.execute(f"""
                  SELECT p.id, p.filename, p.info, COALESCE(n.note, '') AS note
                  FROM papers AS p LEFT JOIN paper_notes AS n ON n.paper_id = p.id
                  {paper_filter}
                  ORDER BY p.rowid DESC
              """, params)]
    by_id = {paper["id"]: paper for paper in papers}
    edit_filter = "" if paper_id is None else "WHERE paper_id = ?"
    for row in db.execute(f"SELECT paper_id, field, value FROM paper_field_edits {edit_filter}", params):
        paper = by_id.get(row["paper_id"])
        if paper is not None:
            paper[row["field"]] = json.loads(row["value"])
            if row["field"] == "keywords":
                paper["keyword_source"] = "手动编辑关键词"
            elif row["field"] == "abstract":
                paper["abstract_edited"] = True
    translations = dict(db.execute("SELECT title, title_zh FROM title_translations").fetchall())
    missing = list(dict.fromkeys(paper["title"] for paper in papers
                                if "title_zh" not in paper and paper["title"] not in translations))
    if missing:
        translated = translate_titles(missing)
        with db:
            db.executemany("INSERT OR IGNORE INTO title_translations VALUES (?,?)", translated.items())
        translations = dict(db.execute("SELECT title, title_zh FROM title_translations").fetchall())
    for paper in papers:
        paper.setdefault("title_zh", translations.get(paper["title"], ""))
    return papers


def save_fields(db, paper_id, fields):
    if not isinstance(fields, dict) or not fields or fields.keys() - EDITABLE_FIELDS:
        raise ValueError("包含无效的论文信息字段")
    rows = []
    for name, value in fields.items():
        if name == "page":
            if value is not None and (type(value) is not int or not 1 <= value <= 2147483647):
                raise ValueError("原文页码须为正整数")
        elif not isinstance(value, str):
            raise ValueError("请输入文本内容")
        else:
            value = value.strip()
        if name == "title" and not value:
            raise ValueError("论文标题不能为空")
        if name == "venue_kind" and value not in {"conference", "journal"}:
            raise ValueError("请选择期刊或会议")
        rows.append((paper_id, name, json.dumps(value, ensure_ascii=False)))
    with db:
        db.executemany("""
            INSERT INTO paper_field_edits(paper_id, field, value) VALUES (?, ?, ?)
            ON CONFLICT(paper_id, field) DO UPDATE SET value = excluded.value
        """, rows)
    return list_papers(db, paper_id)[0]


def reading_path(key, filename):
    stem = re.sub(r"[^\w .()（）-]", "_", Path(filename).stem)[:80]
    return DATABASE.parent / "reading" / key / ("PDF-" + stem + ".pdf")


def read_pdf(db, key):
    row = db.execute("SELECT pdf, filename FROM originals JOIN papers USING(id) WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("未找到归档的论文")
    target = reading_path(key, row["filename"])
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file():
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            staging = Path(temp.name)
            try:
                temp.write(row["pdf"])
                temp.close()
                os.replace(staging, target)
            finally:
                temp.close()
                staging.unlink(missing_ok=True)
    return str(target)


def delete_paper(db, key):
    row = db.execute("SELECT filename FROM papers WHERE id=?", (key,)).fetchone()
    if row is None:
        return False
    target = reading_path(key, row["filename"])
    db.execute("DELETE FROM originals WHERE id=?", (key,))
    db.execute("DELETE FROM papers WHERE id=?", (key,))
    try:
        target.unlink(missing_ok=True)
    except PermissionError as exc:
        raise ValueError("无法移除阅读副本，请关闭此论文的 PDF 阅读窗口后重试。") from exc
    try:
        target.parent.rmdir()
    except OSError:
        pass
    return True


def desktop_action(request):
    action = request["action"]
    if action == "import":
        path = Path(request["path"])
        key, added = import_pdf(path.read_bytes(), path.name)
        return {"id": key, "added": added}
    with closing(connect()) as db:
        if action == "list":
            return list_papers(db)
        if action == "save_fields":
            return save_fields(db, request["id"], request["fields"])
        if action == "save_notes":
            with db:
                db.executemany("""
                    INSERT INTO paper_notes(paper_id, note) VALUES (?, ?)
                    ON CONFLICT(paper_id) DO UPDATE SET note = excluded.note
                """, request["notes"].items())
            return True
        if action in {"read", "delete"}:
            key = request["id"]
            if not re.fullmatch("[a-f0-9]{64}", key):
                raise ValueError("无效的论文编号")
            # Serialize PDF copies with archive deletion so a reader cannot recreate a deleted copy.
            with db:
                db.execute("BEGIN IMMEDIATE")
                return read_pdf(db, key) if action == "read" else delete_paper(db, key)
    raise ValueError("未知操作")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--import-dir", type=Path)
    parser.add_argument("--desktop-worker", action="store_true")
    args = parser.parse_args()
    initialize()
    if args.desktop_worker:
        try:
            result = desktop_action(json.load(sys.stdin))
            print(json.dumps({"result": result}, ensure_ascii=True))
        except Exception as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=True))
            return 1
        return 0
    if args.import_dir:
        errors = 0
        for path in sorted(args.import_dir.glob("*.pdf")):
            try:
                _, added = import_pdf(path.read_bytes(), path.name)
                print("已导入" if added else "已存在", path.name)
            except Exception as exc:
                print("失败", path.name, exc)
                errors += 1
        with closing(connect()) as db:
            list_papers(db)
        return int(errors > 0)
    subprocess.Popen([str(ROOT / "PaperRecorder.exe")], cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
