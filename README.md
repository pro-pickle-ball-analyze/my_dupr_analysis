# my_dupr_analysis

多人共用版 DUPR 雙打對戰分析靜態網站（單一 GitHub Repo + GitHub Pages）：
- **1 份共用網頁 + N 份加密資料檔**：[`site/index.html`](site/index.html) 搭配 `site/data/<slug>.enc` 與 `site/data/hub.enc`。
- **專屬免密碼連結（`#key=...`）**：每份個人資料以 **AES-256-GCM 雙鑰匙信封加密**。
  - **你的管理員總入口**（`#key=<主金鑰>`）：開啟總覽頁與頂部切換列，一鍵瀏覽所有人。
  - **球友專屬連結**（`?p=<代號>#key=<個人金鑰>`）：點開直接看自己的報表，無法解開其他人的資料，也看不到切換列。
- **所有金鑰只在你的本機產生與保存**：`.access_keys.json`、`.alias_key` 與 `my_match_history/*.json` 皆已列入 `.gitignore`，絕不上傳 GitHub。

---

## 本機初次設定與一鍵產出

### 1. 安裝加密套件（只需執行一次）
```powershell
pip install -r requirements.txt
```

### 2. 放入原始 DUPR JSON
把你與所有球友（A / B / C / D / E ...）的原始 DUPR 雙打對戰紀錄 `*.json` 放進本機的 `my_match_history/` 資料夾（此資料夾不會被 commit）。

### 3. 一鍵產出加密網站與本機專屬金鑰
```powershell
python generate_report.py
```
執行後會自動完成：
- 初次執行時在本機建立 `.alias_key`（搭檔／對手代號密鑰）與 `.access_keys.json`（主金鑰與各球友固定代號／金鑰）。
- 產生加密後的 `site/data/*.enc` 與 `site/data/hub.enc`，並同步最新 [`site/index.html`](site/index.html)。
- 在終端機印出**你的總覽入口連結**與**每位球友的專屬免密碼連結**。

> ⚠️ **請務必自行備份本機的 `.access_keys.json` 與 `.alias_key`**（例如存進密碼管理器或私人雲端）。只要保留這兩個檔案，日後每週更新比賽紀錄都不會改變已發出去的連結。

### 4. 本機預覽測試（選用）
由於瀏覽器的 Web Crypto API 需在 HTTPS 或 `localhost` 才能執行，本機測試請用：
```powershell
python generate_report.py --serve
```
打開終端機印出的 `http://127.0.0.1:8000/...` 連結即可立即驗證解密與畫面。

### 5. 推送部署到 GitHub Pages
```powershell
git add site
git commit -m "chore(report): update encrypted player reports"
git push
```

---

## 日常維護與常用指令

- **更新比賽資料或新增球友（D / E / F ...）**：把新 JSON 放入 `my_match_history/` → 執行 `python generate_report.py` → `git add site && git commit && git push`。既有球友的連結保持不變，新球友會自動配發一組專屬連結。
- **自訂顯示名稱或順序（選用）**：可在本機新增 `players.json`（已列入 `.gitignore`）：
  ```json
  {
    "players": [
      { "file": "my_match_history/doubles_history_7285964393.json", "label": "Tony Tsai" },
      { "file": "my_match_history/other_player.json", "label": "Player B" }
    ]
  }
  ```
- **重印全部專屬連結（不重建）**：
  ```powershell
  python generate_report.py --links
  ```
- **撤銷／重設某位球友（或主管理員）的連結**：
  ```powershell
  python generate_report.py --rotate <slug|playerId|姓名|master>
  ```
  重跑後將 `site/` 推送上 GitHub，舊連結即刻失效。

---

## 去識別化（搭檔／對手代號與隱私保護）

`generate_report.py` 會將搭檔與對手的姓名換成 HMAC 短代號（例如 `P-6C6986`），本人 `id` 改為 `"ME"`，且一律不輸出任何人的 `playerId` 與 `duprId`。

- 密鑰：環境變數 `DUPR_ALIAS_KEY`，沒有的話讀 `.alias_key`；兩者都沒有時會自動產生 `.alias_key`。
- 查回真名：`python reveal_alias.py`（全部列出）、`python reveal_alias.py P-6C6986`（查指定代號）、`python reveal_alias.py --csv alias_map.csv`（匯出 CSV）。


## Issue 自動開發（`agent` label）

由 repo 擁有者開 issue 並貼上 `agent` label 後，`.github/workflows/issue-to-pr.yml` 會讓 Claude 讀 issue、修改程式、執行檢查並開 PR。接著 `.github/workflows/visual-check.yml` 會由另一個 Claude agent 用瀏覽器比對修改前後的報表（電腦與手機寬度），把結果留言在 PR，最後才通知擁有者 review。PR 不會自動合併。

也可以對任何非 fork 的 PR 手動執行瀏覽器驗證：Actions → Visual check (Claude) → Run workflow，輸入 PR 編號。

首次設定：

1. 在自己的電腦執行 `claude setup-token`，將產生的 token 存為 repo secret `CLAUDE_CODE_OAUTH_TOKEN`（Settings → Secrets and variables → Actions）。
2. 在 Settings → Actions → General → Workflow permissions 勾選「Allow GitHub Actions to create and approve pull requests」。

要重跑或請 Claude 繼續修改：把補充需求寫進 issue 內文，再移除並重新貼上 `agent` label。若 PR 尚未合併，會接續同一個 PR。
