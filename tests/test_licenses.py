"""Everything the app imports, and everything the AppImage bundles, must have been checked and be in THIRD-PARTY.md."""

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "noctalia-editor-app"
NOTICE = (ROOT / "appimage" / "licenses" / "THIRD-PARTY.md").read_text(encoding="utf-8")
BUILD = (ROOT / "appimage" / "build-appimage.sh").read_text(encoding="utf-8")
# import name: (name in THIRD-PARTY.md, package)
CHECKED = {
    "PySide6": ("PySide6 and Shiboken6", "PySide6-Essentials"),
    "pygments": ("Pygments", "pygments"),
    "markdown_it": ("markdown-it-py", "markdown-it-py"),
    "charset_normalizer": ("charset-normalizer", "charset-normalizer"),
}
QT_MODULES = {"QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtDBus"}  # those that prune-qt.py keeps; all LGPL


def imports(path):
    """The full names of everything a file imports."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (name.name for name in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
            if node.module == "PySide6":
                yield from (f"PySide6.{name.name}" for name in node.names)


class LicenseTests(unittest.TestCase):
    def test_the_app_imports_only_checked_packages(self):
        own = {path.stem for path in APP.rglob("*.py")}
        for path in APP.rglob("*.py"):
            for name in imports(path):
                top = name.split(".")[0]
                if top in own or top in sys.stdlib_module_names:
                    continue
                self.assertIn(top, CHECKED, f"{path.name} imports {top}: check its license, then add it to THIRD-PARTY.md and here")
                if top == "PySide6" and "." in name:
                    self.assertIn(name.split(".")[1], QT_MODULES, f"{path.name}: is {name} LGPL, and is it in the AppImage?")

    def test_no_gpl_only_modules_of_python(self):
        for path in APP.rglob("*.py"):
            self.assertFalse({"readline", "dbm.gnu", "_gdbm"} & set(imports(path)), path.name)

    def test_every_bundled_package_is_in_the_notice_with_its_version(self):
        lines = (ROOT / "appimage" / "requirements.txt").read_text(encoding="utf-8").splitlines()
        lock = (ROOT / "appimage" / "requirements.lock").read_text(encoding="utf-8")
        wanted = [line.split("==") for line in lines if line and not line.startswith("#")]
        names = {package.lower(): title for title, package in CHECKED.values()} | {"mdurl": "mdurl"}
        for package, version in wanted:
            self.assertIn(package.lower(), names, "not checked")
            self.assertRegex(NOTICE, rf"\| {re.escape(names[package.lower()])} \| {re.escape(version)} \|")
            self.assertIn(f"{package}=={version} ", lock)
            self.assertIn(package.lower().replace("-", "_") + "-*)", BUILD.replace("|", ")\n").replace(")\n", ")\n"))
        locked = re.findall(r"^([A-Za-z0-9-]+)==", lock, re.M)
        self.assertEqual({name.lower() for name in locked}, {name.lower() for name, _ in wanted} | {"shiboken6"})

    def test_every_text_named_in_the_notice_is_there_or_copied_by_the_build(self):
        for name in re.findall(r"`([\w./-]+\.txt)`", NOTICE):
            self.assertTrue((ROOT / "appimage" / "licenses" / name).exists() or f'"$licenses/{name}"' in BUILD, name)


if __name__ == "__main__":
    unittest.main()
