# HK-Volume-Anomaly-Bot

自動化港股（HKEX）成交量異動掃描與量價形態雷達（GitHub Actions + Cloudflare Worker `hk-market-scheduler` + 雙頻道 Discord Webhook）。

> 特色：**零 LLM 費用**、**先看港股大市（`2800.HK / 3033.HK / 2828.HK`）頭 15m / 30m / 午後重開同時段量能比較再看個股**、**330 分鐘含午休斷點 U 型曲線**、**富途 5 位數可點擊超連結**、**去重升級靜默防洗版**。

---

## 核心功能

1. **港股全時段量能覆蓋（全年固定 HKT UTC+8）**
   - **開市黃金窗口（`intraday` — 頭 15m / 頭 30m）**：`09:45 HKT`、`10:00 HKT`，先呈現 `2800.HK / 3033.HK / 2828.HK` 同時段量能 vs 昨日 & 近 5 日均量，再列個股爆量。
   - **早市與午市雷達（`intraday`）**：`10:30 / 11:00 / 11:30`、`13:15`（午市重開頭 15m）、`13:45 / 14:15 / 14:45 / 15:15 / 15:45`，自動扣除 `12:00–13:00` 午休，無新觸發／升 Tier／形態反轉時**靜默不洗版**。
   - **收市定稿（`close`）**：`16:15 HKT` 固定推送大市總覽、多頭 Top 10、派發／警戒 Top 10，並更新 30 日 `history.json` 與 `volume_log.csv`。
2. **過濾仙股／老千股的港幣門檻**
   - 預設：**市值 ≥ HK\$30 億、股價 ≥ HK\$1.00、成交額 ≥ HK\$3,000 萬、10 日均量 ≥ 50 萬股、校正 RVOL ≥ 2.5x**（開市首 20 分鐘提高至 `3.0x`）。
   - 自動顯示繁體中文公司名、港幣億／萬單位、業績日徽章（`業績當日 / 剛公佈業績 / 業績倒數N日`）及富途 5 位數超連結（如 `[**0700.HK 騰訊控股**](https://www.futunn.com/hk/stock/00700-HK)`）。
3. **六大異常量價形態標籤**
   - `⚡ 天量見頂／長上影` · `🧲 天量承接／探底回升` · `🚀 放量突破` · `🔥 縮量轉放量啟動` · `💥 爆量陰跌／派發` · `📊 單邊放量異動`
   - 輔助徽章：`🔥 極端爆量`（≥ 5x）、`52W新高／新低`、`站上／失守VWAP`、`連N日`、業績日徽章。
4. **HKEX 交易日曆（2025–2028）**：自動跳過香港公眾假期，並支援 `12:00 HKT` 半日市（平安夜、除夕、農曆年廿九）150 分鐘曲線縮放。

---

## 排程架構（`hk-market-scheduler` Cloudflare Worker）

接入統一港股排程器 `hk-market-scheduler`（共用單一 Cron Trigger，不增加額外 Trigger）：

| 模式 | 香港時間（HKT） | 星期 | 推送規則 |
| :--- | :--- | :--- | :--- |
| **開市頭 15m / 30m** | `09:45, 10:00` | 週一至五 | 大市 2800/3033/2828 同段比較 → 個股爆量提示 |
| **早市雷達** | `10:30, 11:00, 11:30` | 週一至五 | 有新觸發／升 Tier／形態轉向才推送 |
| **午市重開頭 15m** | `13:15` | 週一至五 | 午市重開量能異動偵測 |
| **午市雷達** | `13:45, 14:15, 14:45, 15:15, 15:45` | 週一至五 | 有新觸發／升 Tier／形態轉向才推送 |
| **收市定稿** | `16:15` | 週一至五 | 固定推送完整戰報＋更新歷史與日誌 |

---

## GitHub Actions Secrets 設定

前往本倉庫 **Settings → Secrets and variables → Actions**：

| Secret 名稱 | 必填 | 說明 |
| :--- | :---: | :--- |
| `HK_VOL_ANOMALY_DISCORD_WEBHOOK_1` | ✅ | 主頻道 Discord Webhook URL |
| `HK_VOL_ANOMALY_DISCORD_WEBHOOK_2` | 選填 | 第 2 條同步頻道 Discord Webhook URL（自動去重並依序推送） |
| `HK_VOL_ANOMALY_ERROR_WEBHOOK_URL` | 選填 | 執行失敗告警 Webhook URL |

> 請同時確認 `hk-market-scheduler` 的 `GITHUB_TOKEN`（Fine-grained PAT）已勾選 `JamesssssW/HK-Volume-Anomaly-Bot` 的 **Actions: Read and write** 權限。

---

## 本地測試

```bash
pip install -r requirements.txt
pytest -v
python main.py --mode intraday --dry-run --force
python main.py --mode close --dry-run --force
```
