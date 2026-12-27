# Surface Tools 詳細說明

[English](guide.md) · [回到 README](../README.zh-TW.md)

## 指令

`surface-tools help` 或 `surface-tools help 指令` 會用 Omarchy 選的語言顯示同樣的說明。

| 指令 | 作用 |
|---|---|
| `doctor` | 檢查觸控、筆、感測器、鍵盤拆裝偵測、防掌觸、前後鏡頭和麥克風；有用臉部解鎖時，也會打開紅外線鏡頭試一下（面板的診斷不會打開） |
| `status [--json] [項目]` | 面板上的所有狀態 |
| `fix list\|show\|apply\|revert [名稱]` | `accelerometer`：讓畫面跟著感測器轉。`palm`：寫字時忽略手掌。`fix apply microphone` 取消靜音；`fix apply cameras` 讓 WirePlumber 重新尋找前後鏡頭，聲音會中斷一下 |
| `rotate normal\|left\|right\|inverted\|cw\|ccw\|lock` | 旋轉畫面、觸控和筆，並鎖定 |
| `rotate auto` | 解除鎖定 |
| `tablet auto\|on\|off` | 跟著鍵盤切換，或強制開關平板模式 |
| `keyboard show\|hide\|toggle` | 螢幕鍵盤 |
| `brightness auto\|manual\|forget` | 亮度跟著環境光、手動，或忘記學到的偏好 |
| `dictation on\|superwhisper\|off` | Omarchy 的聽寫按鍵要用哪個：我們的服務、轉成繁體的 Superwhisper，或原本的 Superwhisper |
| `dictation start\|stop\|toggle\|cancel` | 錄音，並貼上文字 |
| `dictation enter` | 按 Enter，給筆的按鈕用：錄音中會先結束，等文字貼上 |
| `dictation window` | 聽寫紀錄、詞彙和設定 |
| `dictation again`、`history`、`import` | 再貼一次上一段；列出全部；匯入 Superwhisper 的紀錄 |
| `dictation transcribe 檔案` | 把聲音或影片檔轉成文字 |
| `dictation words` | 用編輯器開啟詞彙檔 |
| `face install\|enroll\|test\|remove\|uninstall` | 用紅外線鏡頭登記你的臉、測試、忘記，或移除整個功能 |
| `face lock on\|off` | 用臉打開鎖定畫面 |
| `pair pen\|keyboard\|forget-pen` | 執行 Omarchy 自己的配對工具 |
| `power limit on\|off\|once`、`power profile 名稱` | 充電上限和效能模式 |
| `power refresh on\|off` | 用電池時降到 60 Hz |

## 旋轉

`surface-tools.service` 只在平板狀態下旋轉畫面，也只在這時讀加速度計，因為一直讀會讓感測器的處理器無法休眠。
接上鍵盤後，畫面會轉正並解除鎖定。不要同時執行其他自動旋轉的工具。

接外接螢幕時，內建螢幕的位置不變，所以直放時可能會和排在下方的螢幕重疊。

怎麼偵測鍵盤和感測器、以前出過什麼問題、怎麼看紀錄，都寫在 [rotation.md](rotation.md)。

## 螢幕鍵盤

平板模式下，點文字欄位就會出現，離開欄位就收起來。注音是新酷音（fcitx5-chewing）的標準排列，候選字在按鍵上方。
`中`／`英` 切換輸入法。Ctrl、Alt 和 Super 會等到下一個按鍵，所以先按 Super 再按 Enter 就能開終端機。
空白鍵右邊的按鍵會叫出或收起下拉終端機，和 Super + ` 相同。

它只在平板狀態或鍵盤開啟時，使用 fcitx5 的螢幕鍵盤介面，所以不能和其他使用同一介面的螢幕鍵盤並存。

鎖定畫面上，平板狀態時鍵盤會一直顯示，但只能輸入：沒有注音、Ctrl、Alt 和 Super。Omarchy 的鎖定畫面沒有被修改，
是用 Hyprland 的 `above_lock` 規則把鍵盤放到它上面；你的任何程式只要把圖層取名為 `surface-tools-keyboard`，
也會得到同樣的位置。bar 上必須有我們的圖示，因為 Omarchy 是透過它告訴外掛畫面已鎖定。

開機時的磁碟密碼和 Omarchy 的選單不能用這個鍵盤輸入。

更新後如果 `plugin/` 多了檔案，請執行 `omarchy restart shell`。

## 手寫筆的按鈕

配對好的 Slim Pen，按鈕會送出 Super 加上 F20（短按）、F19（按兩下）或 F18（長按），在 Hyprland 裡是 `code:198`、
`197` 和 `196`。要做什麼由你的 `~/.config/hypr/bindings.lua` 決定。面板開著時，Hyprland 的 Lua 裡
`surface_tools_card` 會是 true，所以可以讓短按先關閉面板，沒開面板時才開始聽寫：

```lua
o.bind("SUPER + code:196", "Surface Tools", "omarchy-shell -q shell toggle omarchy-surface-x1e-tools")
o.bind("SUPER + code:198", "關閉 Surface Tools，或開始聽寫", function()
  if surface_tools_card then
    surface_tools_card = false
    hl.exec_cmd("omarchy-shell -q shell hide omarchy-surface-x1e-tools")
  else
    hl.exec_cmd("omarchy-dictation toggle")
  end
end)
```

## 亮度和更新率

`surface-tools brightness auto` 讓亮度跟著環境光。它從你目前的亮度開始學：手動調整後停 3 秒，
以後遇到同樣的光線就用這個亮度。光線變強時不會反而變暗。`manual` 停用，`forget` 忘記學到的內容
（`~/.local/state/surface-tools/brightness.json`）。只有螢幕亮著時才會使用光線感測器。

`surface-tools power refresh on` 在用電池時降到 60 Hz，接上電源就恢復。它只改當下的設定，不會動到你在 Omarchy 選的更新率。
兩個功能預設都關閉，面板上也能開：亮度在首頁，更新率在電池那一頁。

## 聽寫

```bash
surface-tools dictation install
```

也可以從面板的聽寫頁安裝，`install.sh` 不會自動安裝。它會下載語音模型（1.5 GB）並編譯辨識引擎，
放在 `~/.local/share/surface-tools`，然後接手 Omarchy 的聽寫按鍵。中斷的話，下次會從停下的地方繼續下載。

按住右 Alt 說話，或按 Alt+空白鍵開始、再按一次結束；Escape 放棄這次錄音。文字會貼到游標的位置，
用台灣的字、詞和標點。全部在這台電腦上處理，麥克風只在錄音時開啟。
麥克風靜音時不會錄音，畫面上會直接提醒。

錄音時，會收到文字的視窗邊緣會發光，隨你的聲音變化；轉成文字時光會轉得更快。

`surface-tools-dictation.service` 用 CPU 執行 Qwen3-ASR 1.7B。Silero VAD 會同時判斷有沒有人說話：
安靜的部分不會送進模型，避免它編出沒說過的話；長的聽寫會在停頓處分段處理，所以最後只需要等最後一段。

`~/.config/surface-tools/words.txt` 放人名和專有名詞，一行一個；`聽到的 => 正確的` 會直接取代還是聽錯的字。

紀錄存在 `~/.local/state/surface-tools`：文字在 `dictations.db`（SQLite），聲音在 `sound/`（FLAC，每分鐘約 1 MB）。
面板的「聽寫設定」可以搜尋、播放、修改、刪除和匯入錄音，也能設定保留多少，預設 5000 筆。
那個視窗是一個網頁，只在開啟時由這台電腦的 127.0.0.1 提供，每次使用新的金鑰，其他網站讀不到。

有安裝 Superwhisper 的話，`surface-tools dictation superwhisper` 可以切回去。它輸出簡體，所以我們會轉成繁體再貼上；
`dictation off` 則完全不介入。

## 臉部辨識（實驗性）

```bash
surface-tools face install   # 編譯辨識核心，會詢問密碼
surface-tools face enroll    # 開啟視窗，照提示做
```

`face enroll` 會從幾個角度記錄 20 組特徵，最多可以登記三種樣子，例如戴眼鏡和不戴眼鏡。存下的是數字，不是照片，
放在只有 root 能讀的 `/var/lib/surface-tools/face`；除了磁碟本身的加密，沒有另外加密。

辨識核心（`face/`，C++）以 root 執行，因為紅外線補光燈和存下的特徵都屬於 root；視窗只收到要顯示的畫面。
YuNet 找臉，SFace 比對，相似度達到 0.6 才算是你（SFace 作者用的是 0.363）。`--numbers` 會印出測量的數據。

### 鎖定畫面

`surface-tools face lock on` 開啟，`off` 關閉，面板的設定頁也可以切換，預設關閉。
**這是實驗功能：紙本照片只簡單試過一次，沒有被認成本人；還沒有人測過別人的臉能不能打開。** 密碼隨時都能用；`sudo` 和磁碟解鎖只接受密碼。

Omarchy 的鎖定畫面沒有被修改。它本來就有給指紋用的第二種解鎖方式，我們借用這條路，所以鎖定畫面上顯示的是指紋，
其實是臉。如果已經設定了真的指紋辨識器，它會拒絕啟用。

鏡頭只在鎖定畫面亮著時開啟。停手 2 秒後碰一下電腦，或鎖定 10 秒後，才會開始辨識，因為剛鎖定時你還坐在前面。
認不出五次之後，就必須輸入密碼。

## 測試

```bash
tests/run                # 全部單元測試，同時執行
tests/clean_install 資料夾 # 在沙盒裡用全新帳號安裝和移除；加上 added 就從 omarchy plugin add 開始
tests/card               # 點面板，搭配反應很慢的假機器
tests/tiles 資料夾        # 拍面板的樣子，再實際點擊和拖曳
                         # SAMPLE=en 或 SAMPLE=zh-TW 用假資料拍這個 repo 的圖片
tests/look 資料夾         # 拍面板每一頁和螢幕鍵盤
tests/lock 資料夾         # 在真的鎖定畫面上打字
tests/console 資料夾      # 鍵盤旁的視窗大小
tests/window 資料夾       # 操作聽寫紀錄視窗
tests/face_lock 資料夾    # 用臉打開鎖定畫面
tests/face_window 資料夾  # 拍臉部登記視窗
```

需要畫面的測試會在隱藏的工作區裡開另一個 Hyprland，不會動到你的桌面。
