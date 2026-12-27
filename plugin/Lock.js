.pragma library
// Shared by the plugin's parts. Omarchy tells its bar whether the session is locked, and through
// it our icon, but not a plugin's service; the icon passes it on here.

var locked = false
var listener = null

function set(value) {
  locked = value
  if (listener) listener(value)
}
