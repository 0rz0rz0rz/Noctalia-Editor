--!nonstrict
-- The panel: recent files and a note. A click opens the file in Noctalia Editor.

local files = require("./lib/files.luau")
local note = require("./lib/note.luau")

local MOST, WIDTH = 8, 46  -- files, characters of a line

local recent = {}
local found = true  -- the app
-- A new number makes a new input, the only way to change its text. It starts with the time, because Noctalia keeps the inputs when
-- it loads the plugin again, and one with an old text must not come back.
local field = noctalia.nowMs()
local render

local function radius(value)
  local scale = tonumber(noctalia.getSetting("shell.corner_radius_scale")) or 1
  return value * math.max(0, math.min(2, scale))
end

local function open(path)
  note.save()
  files.open(path)
  noctalia.togglePanel("0rz0rz0rz/noctalia-editor:main")
end

local function openNote()
  note.save()
  if note.path and not noctalia.fileExists(note.path) then noctalia.writeFile(note.path, "") end
  open(note.path)
end

-- Cut at whole characters. Names from other systems may be no valid UTF-8, and must not stop the panel.
local function short(text, most, fromEnd)
  local count = utf8.len(text)
  if not count then return (string.gsub(string.sub(text, 1, most), "[\128-\255]", "?")) end
  if count <= most then return text end
  if fromEnd then return "…" .. string.sub(text, utf8.offset(text, count - most + 2)) end
  return string.sub(text, 1, utf8.offset(text, most) - 1) .. "…"
end

local function place(path)
  local name = string.match(path, "[^/]+$") or path
  local folder = string.match(path, "^(.*)/") or ""
  local home = noctalia.expandPath("~")
  if folder == home or string.sub(folder, 1, #home + 1) == home .. "/" then folder = "~" .. string.sub(folder, #home + 1) end
  return short(name, 32), folder == "" and "/" or folder
end

local function iconButton(key, glyph, tooltip, enabled, onClick)
  return ui.button({ key = key, glyph = glyph, tooltip = noctalia.tr(tooltip), variant = "ghost", controlSize = "sm",
                     enabled = enabled, onClick = onClick })
end

local function smallButton(key, text, variant, onClick)
  return ui.button({ key = key, text = noctalia.tr(text), variant = variant, controlSize = "sm", onClick = onClick })
end

local function heading(key, text, buttons)
  local children = { ui.label({ text = noctalia.tr(text), fontSize = 13, fontWeight = "bold", color = "on_surface_variant", flexGrow = 1 }) }
  for _, button in ipairs(buttons) do table.insert(children, button) end
  return ui.row({ key = key, gap = 4, align = "center" }, children)
end

local function message(key, text, buttons)
  local children = { ui.label({ text = noctalia.tr(text), color = "on_surface_variant", fontSize = 13 }) }
  if buttons then table.insert(children, ui.row({ gap = 8, justify = "end" }, buttons)) end
  return ui.column({ key = key, padding = 14, gap = 10, radius = radius(12), fill = "surface_container" }, children)
end

local function list()
  local rows = {}
  for number = 1, math.min(MOST, #recent) do
    local path = recent[number]
    local name, folder = place(path)
    local room = WIDTH - (utf8.len(name) or #name)
    table.insert(rows, ui.button({ key = "file:" .. path, glyph = "file-text", text = name .. "   " .. short(folder, math.max(8, room), true), tooltip = folder .. "/" .. name,
                                   variant = "ghost", contentAlign = "start", controlSize = "sm", onClick = function() open(path) end }))
  end
  return ui.column({ key = "files", gap = 2 }, rows)
end

local function settle(mine)
  note.settle(mine)
  field = field + 1
  render()
end

render = function()
  local children = {
    ui.row({ key = "header", gap = 8, align = "center" }, {
      ui.label({ text = noctalia.tr("panel.title"), fontSize = 18, fontWeight = "bold", flexGrow = 1 }),
      iconButton("open", "external-link", "panel.open", found, function() open(nil) end),
      iconButton("settings", "settings", "panel.settings", true, function() noctalia.openSettings() end),
    }),
  }
  if not found then table.insert(children, message("missing", "panel.missing")) end
  table.insert(children, heading("recent", "panel.recent", {}))
  table.insert(children, #recent > 0 and list() or message("empty", "panel.no_recent"))

  local buttons = {}
  if note.emptied then
    table.insert(buttons, iconButton("back", "arrow-back-up", "panel.bring_back", true, function()
      note.change(note.emptied)
      note.emptied = nil
      field = field + 1
      render()
    end))
  end
  table.insert(buttons, iconButton("open_note", "external-link", "panel.open_note", note.path ~= nil, openNote))
  table.insert(children, heading("note", "panel.note", buttons))
  if note.conflict then
    table.insert(children, message("conflict", "panel.conflict", {
      smallButton("load", "panel.load", "outline", function() settle(false) end),
      smallButton("keep", "panel.keep", "primary", function() settle(true) end),
    }))
  end
  if note.failed or not note.path then table.insert(children, message("failed", "panel.not_saved")) end
  if note.large then
    table.insert(children, message("large", "panel.large"))
  elseif note.path then
    -- The column has the height: Noctalia makes the corners of an input rounder the higher its own height is, and they cut the text.
    table.insert(children, ui.column({ key = "note_box", height = 170 }, { ui.input({ key = "text:" .. field, value = note.text, placeholder = noctalia.tr("panel.placeholder"), multiline = true, flexGrow = 1,
      onChange = function(text)
        local before = note.emptied
        note.change(text)
        if (before == nil) ~= (note.emptied == nil) then render() end
      end,
      onSubmit = function(text)
        note.change(text)
        note.save()
        render()
      end }) }))
  end
  panel.render(ui.column({ gap = 12 }, children))
end

function onOpen()
  found = files.installed()
  recent = {}
  for _, path in ipairs(files.recent()) do
    if path ~= note.path then table.insert(recent, path) end  -- it has its own place below
  end
  if note.load() then field = field + 1 end
  render()
  panel.setWantsSecondTicks(true)
end

function update()
  local conflict, failed = note.conflict, note.failed
  if note.tick() and (note.conflict ~= conflict or note.failed ~= failed) then render() end
end

function onClose()
  note.save()
end

function onExit()
  note.save()
end
