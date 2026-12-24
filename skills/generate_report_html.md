# DUPR 對戰紀錄轉成報表 html
## 一、報表內容（`template/report_template.html`）

前端以原生 JS 計算與繪圖（無外部套件），主要元件：

- `renderTable(el, cols, rows, sortKey, dir)`：通用可排序表格，`cols` 可定義 `html`（顯示）與 `sort`（排序值）。
- `group(keyFn)`：依月份 / 賽事 / 搭檔 / 對手分組統計（場次、勝負、勝率、淨勝分、評分增減、平均評分）。
- `drawChart()`：SVG 評分走勢圖，點的顏色代表勝負，滑鼠移上顯示 tooltip。

### 頁籤「總覽」
- KPI：目前評分、評分變化、總場次、勝負/勝率、得失分、目前連勝/連敗。
- 評分走勢圖。
- 每月統計、賽事統計、搭檔統計、對手統計。
- 比賽明細（搜尋 + 結果 / 搭檔 / 賽事篩選）。

### 頁籤「Performance vs different level」
- **對手平均評分**＝兩位對手賽前雙打評分平均（缺值以賽後評分代替），**四捨五入到小數第二位**後分組，避免 2.505 這類值落在區間縫隙。
- 區間：`2.00–2.50`、`2.51–3.00`、`3.01–3.50`、`3.51 以上`（定義於 `LEVELS` 陣列，可自行增減）；超出範圍的另列「參考」。
- 每區間顯示：勝率、勝負、得失分、每場淨勝分、評分增減、對手/我/搭檔平均評分，並附長條圖、總表與明細。

## 二、擴充方式

- **新增區間**：修改模板中的 `LEVELS` 陣列（`label`、`min`、`max`、顏色 `c`）。
- **新增頁籤**：
  1. 在 `<nav class="tabs">` 加 `<button data-tab="xxx">`。
  2. 新增 `<section class="tab" id="tab-xxx">`。
  3. 若有依賴容器寬度的繪圖，在 `showTab()` 切換時重繪（隱藏中的元素寬度為 0）。
- **單打紀錄**：`singles_history_*.json` 結構相同，但評分欄位要改用 `preMatchSingleRatingPlayerN` / `matchSingleRatingImpactPlayerN` / `postMatchRating.singles`，且每隊只有 `player1`。

## 三、驗證方式

```powershell
# 產生報表
python generate_report.py

# 檢查內嵌 JS 語法
node -e "const s=require('fs').readFileSync('doubles_history_report.html','utf8');new Function(s.split('<script>')[1].split('</script>')[0]);console.log('ok')"

# 無頭瀏覽器截圖確認畫面
& "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" --headless=new --disable-gpu --window-size=1300,2400 --screenshot="shot.png" "file:///d:/dupr/dupr-analysis/doubles_history_report.html"
```
