.pragma library

// Zhuyin on the standard (Dachen) layout, by the US key that types it.
var ZHUYIN = {
  "1": "ㄅ", "2": "ㄉ", "3": "ˇ", "4": "ˋ", "5": "ㄓ", "6": "ˊ", "7": "˙", "8": "ㄚ", "9": "ㄞ", "0": "ㄢ", "-": "ㄦ",
  "q": "ㄆ", "w": "ㄊ", "e": "ㄍ", "r": "ㄐ", "t": "ㄔ", "y": "ㄗ", "u": "ㄧ", "i": "ㄛ", "o": "ㄟ", "p": "ㄣ",
  "a": "ㄇ", "s": "ㄋ", "d": "ㄎ", "f": "ㄑ", "g": "ㄕ", "h": "ㄘ", "j": "ㄨ", "k": "ㄜ", "l": "ㄠ", ";": "ㄤ",
  "z": "ㄈ", "x": "ㄌ", "c": "ㄏ", "v": "ㄒ", "b": "ㄖ", "n": "ㄙ", "m": "ㄩ", ",": "ㄝ", ".": "ㄡ", "/": "ㄥ"
}

// What fcitx5-chewing writes for each of these, as tests/test_keyboard.py checks.
var PUNCTUATION = {
  "<": "，", ">": "。", "?": "？", "!": "！", ":": "：", "\"": "；", "'": "、", "[": "「", "]": "」", "{": "『", "}": "』",
  "(": "（", ")": "）", "_": "—", "~": "～", "\\": "＼", "|": "｜", "+": "＋", "=": "＝", "^": "︿", "&": "＆", "*": "＊"
}

// On the symbols page these go as keypad keys, or Zhuyin would take "1" for ㄅ.
var KEYPAD = {
  "0": "KP_0", "1": "KP_1", "2": "KP_2", "3": "KP_3", "4": "KP_4", "5": "KP_5", "6": "KP_6", "7": "KP_7", "8": "KP_8",
  "9": "KP_9", "-": "KP_Subtract", "+": "KP_Add", "*": "KP_Multiply", "/": "KP_Divide", ".": "KP_Decimal"
}

var UPPER = "~!@#$%^&*()_+{}|:\"<>?"
var LOWER = "`1234567890-=[]\\;',./"

function shifted(c) {
  var at = LOWER.indexOf(c)
  return at >= 0 ? UPPER[at] : c.toUpperCase()
}

function chars(text) {
  return text.split("").map(function(c) { return { type: "char", value: c, units: 1 } })
}
function key(value, label, units, repeats) {
  return { type: "key", value: value, label: label, units: units, repeats: repeats === true }
}
function action(value, label, units) { return { type: "action", value: value, label: label, units: units } }

var BOTTOM = [
  action("page", "", 1.5), action("ctrl", "Ctrl", 1), action("super", "󰖳", 1), action("alt", "Alt", 1),
  { type: "char", value: " ", units: 3 }, action("terminal", "󰆍", 1),
  key("Left", "←", 1, true), key("Down", "↓", 1, true), key("Up", "↑", 1, true), key("Right", "→", 1, true),
  action("hide", "󰌐", 1)
]

// Every row is 13.5 units wide.
var LETTERS = [
  chars("1234567890-=").concat([key("BackSpace", "󰁮", 1.5, true)]),
  [key("Tab", "Tab", 1.5)].concat(chars("qwertyuiop[]")),
  [action("im", "", 1)].concat(chars("asdfghjkl;'"), [key("Return", "󰌑", 1.5)]),
  [action("shift", "󰘶", 2)].concat(chars("zxcvbnm,./"), [action("shift", "󰘶", 1.5)]),
  BOTTOM
]
var SYMBOLS = [
  chars("!@#$%^&*()_+").concat([key("BackSpace", "󰁮", 1.5, true)]),
  [key("Escape", "Esc", 1.5)].concat(chars("<>?:\"'[]{}~`")),
  [action("im", "", 1)].concat(chars("1234567890="), [key("Return", "󰌑", 1.5)]),
  [key("Home", "Home", 1.75), key("End", "End", 1.75), key("Delete", "Del", 2, true)].concat(chars("-+*/.=\\|")),
  BOTTOM
]

function rows(symbols) { return symbols ? SYMBOLS : LETTERS }
