import json
import tempfile
import unittest
from pathlib import Path

import wrapped
from config import Ctx, parse_tz


class ExportTest(unittest.TestCase):
    def ctx(self):
        return Ctx(year=2026, login="tester", name="Тест", tz=parse_tz("Europe/Moscow"),
                   data_dir=Path(tempfile.mkdtemp()), demo=True)

    def test_demo_export_is_impersonal(self):
        out = Path(tempfile.mkdtemp()) / "demo.html"
        wrapped.export_html(self.ctx(), out)
        html = out.read_text(encoding="utf-8")
        self.assertIn("Аня", html)
        self.assertIn("Скачать все слайды (ZIP)", html)
        self.assertNotIn("<script src=", html)
        for script in wrapped.SCRIPTS:
            self.assertIn((wrapped.SITE / script).read_text(), html)
        self.assertNotIn("tester", html)
        self.assertNotIn("WRAPPED_LIVE = true", html)
        self.assertNotIn("src=\"data.js\"", html)

    def test_data_js_escapes_script_close(self):
        ctx = self.ctx()
        text = wrapped.write_data_js(ctx, {"name": "</script><b>x"})
        self.assertNotIn("</script>", text)


if __name__ == "__main__":
    unittest.main()
