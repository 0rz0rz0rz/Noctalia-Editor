--!nonstrict
-- The note: one text file that the panel and any editor can change. Nothing typed gets lost: while the file has changes from
-- elsewhere that the user has not seen, the text of the panel goes into a second file.

local M = {}

local LARGEST = 100000  -- bytes; more is for the app
local folder = noctalia.pluginDataDir()

M.path = folder and folder .. "/note.md" or nil
M.text = ""          -- what the panel shows
M.conflict = false   -- the file is another one than the panel has read
M.large = false
M.failed = false     -- the last write did not work
M.emptied = nil      -- the text before everything was deleted

local waiting = folder and folder .. "/note-unsaved.md" or nil
local known = ""     -- what the file had when it was read or written here
local dirty, resting = false, false

local function read(path)
  return noctalia.fileExists(path) and noctalia.readFile(path) or nil
end

-- First beside it, then renamed, so a crash leaves the old or the new text, never half of it.
local function write(path, text)
  local temporary = path .. ".new"
  return noctalia.writeFile(temporary, text) and noctalia.renameFile(temporary, path)
end

-- Returns whether the text is another one than before.
function M.load()
  if not M.path or dirty then return false end
  local before = M.text
  known = read(M.path) or ""
  M.large = #known > LARGEST
  local kept = read(waiting)
  M.conflict = kept ~= nil and kept ~= known
  M.text = M.large and "" or M.conflict and kept or known
  M.emptied = nil
  return M.text ~= before
end

function M.change(text)
  if text == M.text or M.large then return end
  if text == "" and #M.text > 0 then M.emptied = M.text elseif text ~= "" then M.emptied = nil end
  M.text, dirty, resting = text, true, false
end

function M.save()
  if not M.path or not dirty then return end
  if not M.conflict then
    local now = read(M.path) or ""
    if now ~= known and now ~= M.text then M.conflict = true end
  end
  M.failed = not write(M.conflict and waiting or M.path, M.text)
  if M.failed then return end
  dirty = false
  if not M.conflict then known = M.text end
end

-- Once per second: writes as soon as nothing was typed for a moment. Returns whether something was written.
function M.tick()
  if not dirty then return false end
  if not resting then
    resting = true
    return false
  end
  M.save()
  return true
end

-- The answer to a conflict: the text of the panel, or the one in the file.
function M.settle(mine)
  if mine then
    M.failed = not write(M.path, M.text)
    if M.failed then return end
  end
  noctalia.removeFile(waiting)
  dirty, M.conflict = false, false
  M.load()
end

return M
