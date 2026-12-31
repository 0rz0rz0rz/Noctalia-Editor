--!nonstrict
-- Bar widget. Click: the panel. Right click: the app, or the panel if it is not installed.

local files = require("./lib/files.luau")

barWidget.setGlyph("file-pencil")
barWidget.setTooltip(noctalia.tr("bar.tooltip"))
local PANEL = "0rz0rz0rz/noctalia-editor:main"

function onClick()
  noctalia.togglePanel(PANEL)
end

function onRightClick()
  if files.installed() then files.open() else noctalia.togglePanel(PANEL) end
end
