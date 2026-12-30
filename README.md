# AeroQuote｜CNC 圖面分析與報價工作台

AeroQuote 是一套在本機執行的 CNC 加工報價工具。從工程圖預覽、規格確認和相似案例比較，到成本試算及人工核定，使用者可以在同一個工作台完成報價，並將確認過的案件存回案例庫。

## 功能

| 功能 | 操作內容 |
| --- | --- |
| 圖面分析 | 預覽 DXF、PDF 與圖片，計算 DXF 的五項幾何複雜度指標。可使用 Gemini 擷取圖面欄位，或匯入 JSON 後人工校正。 |
| 案例檢索與計價 | 依材質、尺寸與加工特徵檢索案例。分項輸入材料、工時、設定、表面處理和其他費用，試算單件成本、未稅單價與含稅總額。 |
| 需求與訂單驗證 | 保存需求修改及確認紀錄，匯入歷史訂單，比對預估與實際成本。 |
| 2D 轉 3D | 將封閉 DXF 輪廓拉伸成實體，預覽並匯出 STEP 或 STL。 |
| 加工製程比較 | 保存原始及調整後的加工條件與 NC 程式，比較填入的工時與成本。 |
| AI 回饋 | 讓 Gemini 根據檢索和計價結果整理說明。可保留回饋樣本供人工審核及 Ragas 評估。 |

## 操作截圖

以下畫面使用合成圖面與試算資料。

### 報價工作台

在「匯入與讀圖」預覽工程圖，並核對材質、表面處理及尺寸等欄位。

![AeroQuote 報價工作台，左側顯示示範固定板工程圖，右側列出規格欄位](docs/screenshots/quote-workbench.png)

### 匯入與讀圖

上傳合成的「示範固定板」DXF 後，左側顯示實際渲染的圖面與本機算出的幾何複雜度 2.5847／10。右側以模擬讀圖結果展示 AL6061-T6、陽極本色、外形尺寸與孔徑，欄位保留待人工確認狀態。

![AeroQuote 的匯入與讀圖畫面，顯示上傳後的合成 DXF 預覽、讀圖欄位摘要和幾何複雜度](docs/screenshots/dxf-import-reading.png)

### AI 與連線設定

在報價工作台開啟「AI 與連線設定」，可選擇模型供應商、填寫模型名稱，並調整 DXF 預覽的解析度、線寬與中文字型。合成範例顯示 Gemini（`gemini-3.1-flash-lite`）、150 DPI、線寬倍率 0.5 和 Microsoft JhengHei，API Key 欄位留空。

![AeroQuote 的 AI 與連線設定，顯示 Gemini、模型名稱、DXF 渲染設定及空白的 API Key 欄位](docs/screenshots/ai-connection-settings.png)

### 規格確認

匯入「示範固定板」的合成讀圖資料後，可比對原始欄位與人工校正值。圖中顯示 AL6061-T6 材質、兩個 Ø6 mm 孔的中心座標，以及人工校正後的 64 × 40 × 6 mm 主尺寸。一般公差與孔徑公差仍列為待確認事項。

![AeroQuote 規格確認畫面，顯示材質、尺寸、孔位、人工校正表單及待確認的公差項目](docs/screenshots/specification-review.png)

### 案例比較

匯入「示範固定板」的讀圖 JSON 後，在「案例比較」勾選「包含待核定案例」，並展開「查看與校正完整讀圖 JSON」查看比對結果。畫面排除了同名來源案件，列出示範支撐板與示範長條，並比較相似度、厚度差異、加工特徵和合成歷史參考單價（NT$1,100 與 NT$1,200）。

![AeroQuote 案例比較畫面，顯示兩筆相似案例、厚度和加工特徵差異，以及歷史參考單價](docs/screenshots/case-comparison.png)

### 成本試算

在「成本與報價」輸入數量、重量、工時與費率。此例以 10 件試算，單件成本為 NT$950，未稅單價為 NT$1,092.50，含稅總額為 NT$11,471.25。

![AeroQuote 成本試算畫面，顯示成本輸入、單件成本、未稅單價及含稅總額](docs/screenshots/cost-estimate.png)

### AI 回饋與核定

以「示範支撐板」的規則試算結果搭配模擬 AI 回覆，展示報價說明、案例引用 `DEMO-001` 和待確認的一般公差。人工核定區可填寫最終未稅單價、確認人員與採用假設。畫面保留待核定狀態。

![AeroQuote 的 AI 回饋與核定畫面，顯示規則報價、人工核定欄位、模擬 AI 說明及引用的合成案例](docs/screenshots/ai-feedback-approval.png)

### AI 回饋歷史

從「查看已保存 AI 回饋」開啟合成案件的紀錄，可回顧原始提問、模擬 AI 報價回覆、引用案例 `DEMO-001`、已執行的查案例與計價工具，以及待確認的一般公差。

![AeroQuote AI 回饋歷史畫面，顯示保存的使用者問題、模擬報價回覆、引用案例與工具紀錄](docs/screenshots/ai-feedback-history.png)

### 已儲存案例

在報價工作台開啟「已儲存案例」，可查看案件狀態與單價。圖中人工確認的「示範支撐板」核定未稅單價為 NT$1,092.50，點選該列的「載入」可回到成本與報價頁查看原紀錄。

![AeroQuote 已儲存案例清單，顯示人工確認的合成報價、核定單價及載入按鈕](docs/screenshots/saved-quote-cases.png)

### 2D 轉 3D

匯入內建的四孔板 DXF，選擇 `PART` 圖層並設定 10 mm 拉伸厚度。建模後可旋轉查看 80 × 50 × 10 mm 的 3D 線框，或下載 STEP 與 STL。

![AeroQuote 的 2D 轉 3D 畫面，左側顯示已匯入的 DXF 和建模參數，右側顯示四孔板的 3D 預覽](docs/screenshots/dxf-to-3d.png)

### 加工製程優化

在「成果比較」核對調整前後的轉速、進給、刀具數量與加工成本。此合成範例的加工時間由 50 分鐘降至 40 分鐘，減少 20%。

![AeroQuote 加工製程優化的成果比較畫面，並列原始與調整後的加工條件、加工時間與變化百分比](docs/screenshots/process-comparison.png)

### 程式比較

在「成果比較」切換至「程式比較」，可並排查看原始與調整後的合成 NC 片段。畫面顯示從程式擷取的轉速 S 由 6,000 增至 7,200 rpm，進給 F 由 800 增至 960（程式單位），兩者皆增加 20%。

![AeroQuote 程式比較畫面，並排顯示原始與調整後的合成 NC 片段及轉速與進給差異](docs/screenshots/nc-program-comparison.png)

### 製程歷史紀錄

在「加工製程優化」開啟「製程歷史紀錄」，可依日期排序，或按案件、廠商及材質搜尋。畫面列出三筆已儲存的合成案件與紀錄日期，點選「開啟紀錄」即可查看該筆案件的加工條件與比較結果。

![AeroQuote 製程歷史紀錄，顯示三筆合成加工優化案件、儲存日期與開啟紀錄按鈕](docs/screenshots/process-history.png)

### 需求追問與確認

同一筆合成需求的確認前後畫面。系統先追問兩個 Ø6 mm 通孔的位置公差，使用者回覆位置度與基準。核對後，問答紀錄會保留回覆內容、已確認狀態與確認人員，並可下載。

![AeroQuote 需求追問與確認，上方顯示待補的孔位公差與回覆，下方顯示保存的問答和人工確認紀錄](docs/screenshots/requirements-confirmation.png)

### 需求與訂單驗證

上半部顯示三筆合成歷史訂單與未稅單價趨勢，下半部顯示同一資料來源的成本核對。以 `SAMPLE-3` 為例，每件預估成本為 NT$950，實際成本欄位為 NT$977，相差 NT$27，並可逐項核對材料費與加工費。

![AeroQuote 需求與訂單驗證的兩個分頁畫面，上方是歷史訂單與單價趨勢，下方是預估和實際成本及工時的比較](docs/screenshots/order-cost-validation.png)

### 生成式 AI 評估

上方顯示合成報價樣本的提問、回覆、檢索內容與人工標準答案。下方的離線模擬報告顯示忠實度 **0.960**、回答相關性 **0.910**、情境相關性 **0.870**。這些預設分數用於示範報告畫面，實際評估分數須由評分模型產生。

![AeroQuote 生成式 AI 評估畫面，包含合成樣本、人工標準答案，以及忠實度、回答相關性和情境相關性三項模擬分數](docs/screenshots/generative-ai-evaluation.png)

## 快速開始

需要 Python 3.11 以上。以下用 Windows PowerShell 在儲存庫根目錄執行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

開啟 [報價工作台](http://127.0.0.1:8765/)。選擇「匯入與讀圖」，匯入 `data/corrected/示範固定板.json`，再依序確認規格、比較案例（包含草稿）並試算成本。初始案例、圖面與價格都是合成資料，可以離線操作。

如需啟用 Gemini，請在啟動服務的同一個 PowerShell 設定金鑰。Flask 工作台也可在「AI 與連線設定」輸入金鑰。

```powershell
$env:GEMINI_API_KEY = "你的 Gemini API 金鑰"
```

如需使用 Streamlit 介面，執行下列命令後開啟 [連接埠 8501](http://127.0.0.1:8501/)。

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

案例檢索、規則計價及 CSV 保存可離線使用。

## 資料與測試

CSV 案例庫、SQLite 資料庫、上傳檔案及模型輸出會在本機使用時建立。計價輸入及核定金額由使用者確認。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

如需在「需求與訂單驗證」使用 Ragas 評估，先執行 `powershell -ExecutionPolicy Bypass -File install_evaluation.ps1`，再於介面選擇已審核的評估資料。實際評估需要 Gemini 金鑰及 API 額度。
