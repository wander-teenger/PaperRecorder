import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import app


class TitleTranslation(unittest.TestCase):
    def test_existing_paper_is_translated_and_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(app, "DATABASE", Path(folder) / "library.sqlite3"):
                app.initialize()
                with closing(app.connect()) as db, db:
                    info = {"title": "Example English paper", "abstract": "Original abstract"}
                    db.execute("INSERT INTO papers VALUES (?,?,?)", ("id", "download.pdf", json.dumps(info)))
                with patch("app.translate_titles", return_value={info["title"]: "英文学术论文示例"}) as translate:
                    first = app.desktop_action({"action": "list"})[0]
                    second = app.desktop_action({"action": "list"})[0]
                self.assertEqual(first["title"], info["title"])
                self.assertEqual(first["abstract"], info["abstract"])
                self.assertEqual(first["title_zh"], "英文学术论文示例")
                self.assertEqual(first, second)
                translate.assert_called_once_with([info["title"]])
