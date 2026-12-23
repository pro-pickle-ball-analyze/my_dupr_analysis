# DUPR 對戰紀錄轉成多人加密靜態網站

## 一、架構概覽

- **共用前端**：`template/report_template.html`（建置時同步到 `site/index.html`），純原生 HTML/CSS/JS（無外部套件），透過瀏覽器內建 Web Crypto API（AES-256-GCM）解密資料後渲染。
- **加密資料檔**：`site/data/<slug>.enc`（每位球員一份雙鑰匙加密資料）與 `site/data/hub.enc`（僅主金鑰可解開的總覽清單）。
- **URL 格式**：
  - 管理員總入口：`/#key=<master_key>`
  - 球員報表：`/?p=<slug>#key=<player_key>`（或帶 `master_key` 時額外顯示頂部切換列）
  - 頁籤切換保留金鑰：`?p=<slug>#key=<key>&tab=level`

## 二、報表內容（`template/report_template.html`）

主要元件：
- `renderTable(el, cols, rows, sortKey, dir)`：通用可排序表格，`cols` 可定義 `html`（顯示）與 `sort`（排序值）。
- `group(keyFn)`：依月份 / 賽事分組統計（場次、勝負、勝率、淨勝分、評分增減）。
- `drawChart()`：SVG 評分走勢圖，依斜率著色，支援滑鼠與觸控檢視 tooltip。

### 頁籤「Overview」
- KPI：目前評分、歷史評分變化、總場次、勝負、得失分、最長連勝。
- 評分走勢圖、每月統計、賽事統計、比賽明細（搜尋 + 結果 / 搭檔 / 賽事篩選 + 分頁）。

### 頁籤「Performance vs different level」
- **對手平均評分**＝兩位對手賽前雙打評分平均（缺值以賽後評分代替），**四捨五入到小數第二位**後分組。
- 區間：`2.00–2.50`、`2.51–3.00`、`3.01–3.50`、`3.51+`（定義於 `LEVELS` 陣列）；超出範圍的另列「參考」。
- 總表 `tblLevel` 採精簡欄位（不含 `Rating Δ` / `PF` / `PA`）。

## 三、驗證方式

```powershell
# 1. 產出加密網站（需先 pip install -r requirements.txt）
python generate_report.py

# 2. 執行自動化測試（含 Python 加密 -> Node.js Web Crypto 解密驗證）
python -m unittest discover -v

# 3. 檢查前端 JS 語法
node -e "const s=require('fs').readFileSync('template/report_template.html','utf8');new Function(s.split('<script>')[1].split('</script>')[0]);console.log('ok')"

# 4. 本機預覽測試
python generate_report.py --serve
```
