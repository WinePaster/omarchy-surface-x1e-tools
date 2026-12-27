# 旋轉與平板模式：運作方式與查修記錄

適用機型：Surface Pro 11 OLED（`microsoft,denali-oled`），Omarchy 4.6.3，核心 7.3.8-26-omarchy，
Hyprland 0.57.2，iio-sensor-proxy 3.9。最後更新：2026-12-27。

## 運作方式

```
拆裝鍵盤 → 核心的平板開關 → Hyprland 的 switch 綁定 → SIGUSR1 → surface-tools.service
轉動機身 → 感測器 DSP → iio-sensor-proxy → D-Bus → surface-tools.service → Hyprland 轉畫面、觸控和筆
```

1. 服務啟動時請 Hyprland 綁定 `Microsoft Surface POS Tablet Mode Switch`。綁定只存在於執行中，
   不寫設定檔；Hyprland 重新載入設定會清掉它，服務收到 `configreloaded` 後會再綁一次。
2. 收到通知後讀 `/sys/bus/surface_aggregator/devices/01:26:01:00:01/state`。`laptop` 和 `closed`
   是筆電，其他（例如拆下鍵盤的 `disconnected`）是平板。
3. 是平板才登記使用加速度計，因為讀取它會一直喚醒感測器 DSP。
4. 方向維持 0.35 秒才轉，避免晃動時畫面亂跳。
5. 接回鍵盤後轉正、解除鎖定，並停用加速度計。

每 5 秒另有一次備用檢查，防止漏掉通知。

| iio-sensor-proxy 回報 | 畫面 | Hyprland transform |
|---|---|---|
| `normal` | normal | 0 |
| `left-up` | left | 1 |
| `bottom-up` | inverted | 2 |
| `right-up` | right | 3 |

## 實機量測

2026-12-27，從系統記錄到鍵盤拆下開始計算：

| | 改用 Hyprland 通知前（18:55） | 改用後（19:03） |
|---|---|---|
| 服務得知鍵盤已拆下 | 4.3 秒 | 0.23 秒 |
| 畫面轉好 | 4.9 秒 | 1.0 秒 |
| 之後每次轉動 | 約 0.4 秒 | 約 0.4 秒 |

四個方向都有轉到對應的位置。各方向的觸控和筆位置是否準確，尚未記錄。

## 解決過的問題

### 套用修復後，轉動機身完全沒反應

- **原因**：iio-sensor-proxy 重新啟動時，先取得 D-Bus 名稱，之後才找到加速度計；而且屬性變更只通知
  已經登記使用的程式。服務太早問到「沒有加速度計」，就沒有登記，也就永遠收不到「現在有了」。
- **不能改成直接先登記**：依 3.9 版的原始碼，在找到加速度計之前就登記，不會啟動讀取，之後也收不到方向。
- **解法**：每次都重新詢問 `HasAccelerometer`，不用快取；還沒登記成功時，由備用檢查重試。
- **測試**：`tests/fake_sensor.py` 模擬這個行為，`test_follows_a_sensor_that_restarts` 在修正前會失敗。

### 拆下鍵盤後，要等幾秒才開始轉

- **原因**：核心模組 `surface_aggregator_tabletsw` 改變狀態時只送出輸入事件，沒有呼叫 `sysfs_notify`。
  監看狀態檔的程式不會被喚醒，所以實際上一直靠 5 秒一次的備用檢查。
- **解法**：由 Hyprland 轉告。它本來就讀得到這個開關；一般程式直接讀 `/dev/input` 則需要 root 或
  `input` 群組。
- **考慮過但沒採用**：每 0.5 秒檢查一次。耗用很低，但仍會慢最多 0.5 秒，也沒有事件通知來得直接。

## 查修方法

```bash
journalctl --user -u surface-tools.service -f   # 即時看姿態、方向和每次轉動
surface-tools status tablet                     # 服務目前認定的狀態
surface-tools doctor                            # 硬體和修復是否正常
monitor-sensor --accel                          # 只看感測器回報的方向
hyprctl binds -j | jq '.[] | select(.key | test("Surface POS")) | .key'   # 應有 on 和 off 兩筆
```

| 記錄內容 | 意思 |
|---|---|
| 拆鍵盤後沒有 `posture disconnected` | 沒收到姿態變更，檢查上面的 Hyprland 綁定 |
| `the posture changed without word from Hyprland` | 通知沒到，是備用檢查發現的 |
| 有 `posture ... tablet`，但沒有 `accelerometer in use` | 沒有加速度計，執行 `surface-tools doctor` |
| 有 `orientation`，但沒有 `turned to` | 方向沒維持 0.35 秒、畫面已在該方向，或旋轉已鎖定 |
| `but the panel is off` | 內建螢幕關著 |
