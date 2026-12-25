# DUPR 對戰紀錄轉成報表 html

## 一、網站結構（`site/`）

- `site/index.html`：根目錄介紹與展示頁，使用 `generate_report.py` 內建的虛構示範資料（`DATA.demo === true` 時顯示介紹橫幅），不含任何真實球員數據。
- `site/<Base64(英文姓名)>/index.html`：每位球員的獨立單檔報表（URL-safe Base64 去除 `=`），直接開啟無須密碼或金鑰，支援 `#overview`、`#level` 與 `#partner`。

## 二、報表內容（`template/report_template.html`）

前端以原生 JS 計算與繪圖（無外部套件），主要元件：

- `renderTable(el, cols, rows, sortKey, dir)`：通用可排序表格，`cols` 可定義 `html`（顯示）與 `sort`（排序值）。
- `group(keyFn)`：依月份 / 賽事分組統計（場次、勝負、勝率、淨勝分、評分增減、平均評分）。
- `drawChart()`：SVG 評分走勢圖，依斜率著色，滑鼠與觸控檢視 tooltip。

### 頁籤「Overview」
- KPI：目前評分、歷史評分變化、總場次、勝負、得失分、最長連勝。
- 評分走勢圖、每月統計、賽事統計、比賽明細（搜尋 + 結果 / 搭檔 / 賽事篩選 + 分頁）。

### 頁籤「Performance vs different level」
- **對手平均評分**＝兩位對手賽前雙打評分平均（缺值以賽後評分代替），**四捨五入到小數第二位**後分組。
- 區間：`2.00–2.50`、`2.51–3.00`、`3.01–3.50`、`3.51+`（定義於 `LEVELS` 陣列）；超出範圍的另列「參考」。
- 總表 `tblLevel` 顯示 `Point Differential`（不含 `Rating Δ` / `PF` / `PA`）。

### 頁籤「Performance with different level partner」（`#partner`）
- **Partner Rating**＝搭檔賽前雙打評分，四捨五入到小數第二位後分組；賽前評分缺值者歸入 **NR** 區間（不以賽後評分代替）。
- 區間：`2.00–2.25`、`2.26–2.50`、…、`3.76–4.00`、`4.01+`、`NR`（定義於 `PARTNER_LEVELS` 陣列）。
- **尾端空區間收合**：以 9 個非 NR 區間為準，最高有資料區間之上連續沒資料的區間，在卡片、長條圖（灰色佔位欄）、總表（一列，其餘欄位 `—`）、折疊明細（一行不可展開文字）四處合併成一項，文字為 `Partner level x.xx+ has no match data`（`x.xx` 為被收合第一個區間的下限；全部沒資料則為 `2.00+`）。中間的空區間與 NR 不收合。
- 區間卡片不含 `PF/PA`；總表 `tblPartner` 顯示 `Point Differential`，另有 `Actual Partner Avg`、`My Avg Rating`。

## 三、驗證方式

```powershell
# 1. 產出根目錄展示頁與所有球員網頁（從 my_match_history/*.json）
python generate_report.py

# 2. 修改 template/report_template.html 後同步套用到所有既有網頁（不需原始 JSON）
python generate_report.py --rebuild-templates

# 3. 執行自動化測試
python -m unittest discover -v

# 4. 檢查內嵌 JS 語法
node -e "const s=require('fs').readFileSync('site/index.html','utf8');new Function(s.split('<script>')[1].split('</script>')[0]);console.log('ok')"
```
