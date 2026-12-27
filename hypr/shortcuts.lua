-- Loaded by Omarchy while surface-tools is its dictation backend; Omarchy binds the other keys.
-- The glow around the window fades by itself.
hl.layer_rule({ match = { namespace = "^surface-tools-dictation$" }, no_anim = true, animation = "none" })

-- Escape drops a recording, and still reaches the application.
local recording = os.getenv("XDG_RUNTIME_DIR") .. "/surface-tools/recording"

hl.bind("Escape", function()
  local file = io.open(recording, "r")
  if file then
    file:close()
    hl.exec_cmd("omarchy-dictation-surface-tools cancel")
  end
end, { description = "Surface Tools: drop the dictation", non_consuming = true, ignore_mods = true })
