"""The READMEs: links, anchors, and that versions, ids, keys, settings and packages match the code."""

import re
import tomllib
import unittest
from pathlib import Path

import sandbox
from sandbox import APP, ROOT

import preview

PLUGIN = tomllib.loads((ROOT / "noctalia-editor/plugin.toml").read_text())
READMES = [path for path in ROOT.rglob("*.md") if not {"cache", "dist", ".git"} & set(path.relative_to(ROOT).parts) and path.name != "prompt.md"]
REPO = "https://github.com/0rz0rz0rz/Noctalia-Editor"
HEADINGS = {
    "README.md": ["Setup", "Keys", "What happens to your files", "Problems", "Development", "License"],
    "noctalia-editor/README.md": ["Plugin", "Requirements", "Setup", "Usage", "Settings", "Problems", "Notes"],
}


def prose(path):
    """The text without its code blocks."""
    return re.sub(r"^ *```.*?^ *```", "", path.read_text(encoding="utf-8"), flags=re.S | re.M)


def anchors(path):
    used = {}
    titles = re.findall(r"^#+ (.+)$", prose(path), re.M)
    return {preview.slug(re.sub(r"[*`]|\[(.*?)\]\(.*?\)", r"\1", title), used) for title in titles} | set(re.findall(r'<a id="(.+?)"', prose(path)))


class ReadmeTests(unittest.TestCase):
    def test_links_and_anchors(self):
        for path in READMES:
            for address in re.findall(r'\]\(([^)\s]+)\)|(?:src|href)="([^"]+)"', prose(path)):
                address = "".join(address)
                with self.subTest(f"{path.relative_to(ROOT)}: {address}"):
                    if address.startswith(REPO + "#"):
                        self.assertIn(address.split("#")[1], anchors(ROOT / "README.md"))
                    elif not address.startswith("http"):
                        name, _, anchor = address.partition("#")
                        target = (path.parent / name).resolve() if name else path
                        self.assertTrue(target.exists())
                        if anchor:
                            self.assertIn(anchor, anchors(target))

    def test_headings(self):
        for name, wanted in HEADINGS.items():
            self.assertEqual(re.findall(r"^## (.+)$", prose(ROOT / name), re.M), wanted)

    def test_versions_and_names(self):
        main, plugin = (ROOT / "README.md").read_text(), (ROOT / "noctalia-editor/README.md").read_text()
        self.assertEqual(set(re.findall(r"Noctalia-Editor-(\d[\d.]*\d)-x86_64", main)), {PLUGIN["version"]})
        self.assertIn(f"| Version | `{PLUGIN['version']}` |", plugin)
        self.assertIn(f"(plugin API {PLUGIN['plugin_api']})", plugin)
        for text in (main, plugin):
            self.assertEqual(set(re.findall(r"0rz0rz0rz/noctalia-[a-z]+", text)), {PLUGIN["id"]})
        for dependency in PLUGIN["dependencies"]:
            self.assertIn(f"`{dependency}`", plugin)
        rows = re.findall(r"^\| `(\w+)` \| `(\w+)` \| `(.*?)` \|", plugin, re.M)
        self.assertEqual(rows, [(one["key"], one["type"], one["default"]) for one in PLUGIN["setting"]])

    def test_keys(self):
        """Every shortcut of the window is in the table, or belongs to the few that every program has."""
        import windows  # noqa: F401
        import window
        table = (ROOT / "README.md").read_text().split("## Keys")[1].split("## What")[0]
        listed = set(re.findall(r"`([^`]+)`", table))
        for name, keys in window.SHORTCUTS.items():
            if name not in ("cut", "copy", "paste", "select_all"):
                self.assertTrue(set(keys) & listed, name)

    def test_the_files_of_the_app_are_listed(self):
        text = (APP / "README.md").read_text()
        for path in APP.iterdir():
            if path.suffix in (".py", ".sh"):
                self.assertIn(f"`{path.name}`", text)
        for path in Path(__file__).parent.glob("test_*.py"):
            self.assertIn(f"`{path.name}`", (ROOT / "tests/README.md").read_text())

    def test_nothing_personal(self):
        for path in [*READMES, *APP.rglob("*.py"), *(ROOT / "tests").glob("*.py"), *(ROOT / "tools").iterdir()]:
            if path.is_file():
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"/home/(?!me\b)\w+/|@(?!latest)[\w-]+\.(?:me|com|de)\b", path)


if __name__ == "__main__":
    sandbox.run()
