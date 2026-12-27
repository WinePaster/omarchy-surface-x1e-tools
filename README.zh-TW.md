# Surface Tools

[English](README.md)

讓 Surface Pro 11 在 [Omarchy](https://omarchy.org) 上用起來更順手：平板模式、注音螢幕鍵盤、跟著環境光的亮度、
不上傳的語音聽寫，全部放在 bar 上的一張卡片裡。

![面板：首頁、電源和聽寫](docs/pictures/card.zh-TW.webp)

> [!WARNING]
> **臉部解鎖是實驗功能。** 紙本照片只簡單試過一次，沒有被認成本人；還沒有人測過別人的臉能不能打開鎖定畫面。它預設關閉，密碼隨時都能用。
> 在意安全的話，請不要開啟。

## 功能

- **注音螢幕鍵盤**：點文字欄位就會出現。輸入法切到新酷音時是標準注音排列，選字列在上方；切到英文就變成英文鍵盤。
  鎖定畫面上也能打字（只有英文）。
- **台灣用語的聽寫**：按住右 Alt 說話，文字就貼到游標的位置，用的是台灣的字、詞和標點，中英夾雜也可以。
  語音模型在這台電腦上執行，不會上傳。
- **平板模式**：拆下鍵盤，畫面、觸控和筆會跟著機身轉；裝回去就恢復正向。
- **亮度**：跟著環境光，並從你每次手動調整學習。
- **電池**：充電上限、效能模式，用電池時降到 60 Hz。
- **筆和鍵盤**：配對、看電量，寫字時不會被手掌誤觸。
- **診斷**：告訴你哪裡沒有正常運作，並提供修復。

![注音螢幕鍵盤](docs/pictures/keyboard.zh-TW.webp)

面板和指令有繁體中文和英文，跟著 Omarchy 的語言設定。

## 需求

- **OLED 螢幕的 Surface Pro 11**（Snapdragon X Elite）。其他機型會拒絕執行：LCD 版的觸控晶片不同，還沒有人測過。
- **Omarchy**，以及它為這台電腦準備的 Surface 套件。
- 聽寫的語音模型要 1.5 GB，臉部解鎖要下載 64 MB。兩個都可以不裝。

目前只在一台電腦上用過，歡迎回報你的使用情況。

## 安裝

```bash
omarchy plugin add https://github.com/WinePaster/omarchy-surface-x1e-tools --enable
```

接著打開 bar 上的面板，按**完成安裝**。Omarchy 只會加入外掛，這一步才會裝上指令和服務。
也可以自己選資料夾，一次裝好：

```bash
git clone https://github.com/WinePaster/omarchy-surface-x1e-tools
cd omarchy-surface-x1e-tools && ./install.sh
```

`install.sh` 會從你的家目錄連結到這個資料夾，並啟動一個使用者服務，所以請保留這個資料夾。`surface-tools doctor` 會說明還有什麼要處理。
聽寫和臉部解鎖需要時再從面板安裝。

更新：在那個資料夾執行 `git pull && ./install.sh`。用 Omarchy 加入的，資料夾是
`~/.config/omarchy/plugins/omarchy-surface-x1e-tools`；先執行 `omarchy plugin update`，再執行裡面的 `install.sh`，新版才會生效。

## 會改動系統的哪些地方

安裝和平常使用都不需要 root。下面這些會先詢問密碼：

| 動作 | 寫入的位置 |
|---|---|
| `surface-tools fix apply` | `/etc` 裡兩個小檔案：加速度計和防掌觸。可以先用 `fix show` 看內容 |
| `surface-tools face install` | `/usr/local/lib/surface-tools`，登記的臉存在 `/var/lib/surface-tools` |
| `surface-tools face lock on` | `/etc/pam.d/omarchy-lock-fingerprint`、`/etc/systemd/system` 裡的服務，以及 `/usr/local/bin/fprintd-list` |
| 配對鍵盤或筆 | 我們不寫入任何檔案，執行的是 Omarchy 自己的工具 |

聽寫的文字和聲音只存在這台電腦的 `~/.local/state/surface-tools`，保留多少由你決定。
回報問題時不需要這些內容：`surface-tools status --json` 會印出最近幾筆聽寫，請不要貼出來。

## 完整移除

```bash
surface-tools face lock off && surface-tools face uninstall   # 有裝臉部解鎖才需要
surface-tools fix revert                                      # 有套用修正才需要
./install.sh --remove                                         # 在當初安裝的資料夾執行
omarchy plugin remove omarchy-surface-x1e-tools               # 用 omarchy plugin add 加入的才需要
rm -r ~/.local/share/surface-tools ~/.local/state/surface-tools ~/.config/surface-tools
```

請照這個順序：資料夾先刪掉的話，連結就沒辦法自動清除。最後一行會刪除語音模型、**所有保留的聽寫紀錄**和你的詞彙。

## 更多

- [運作方式、所有指令和測試](docs/guide.zh-TW.md)
- [回報問題或提出建議](https://github.com/WinePaster/omarchy-surface-x1e-tools/issues/new/choose)

這是個人專案，與 Microsoft、Qualcomm 和 Omarchy 沒有關係，也未經它們認可。

## 授權

[MIT](LICENSE)，但下面的加速度計規則除外。

## 致謝

- 加速度計規則和方向矩陣來自 [GeneralPawz/sp11-sensors](https://github.com/GeneralPawz/sp11-sensors)，
  依 [BSD-3-Clause 授權](LICENSES/sp11-sensors.txt)使用。
- 聽寫使用 [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp)（MIT）、
  [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B)（Apache-2.0）和
  [Silero VAD](https://github.com/snakers4/silero-vad)（MIT）。
- 臉部辨識使用 [ncnn](https://github.com/Tencent/ncnn)（BSD-3-Clause），以及
  [OpenCV Zoo](https://github.com/opencv/opencv_zoo) 的 YuNet（MIT）和 SFace（Apache-2.0）。

除了加速度計規則，這些都不包含在這個 repo 裡，安裝時才會下載。
