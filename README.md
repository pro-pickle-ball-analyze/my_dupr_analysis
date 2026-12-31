# my_dupr_analysis

多人共用版 DUPR 雙打對戰分析靜態網站（單一 GitHub Repo + GitHub Pages，**零額外套件**）：

- **根目錄介紹與展示頁**：`https://pro-pickle-ball-analyze.github.io/my_dupr_analysis/`（[`site/index.html`](site/index.html)）
  - 完整呈現 DUPR 分析網頁樣式與互動功能，使用 **100% 虛構示範資料**，不含任何真實球員數據或連結。
- **每位球員專屬網頁**：`https://pro-pickle-ball-analyze.github.io/my_dupr_analysis/<Base64(英文姓名)>/`（例如 `/VG9ueSBUc2Fp/#level`）
  - 球員直接點網址即可瀏覽（不需輸入金鑰或密碼），彼此路徑獨立、互不連結。
  - ⚠️ **隱私說明**：Base64 屬於可逆編碼而非存取加密——知道連結的人可直接開啟該頁並解碼還原球員英文姓名；且在 Public Repo 中子目錄路徑本身是公開可見的（適合熟人球友共用維護、非高機密隔離場景）。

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
- 在終端機印出每位球員的完整網址（支援 `#overview`、`#level` 與 `#partner`）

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


## Claude 自動化流程（PR Review / 視覺檢查 / 上線後檢查）

- **Issue 自動開發（`agent` label）**：由 repo 擁有者開 issue 並貼上 `agent` label 後，`.github/workflows/issue-to-pr.yml` 會讓 Claude 讀 issue、修改程式、執行檢查並開 PR。接著 `.github/workflows/visual-check.yml` 會由另一個 Claude agent 用瀏覽器比對修改前後的報表（電腦與手機寬度），`.github/workflows/pr-review.yml` 也會同時審查程式碼；兩者都把結果留言在 PR，全部結束後才通知擁有者 review。PR 不會自動合併。
- **PR 自動 Code Review**：`.github/workflows/pr-review.yml` 會在非 fork 的 PR 開啟或更新時自動執行測試並呼叫 Claude 審查程式碼、隱私去識別化與安全性，將結果留言在 PR（也可到 Actions → **Code review (Claude)** 手動輸入 PR 編號重跑）。
- **PR 瀏覽器視覺驗證**：對任何非 fork PR 皆可手動觸發 Actions → **Visual check (Claude)** → Run workflow，輸入 PR 編號。
- **GitHub Pages 上線後檢查**：`.github/workflows/deploy-pages.yml` 部署完成後，會自動執行 `verify-live` job，以無頭 Chrome 實際開啟線上 `github.io` 網址截圖（電腦與手機版），檢查 HTTP 200、JS 錯誤與隱私並交由 Claude 產出上線驗證報告（顯示於該次 Actions Run 的 Summary）。

首次設定：

1. 在自己的電腦執行 `claude setup-token`，將產生的 token 存為 repo secret `CLAUDE_CODE_OAUTH_TOKEN`（Settings → Secrets and variables → Actions）。
2. 在 Settings → Actions → General → Workflow permissions 勾選「Allow GitHub Actions to create and approve pull requests」。

要重跑或請 Claude 繼續修改：在有 `agent` label 的 issue 留言，寫上 `@claude` 與要修改的內容（事後編輯補上 `@claude` 也可以）。若 PR 尚未合併，會接續同一個 PR；否則從 `main` 重新開始並另開 PR。移除並重新貼上 `agent` label 也有同樣效果。請留言在 issue，PR 上的留言不會觸發，也不會交給 Claude。

### 大功能：先討論再實作（`agent-plan` label）

1. 開 issue 後貼上 `agent-plan` label。Claude 只讀程式碼，在 issue 留言提出計畫、驗收方式與需要決定的問題。
2. 留言並寫上 `@claude` 回覆（事後編輯補上也可以），Claude 會依完整討論更新計畫，可以來回多次。
3. 確認後貼上 `agent` label，就會依討論結果實作並開 PR。之後的 `@claude` 留言會直接修改 PR，不再更新計畫；要回到規劃階段，請先移除 `agent` label。

只有 repo 擁有者的 label 與留言能觸發；其他人的留言不會交給 Claude。
