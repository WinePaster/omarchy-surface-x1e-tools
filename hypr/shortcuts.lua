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

-- "dictation enter" presses it through this. Sent to the window, so that keys held down do not
-- mix with it, and in two halves, as Omarchy does for its clipboard keys.
function o.surface_tools_enter()
  hl.dispatch(hl.dsp.send_key_state({ mods = "", key = "Return", state = "down" }))
  hl.timer(function()
    hl.dispatch(hl.dsp.send_key_state({ mods = "", key = "Return", state = "up" }))
  end, { timeout = 50, type = "oneshot" })
end
