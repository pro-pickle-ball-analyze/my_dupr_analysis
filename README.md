# dupr-analysis
dupr-analysis

## 去識別化（搭檔／對手代號）

`generate_report.py` 會把搭檔與對手的姓名換成 HMAC 短代號（例如 `P-6C6986`），HTML 裡不會出現真名、duprId 或 DUPR 內部 id。

- 密鑰：環境變數 `DUPR_ALIAS_KEY`，沒有的話讀 `.alias_key`；兩者都沒有時會自動產生 `.alias_key`（已加入 `.gitignore`，請自行備份）。
- 查回真名：`python reveal_alias.py`（全部列出）、`python reveal_alias.py P-6C6986`（查指定代號）、`python reveal_alias.py --csv alias_map.csv`（匯出 CSV）。


## Issue 自動開發（`agent` label）

由 repo 擁有者開 issue 並貼上 `agent` label 後，`.github/workflows/issue-to-pr.yml` 會讓 Claude 讀 issue、修改程式、執行檢查並開 PR。接著 `.github/workflows/visual-check.yml` 會由另一個 Claude agent 用瀏覽器比對修改前後的報表（電腦與手機寬度），把結果留言在 PR，最後才通知擁有者 review。PR 不會自動合併。

也可以對任何非 fork 的 PR 手動執行瀏覽器驗證：Actions → Visual check (Claude) → Run workflow，輸入 PR 編號。

首次設定：

1. 在自己的電腦執行 `claude setup-token`，將產生的 token 存為 repo secret `CLAUDE_CODE_OAUTH_TOKEN`（Settings → Secrets and variables → Actions）。
2. 在 Settings → Actions → General → Workflow permissions 勾選「Allow GitHub Actions to create and approve pull requests」。

要重跑或請 Claude 繼續修改：把補充需求寫進 issue 內文，再移除並重新貼上 `agent` label。若 PR 尚未合併，會接續同一個 PR。
