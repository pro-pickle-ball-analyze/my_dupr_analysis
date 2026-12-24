# my_dupr_analysis

多人共用版 DUPR 雙打對戰分析靜態網站（單一 GitHub Repo + GitHub Pages，**零額外套件**）：

- **根目錄介紹與展示頁**：`https://pro-pickle-ball-analyze.github.io/my_dupr_analysis/`（[`site/index.html`](site/index.html)）
  - 完整呈現 DUPR 分析網頁樣式與互動功能，使用 **100% 虛構示範資料**，不含任何真實球員數據或連結。
- **每位球員專屬網頁**：`https://pro-pickle-ball-analyze.github.io/my_dupr_analysis/<Base64(英文姓名)>/`（例如 `/VG9ueSBUc2Fp/#level`）
  - 球員直接點網址即可瀏覽（不需輸入金鑰或密碼），彼此路徑獨立、互不連結。

---

## 本機一鍵產出與更新流程

### 1. 放入原始 DUPR JSON
把你與所有球友（A / B / C / D / E ...）的原始 DUPR 雙打對戰紀錄 `*.json` 放進本機 `my_match_history/` 資料夾（此資料夾已列入 `.gitignore`，絕不上傳 GitHub）。

### 2. 一鍵產出展示首頁與全部球員網頁
```powershell
python generate_report.py
```
執行後會自動：
- 更新根目錄介紹展示頁 `site/index.html`（虛構示範資料）
- 依每位球員的英文姓名計算 URL-safe Base64 子目錄，產出 `site/<Base64>/index.html`
- 在終端機印出每位球員的完整網址（支援 `#overview` 與 `#level`）

### 3. 推送部署到 GitHub Pages
```powershell
git add site
git commit -m "chore(report): update player reports"
git push
```

### 其他常用指令
- **只更新單一球員**：`python generate_report.py my_match_history/<檔名>.json`
- **改完模板後一次同步所有既有網頁（不需原始 JSON）**：`python generate_report.py --rebuild-templates`
- **只重產根目錄展示頁**：`python generate_report.py --demo-only`
- **列出目前已產出的全部網址**：`python generate_report.py --links`
- **清理已移除球員的舊目錄**：`python generate_report.py --clean`

---

## 去識別化（搭檔／對手代號與隱私保護）

`generate_report.py` 會把搭檔與對手的姓名換成 HMAC 短代號（例如 `P-6C6986`），本人 `id` 改為 `"ME"`，HTML 裡不會出現搭檔／對手真名、任何人的 `duprId` 或 DUPR 內部 `playerId`。

- 密鑰：環境變數 `DUPR_ALIAS_KEY`，沒有的話讀 `.alias_key`；兩者都沒有時會自動產生 `.alias_key`（已加入 `.gitignore`，請自行備份）。
- 查回真名：`python reveal_alias.py`（全部列出）、`python reveal_alias.py P-6C6986`（查指定代號）、`python reveal_alias.py --csv alias_map.csv`（匯出 CSV）。


## Issue 自動開發（`agent` label）

由 repo 擁有者開 issue 並貼上 `agent` label 後，`.github/workflows/issue-to-pr.yml` 會讓 Claude 讀 issue、修改程式、執行檢查並開 PR。接著 `.github/workflows/visual-check.yml` 會由另一個 Claude agent 用瀏覽器比對修改前後的報表（電腦與手機寬度），把結果留言在 PR，最後才通知擁有者 review。PR 不會自動合併。

也可以對任何非 fork 的 PR 手動執行瀏覽器驗證：Actions → Visual check (Claude) → Run workflow，輸入 PR 編號。

首次設定：

1. 在自己的電腦執行 `claude setup-token`，將產生的 token 存為 repo secret `CLAUDE_CODE_OAUTH_TOKEN`（Settings → Secrets and variables → Actions）。
2. 在 Settings → Actions → General → Workflow permissions 勾選「Allow GitHub Actions to create and approve pull requests」。

要重跑或請 Claude 繼續修改：把補充需求寫進 issue 內文，再移除並重新貼上 `agent` label。若 PR 尚未合併，會接續同一個 PR。
