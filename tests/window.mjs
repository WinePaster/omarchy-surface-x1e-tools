import { appendFileSync, readFileSync, writeFileSync } from "node:fs"
const [port, url, out, words] = process.argv.slice(2)
const pages = await (await fetch(`http://127.0.0.1:${port}/json`)).json()
const socket = new WebSocket(pages.find(page => page.type === "page").webSocketDebuggerUrl)
await new Promise(resolve => socket.onopen = resolve)
const waiting = new Map(), problems = []
let last = 0
socket.onmessage = ({ data }) => {
  const message = JSON.parse(data)
  if (message.id) { waiting.get(message.id)(message); waiting.delete(message.id) }
  if (message.method === "Runtime.exceptionThrown") problems.push(message.params.exceptionDetails.exception?.description)
  // Refusing a bad word is an answer with status 400, which the browser logs too.
  if (message.method === "Log.entryAdded" && message.params.entry.level === "error" && !message.params.entry.url.endsWith("/api/words")) problems.push(message.params.entry.text + " " + message.params.entry.url)
}
const send = (method, params = {}) => new Promise(resolve => { waiting.set(++last, resolve); socket.send(JSON.stringify({ id: last, method, params })) })
const run = async expression => {
  const { result } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true, userGesture: true })
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception.description)
  return result.result.value
}
let failed = 0
async function check(name, expression, want = true) {
  let got
  for (let i = 0; i < 50; i++) {
    got = await run(expression)
    if (JSON.stringify(got) === JSON.stringify(want)) return console.log("ok   ", name)
    await new Promise(resolve => setTimeout(resolve, 100))
  }
  failed = 1
  console.log("FAIL ", name, "- got", JSON.stringify(got))
}
const picture = async name => writeFileSync(`${out}/${name}.png`, Buffer.from((await send("Page.captureScreenshot")).result.data, "base64"))
async function press(text, within = "document") {
  for (let i = 0; i < 50; i++) {
    if (await run(`(() => { const found = [...(${within}?.querySelectorAll("button") ?? [])].find(b => b.textContent === ${JSON.stringify(text)} && b.offsetParent && !b.disabled); found?.click(); return !!found })()`)) return
    await new Promise(resolve => setTimeout(resolve, 50))
  }
  throw new Error(`no button to press: ${text}: ` + await run(`JSON.stringify([...(${within}?.querySelectorAll("button") ?? [])].map(b => [b.textContent, b.disabled, !!b.offsetParent]))`))
}
const type = async (selector, text) => { await run(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); e.focus(); e.select() })()`); await send("Input.insertText", { text }) }
const first = `document.querySelector("article")`

for (const domain of ["Runtime", "Log", "Page"]) await send(domain + ".enable")
await send("Page.bringToFront")
await send("Emulation.setFocusEmulationEnabled", { enabled: true })
await send("Page.navigate", { url })
await check("a page of the newest", `document.querySelectorAll("article").length`, 20)
await check("the key left the address", `location.pathname + location.search`, "/dictations")
await check("texts are not markup", `document.querySelector("article b") === null && ${first}.textContent.includes("<b>Surface</b>")`)
await picture("history")
const turner = `[...document.querySelectorAll("footer button, footer span")].map(b => b.ariaCurrent ? "[" + b.textContent + "]" : b.textContent).join(" ")`
await check("four pages", turner, "‹ [1] 2 3 4 ›")
await press("4")
await check("the last has the rest", `[document.querySelectorAll("article").length, ${turner}, document.querySelector("footer button:last-child").disabled, scrollY]`, [3, "‹ 1 2 3 [4] ›", true, 0])
await press("‹")
await check("one back", turner, "‹ 1 2 [3] 4 ›")
await press("1")
await check("the first again", `${first}.textContent.includes("Surface")`)
await check("many pages", `(() => { const old = [page, pages]; const seen = [[1, 9], [5, 9], [9, 9], [4, 9]].map(now => { [page, pages] = now; turner(); return ${turner} }); [page, pages] = old; turner(); return seen })()`,
  ["‹ [1] 2 … 9 ›", "‹ 1 … 4 [5] 6 … 9 ›", "‹ 1 … 8 [9] ›", "‹ 1 2 3 [4] 5 … 9 ›"])

await press("播放", first)
await check("it plays", `(() => { const a = document.querySelector("audio"); return !!a && !a.paused && a.duration > 4.9 && a.currentTime > 0.2 })()`)
await run(`document.querySelector("audio").currentTime = 3`)
await check("and jumps", `document.querySelector("audio").currentTime >= 3`)

await press("修改", first)
await type("article textarea", "今天下午三點要開會，請幫我準備 <b>Surface</b> 的報告。")
await picture("history-edit")
await press("儲存", first)
await check("corrected", `${first}.textContent.includes("要開會") && ${first}.textContent.includes("已修改")`)
await check("the rule it offers", `[...document.querySelectorAll(".rule input")].map(i => i.value)`, ["開慧", "開會"])
await new Promise(resolve => setTimeout(resolve, 600))
await check("it is still offered after the refresh", `document.querySelectorAll(".rule").length`, 1)
await picture("history-rule")
await press("加入詞彙", first)
await check("the rule is taken", `document.querySelectorAll(".rule").length`, 0)
const written = readFileSync(words, "utf8")
if (written !== "Omarchy\n開慧 => 開會\n") { failed = 1; console.log("FAIL  the words:", written) } else console.log("ok    the words")
await check("differences", `[["用 commt 提交","用 commit 提交"],["我在家","我再家"],["一樣","一樣"],["好。","好"],["叫 Omachi 的","叫 Omarchy 的"]].map(([a, b]) => { const d = difference(a, b); return d && d.heard + ">" + d.meant })`,
  ["commt>commit", "我在>我再", null, null, "Omachi>Omarchy"])

await type("#search", "commit daemon")
await check("search", `[document.querySelectorAll("article").length, document.querySelector("#count").textContent]`, [1, "1 筆"])
await type("#search", "沒有這個")
await check("nothing found", `document.querySelector("#empty").textContent`, "找不到符合的紀錄")
await run(`(() => { const s = document.querySelector("#search"); s.value = "較早"; s.oninput() })()`)
await check("search pages", `document.querySelector("#count").textContent`, "60 筆")

await press("選取")
await run(`[...document.querySelectorAll("article input")].slice(0, 2).forEach(box => box.click())`)
await check("two are picked", `document.querySelector("#picked").textContent`, "已選 2 筆")
await press("2")
await check("the second page", turner, "‹ 1 [2] 3 ›")
await run(`document.querySelector("article input").click()`)
await check("picked on two pages", `document.querySelector("#picked").textContent`, "已選 3 筆")
await run(`document.querySelector("article input").click()`)
await press("1")
await check("back on the first", turner, "‹ [1] 2 3 ›")
await check("still picked", `[...document.querySelectorAll("article input")].filter(box => box.checked).length`, 2)
await picture("history-select")
await press("刪除", `document.querySelector("#picking")`)
await check("it asks", `document.querySelector("#sure").open`)
await press("取消", `document.querySelector("#sure")`)
await check("no is no", `[document.querySelector("#sure").open, document.querySelector("#count").textContent]`, [false, "60 筆"])
await press("刪除", `document.querySelector("#picking")`)
await press("刪除", `document.querySelector("#sure")`)
await check("deleted", `document.querySelector("#count").textContent`, "58 筆")

await press("詞彙")
const listed = `[...document.querySelectorAll(".word")].map(word => word.querySelector("span")?.textContent)`
await check("the words", listed, ["Omarchy", "開慧 → 開會"])
await check("nothing of the history", `[document.querySelector("#tools"), document.querySelector("#picking"), document.querySelector("footer"), document.querySelector("#list")].some(e => e.offsetParent)`, false)
await type("#term", "Hyprland")
await press("加入", `document.querySelector("#newTerm")`)
await type("#heard", "嗯嗯")
await press("加入", `document.querySelector("#newRule")`)
await check("added", listed, ["Omarchy", "Hyprland", "開慧 → 開會", "嗯嗯 → ∅"])
await press("修改", `document.querySelector("#terms")`)
await type("#terms input", "Omarchy 4")
await picture("words")
await press("儲存", `document.querySelector("#terms")`)
await check("changed", listed, ["Omarchy 4", "Hyprland", "開慧 → 開會", "嗯嗯 → ∅"])
await press("刪除", `document.querySelector("#rules")`)
await check("dropped", listed, ["Omarchy 4", "Hyprland", "嗯嗯 → ∅"])
await type("#term", "# x")
await press("加入", `document.querySelector("#newTerm")`)
await check("a bad word is refused", `document.querySelector("#note").textContent`, "這個詞不能用")
appendFileSync(words, "Tauri\n")
await check("a change to the file shows", listed, ["Omarchy 4", "Hyprland", "Tauri", "嗯嗯 → ∅"])

await press("設定")
await check("settings", `document.querySelector("#keep_count").value`, "5000")
await check("the model", `/^Qwen3-ASR 1.7B · .*安裝$/.test(document.querySelector("#model").textContent)`, true)
await picture("history-settings")
await type("#keep_count", "10")
await press("儲存", `document.querySelector("#settings")`)
await check("it says what would go", `document.querySelector("#question").textContent.includes("51")`)
await press("刪除", `document.querySelector("#sure")`)
await press("歷史紀錄")
await run(`(() => { const s = document.querySelector("#search"); s.value = ""; s.oninput() })()`)
await check("ten are left", `document.querySelector("#count").textContent`, "10 筆")
await press("設定")
await press("清除全部紀錄")
await check("it asks about all", `document.querySelector("#question").textContent.includes("10")`)
await press("刪除", `document.querySelector("#sure")`)
await press("歷史紀錄")
await check("empty", `document.querySelector("#empty").textContent`, "還沒有紀錄")
if (problems.length) { failed = 1; console.log("FAIL  errors in the page:", problems) }
process.exit(failed)
