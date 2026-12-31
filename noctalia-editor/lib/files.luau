--!nonstrict
-- Finds the recent files and opens files in the app.

local M = {}

function M.recent()
  local base = noctalia.getenv("XDG_DATA_HOME")
  if not base or base == "" then base = noctalia.expandPath("~/.local/share") end
  local text = noctalia.readFile(base .. "/noctalia-editor/recent.json")
  local stored = text and noctalia.json.decode(text)
  local found = {}
  if type(stored) == "table" and type(stored.files) == "table" then
    for _, entry in ipairs(stored.files) do
      if type(entry) == "table" and type(entry.path) == "string" and noctalia.fileExists(entry.path) then
        table.insert(found, entry.path)
      end
    end
  end
  return found
end

local function command()
  local text = noctalia.getConfig("command")
  if type(text) ~= "string" or text == "" then text = "noctalia-editor" end
  return noctalia.expandPath(text)
end

function M.installed()
  local name = command()
  if string.find(name, "/", 1, true) then return noctalia.fileExists(name) end
  return noctalia.commandExists(name)
end

-- Without the app, a file opens in the default one.
-- setsid: the app stays open when Noctalia restarts, and is none of the few commands a plugin may run at a time.
function M.open(path)
  local installed = M.installed()
  if not installed and not path then return end
  local arguments = { "setsid", "-f", installed and command() or "xdg-open" }
  if path then table.insert(arguments, path) end
  noctalia.runAsync(arguments)
end

return M
