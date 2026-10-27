import re
import unittest
from pathlib import Path

try:
    from client import task_icons
except ImportError:  # run from inside client/
    import task_icons

WEB = Path(__file__).resolve().parents[1] / "wol_app" / "static" / "js" / "task_icons.js"


class TaskIconTests(unittest.TestCase):
    def test_every_icon_draws(self):
        for name, (_, svg) in task_icons.ICONS.items():
            lines = task_icons.outlines(svg)
            self.assertTrue(lines and all(len(line) > 1 for line in lines), name)
            for line in lines:
                for x, y in line:
                    self.assertTrue(-1 <= x <= 25 and -1 <= y <= 25, name)

    @unittest.skipUnless(WEB.exists(), "web assets are not shipped with the agent")
    def test_matches_web_icons_and_colours(self):
        js = WEB.read_text(encoding="utf-8")
        web = dict(re.findall(r"^\s+(\w+):\s+\{label: \"[^\"]+\", svg: '([^']+)'\}", js, re.M))
        self.assertEqual(web, {name: svg for name, (_, svg) in task_icons.ICONS.items()})
        colours = re.findall(r"(\w+): \"[^\"]+\"", js[js.index("const colors"):js.index("const kindDefault")])
        self.assertEqual(colours, list(task_icons.COLORS))


if __name__ == "__main__":
    unittest.main()
