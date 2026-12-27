# 安全區（QTEE）與 TPM：測試記錄

適用機型：Surface Pro 11 OLED（`microsoft,denali-oled`，X1E80100），核心 7.3.8-26-omarchy（TPM 用 7.3.8-37-omarchy 測試）。
最後更新：2026-12-28。

**結論：Linux 連得上 Qualcomm 安全區，但我們自己的程式放不進去。要用硬體保護金鑰，剩下的路是 TPM：
一次性開機測試時可以讀取，但平常的系統還沒有打開。**

## Qualcomm 安全區

核心的 `qcomtee` 驅動提供 `/dev/tee0`（只有 root 能用），安全區回報 QTEE 5.2.0。

| 測試 | 結果 |
|---|---|
| 註冊成為用戶端 | 成功 |
| 診斷服務（UID 143） | 成功：記憶體共 712,576 位元組，已用 142,723 |
| 載入程式的服務（UID 3） | 成功，有回應 |
| 載入 `smcinvoke_skeleton_ta64.mbn`（兩數相加的示範） | 拒絕，代碼 12 |
| 載入 `tzecotestapp.mbn`（X1E80100 版測試程式） | 拒絕，代碼 12 |
| 載入 `FD02C9DA-….mbn`（X1E80100 版 PKCS#11） | 拒絕，代碼 12 |

代碼 12 是 `IAppLoader_ERROR_ELF_SIGNATURE_ERROR`。三個檔案的憑證鏈都通到 Qualcomm 的測試根憑證，
名稱裡寫著「for testing only」。測試時沒有當機，核心紀錄也沒有錯誤。

### 能不能自己簽章

不能。產生簽章不難，難在讓這台機器承認它：

- 安全區只承認製造商指定的根憑證。依 Qualcomm 的設計，它的指紋在出廠時燒進晶片的一次性熔絲，之後不能改。
  （這是一般的設計，沒有在這台上讀熔絲確認。）
- 對應的私鑰在 Microsoft 或 Qualcomm 手上，不會公開。
- 這和 UEFI 的 Secure Boot 不同：那裡可以換成自己的金鑰，但只管開機程式，管不到安全區。
- 剩下的只有利用漏洞，不做。

所以臉部比對留在 root 的系統服務裡，特徵放在 `/var/lib/surface-tools/face`。

### 重跑

有了正式簽章的程式，或韌體更新之後，可以再試：

```bash
docs/qtee/build.sh /tmp/qtee      # 下載原始碼並編譯，不會載入任何東西
sudo /tmp/qtee/try /tmp/qtee/*.mbn
```

`try` 只載入再卸下。只有兩數相加的示範會被呼叫一次；`tzecotestapp` 有寫入儲存區的命令，不要對它下命令。

## TPM

這台的 TPM 是 Microsoft Pluton，核心有驅動，但 device tree 把它設成 `disabled`，所以平常沒有 `/dev/tpm*`。

2026-12-28 用一次性的開機項目測過一次，開機約兩分鐘。核心是 7.3.8-37，在 OLED 的 device tree 加上和 LCD 機型
（[omarchy-pkgs #6729](https://github.com/omacom/omarchy-pkgs/pull/6729)）相同的設定：

| 測試 | 結果 |
|---|---|
| `/dev/tpm0`、`/dev/tpmrm0` | 有，TPM 2.0，驅動是 `tpm_qcom_spss` |
| 讀取 SHA-256 PCR 0 和 7 | 成功，不是空值 |
| `systemd-analyze has-tpm2` | `yes`，五項都有 |
| 核心紀錄 | 沒有 SPSS 或 TPM 的警告、錯誤或逾時 |

這次只有讀取，systemd 會寫入 TPM 的服務都先關掉。**還沒測：**睡眠、第二次開機、長時間使用、存放和取回金鑰，
也沒有檢查韌體有沒有自己寫入儲存區。結果已回報：
[#6729 的留言](https://github.com/omacom/omarchy-pkgs/pull/6729#issuecomment-8127465440)。

- **需要核心 7.3.8-34 以上**：較舊的核心可能在開機時卡死（[#6528](https://github.com/omacom/omarchy-pkgs/pull/6528)）。
- 等 Omarchy 在 OLED 的 device tree 打開它，才適合做功能；#6729 只打開 LCD 機型。
- TPM 會寫入韌體的儲存區，沒有測過的還原方法。這台的 BitLocker 已經關閉。
- TPM 只保管金鑰，不能比對臉。最有用的地方是磁碟的「TPM + PIN」解鎖。

## 參考

- [quic-teec](https://github.com/qualcomm/quic-teec)、[minkipc](https://github.com/qualcomm/minkipc)、
  [qtee-tas](https://github.com/qualcomm/qtee-tas)
- [核心文件：QTEE](https://docs.kernel.org/tee/qtee.html)
