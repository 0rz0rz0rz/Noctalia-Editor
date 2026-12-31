"""The plugin's scripts on Luau, with a small stand-in for Noctalia. Needs `luau`; `noctalia plugins lint` runs if it is there."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "noctalia-editor"
NOCTALIA = r"""
local ran, shown, toggled, settings = {}, nil, 0, 0
local config, broken = "noctalia-editor", false
local listed = { files = { { path = "/home/me/notes/a.txt" }, { path = "/gone" }, { path = "/data/note.md" }, 5, { path = 1 }, { path = "/etc/\xff\xe4 odd" } } }
local disk = { ["/home/me/.local/share/noctalia-editor/recent.json"] = "json", ["/home/me/notes/a.txt"] = "a", ["/etc/\xff\xe4 odd"] = "b", ["/opt/Editor.AppImage"] = "x" }
noctalia = {
  getenv = function() return nil end,
  nowMs = function() return 1000 end,
  expandPath = function(path) return (string.gsub(path, "^~", "/home/me")) end,
  readFile = function(path) return disk[path] end,
  writeFile = function(path, text) if broken then return false, "full" end disk[path] = text return true end,
  renameFile = function(from, to) disk[to], disk[from] = disk[from], nil return true end,
  removeFile = function(path) disk[path] = nil return true end,
  pluginDataDir = function() return "/data" end,
  json = { decode = function() return listed end },
  fileExists = function(path) return disk[path] ~= nil end,
  commandExists = function(name) return name == "noctalia-editor" end,
  getConfig = function() return config end,
  getSetting = function() return 1.5 end,
  runAsync = function(arguments) table.insert(ran, table.concat(arguments, "|")) end,
  togglePanel = function() toggled = toggled + 1 end,
  openSettings = function() settings = settings + 1 end,
  tr = function(key) return key end,
}
ui = setmetatable({}, { __index = function(_, kind) return function(props, children) return { kind = kind, props = props, children = children } end end })
panel = { render = function(tree) shown = tree end, setWantsSecondTicks = function() end }
local function find(key, node)
  node = node or shown
  if node.props.key and string.find(node.props.key, key, 1, true) == 1 then return node end
  for _, child in ipairs(node.children or {}) do
    local hit = find(key, child)
    if hit then return hit end
  end
  return nil
end
local function same(found, wanted) assert(found == wanted, tostring(found) .. " is not " .. tostring(wanted)) end
"""
CHECKS = r"""
-- files
onOpen()
same(#files.recent(), 2)
assert(find("text:").props.key ~= "text:0" and find("text:").props.key ~= "text:1", "an input of an earlier run could come back")
same(find("text:").props.height, nil)  -- it would make the corners so round that they cut the text
same(find("missing"), nil)
same(find("file:/home/me/notes/a.txt").props.text, "a.txt   ~/notes")
assert(utf8.len(find("file:/etc/").props.text), "a broken name must become valid text")
find("file:/home/me/notes/a.txt").props.onClick()
same(ran[1], "setsid|-f|noctalia-editor|/home/me/notes/a.txt")
same(toggled, 1)
find("settings").props.onClick()
same(settings, 1)
same(short("äöüäöü", 4), "äöü…")
same(short("äöüxyz", 4, true), "…xyz")

-- the note: written after a second without a key, and when the panel closes
local function type_(text) find("text:").props.onChange(text) end
type_("a")
update()
same(disk["/data/note.md"], nil)
type_("ab")
update()
same(disk["/data/note.md"], nil)
update()
same(disk["/data/note.md"], "ab")
type_("abc")
onClose()
same(disk["/data/note.md"], "abc")
same(disk["/data/note.md.new"], nil)
type_("abcd")
onExit()
same(disk["/data/note.md"], "abcd")

-- another program changes it while the panel is closed: the new text is shown, in a new input
local before = find("text:").props.key
disk["/data/note.md"] = "from the app"
onOpen()
same(find("text:").props.value, "from the app")
assert(find("text:").props.key ~= before)

-- and while both change it: nothing is lost until the user decides, even over a restart of Noctalia
for _, mine in ipairs({ true, false }) do
  type_("mine")
  disk["/data/note.md"] = "theirs"
  update()
  update()
  assert(find("conflict"))
  same(disk["/data/note.md"], "theirs")
  same(disk["/data/note-unsaved.md"], "mine")
  type_("mine too")
  onClose()
  same(disk["/data/note-unsaved.md"], "mine too")
  onOpen()
  same(find("text:").props.value, "mine too")
  find(mine and "keep" or "load").props.onClick()
  same(find("conflict"), nil)
  same(find("text:").props.value, mine and "mine too" or "theirs")
  same(disk["/data/note.md"], mine and "mine too" or "theirs")
  same(disk["/data/note-unsaved.md"], nil)
end

-- deleting everything can be taken back, as long as the panel is open
type_("")
update()
update()
same(disk["/data/note.md"], "")
find("back").props.onClick()
same(find("text:").props.value, "theirs")
same(find("back"), nil)
onOpen()
same(find("file:/data/"), nil)
update()
update()
same(disk["/data/note.md"], "theirs")

-- a full disk is told, and the text goes out as soon as it can
broken = true
type_("later")
update()
update()
assert(find("failed"))
same(disk["/data/note.md"], "theirs")
broken = false
update()
update()
same(disk["/data/note.md"], "later")
same(find("failed"), nil)

-- too long
disk["/data/note.md"] = string.rep("x", 200000)
onOpen()
assert(find("large") and not find("text:"))
onClose()
same(#disk["/data/note.md"], 200000)
disk["/data/note.md"] = nil

-- without the app
listed, config = {}, "/opt/Editor.AppImage"
onOpen()
assert(find("empty") and not find("missing"))
config = "/opt/Gone.AppImage"
onOpen()
assert(find("missing") and find("open").props.enabled == false)
find("open_note").props.onClick()
same(ran[#ran], "setsid|-f|xdg-open|/data/note.md")
same(disk["/data/note.md"], "")
local count = #ran
files.open()
same(#ran, count)
print("ok")
"""


@unittest.skipUnless(shutil.which("luau"), "luau is not installed")
class PluginTests(unittest.TestCase):
    def test_panel(self):
        def library(name):
            return f"local {name} = (function()\n{(PLUGIN / 'lib' / (name + '.luau')).read_text()}\nend)()\n"
        panel = re.sub(r"local \w+ = require\(.*\)\n", "", (PLUGIN / "panel.luau").read_text())
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "test.luau")
            script.write_text(f"{NOCTALIA}\n{library('files')}{library('note')}{panel}\n{CHECKS}")
            result = subprocess.run(["luau", str(script)], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "ok"), result.stdout + result.stderr)


class ManifestTests(unittest.TestCase):
    def test_every_text_exists(self):
        texts = json.loads((PLUGIN / "translations" / "en.json").read_text())
        for source in (PLUGIN / "panel.luau", PLUGIN / "bar.luau", PLUGIN / "plugin.toml"):
            for key in re.findall(r'"((?:panel|bar|settings)\.[a-z_.]+)"', source.read_text()):
                if key.endswith(".luau"):
                    continue
                node = texts
                for part in key.rstrip(".").split("."):
                    node = node[part]

    def test_the_catalog_matches(self):
        sys.path.insert(0, str(PLUGIN.parent / "tools"))
        import catalog
        self.assertEqual(catalog.CATALOG.read_text(encoding="utf-8"), catalog.render(), "run tools/catalog.py")

    @unittest.skipUnless(shutil.which("noctalia"), "noctalia is not installed")
    def test_lint(self):
        result = subprocess.run(["noctalia", "plugins", "lint", str(PLUGIN)], capture_output=True, text=True)
        self.assertIn("0 errors, 0 warnings", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
