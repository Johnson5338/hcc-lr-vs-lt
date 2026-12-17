# 可切除也可移植的肝癌：切除（LR）還是移植（LT）？

以臨床資料（之後加入 CT radiomics）建立機器學習模型，輔助選擇治療。
題目與背景見 `LR_vs_LT_ML_decision.pptx`，以及課堂錄影 `Project video.mp4`（逐字稿：`Project video 逐字稿 (Whisper自動轉錄).txt`）。

## 版本庫內容與資料

**版本庫只有程式碼。** 病人資料、CT 影像、模型權重、分析報告與圖、簡報和課堂錄影都不上傳（由 `.gitignore` 的白名單控制），所以本文提到的 `data_clean/`、`outputs/`、`models/`、`segmentation_slices/` 在 GitHub 上看不到，大多要在本機執行程式產生；少數人工撰寫的文件（例如總報告 `outputs/final_report.md`）請向團隊索取。

執行前，請向團隊取得下列檔案，放在專案根目錄，檔名不要改：

| 檔案 | 用途 |
|---|---|
| `臨床HCC手術病患 去識別化.xlsx` | 切除組（01） |
| `肝臟移植 去識別化資料.xlsx` | 移植組（04） |
| `影像病人臨床資料 去辨識化.xlsx` | 影像組臨床資料（09、14、17） |
| `hcc_masks.zip` | CT 影像與腫瘤標註（10、11、15） |
| `HCC_transplant_deidentified.xlsx` | 新版移植組，252 人（24） |
| `Old_score_matched.xlsx` | 李醫師的舊分數與切除／移植編號對照（24） |

```text
analysis/
  01–09   臨床資料清理與存活分析
  10–17   CT 腫瘤分割與 MVI
  20–23   醫師方法比較、模型上限、第二輪測試、效益分析
  24–28   修訂版：新移植資料、去重複、舊分數比較、重新分組、簡報用數字（**目前採用的結果**）
  30–35   產生簡報（**35 是最後採用的版本**，會借用 31、32、34 的版面與函式）
  36      打包給李醫師的 ZIP
  99      第一版的打包程式（36 會借用它的 HTML 轉換）
  plot_style.py   共用圖表樣式
```

程式在 Windows 11、Python 3.13 上開發，圖表與簡報使用微軟正黑體。

## 目前進度：修訂版已完成（2026-12-16）

**最新總報告：`outputs/revision_report.md`**（新移植資料、去重複、依李醫師建議重新分組、和舊分數比較）。切除與移植的比較、風險分組請以這份為準。

第一版總報告：[`outputs/final_report.md`](outputs/final_report.md)。內容包括摘要、各步驟結果、對照 12-01 會議待辦，以及需要李醫師確認的事項。

會議中講定的順序：
1. 先用切除組的結構化資料建立 NTR 風險模型。
2. 再拿移植組做分層存活比較（兩階段分析）。
3. 影像作為 pilot。

| 步驟 | 腳本 | 產出 |
|---|---|---|
| 1. 清理切除組資料 | `analysis/01_clean_lr.py` | `data_clean/lr_clean.csv`、`outputs/cleaning_log.md` |
| 2. 探索性分析 | `analysis/02_eda_lr.py` | `outputs/eda_summary.md`、`outputs/figures/01–03` |
| 3. P2 基準模型 | `analysis/03_baseline_p2.py` | `outputs/baseline_p2.md`、`outputs/figures/04–05` |
| 4. 清理移植組資料 | `analysis/04_clean_lt.py` | `data_clean/lt_clean.csv`、`outputs/cleaning_log_lt.md` |
| 5. P2 競爭風險模型、校準、decision curve | `analysis/05_p2_competing.py` | `outputs/p2_competing.md`、`outputs/figures/06–07`、`data_clean/p2_scores_*.csv` |
| 6. 兩階段：依 NTR 風險分層比較 LR vs LT | `analysis/06_lr_vs_lt.py` | `outputs/lr_vs_lt.md`、`outputs/figures/08` |
| 7. 決策規則（τ / θ / λ） | `analysis/07_decision_rule.py` | `outputs/decision_rule.md`、`outputs/figures/09` |
| 8. P1 任何復發、早晚期復發 | `analysis/08_p1_recurrence.py` | `outputs/p1_recurrence.md`、`outputs/figures/15–16` |
| 9. P3、P4 替代分析 | `analysis/09_p3_p4_proxy.py` | `outputs/p3_p4_proxy.md`、`outputs/figures/17` |
| 醫師方法 vs AI 比較工具 | `analysis/20_doctor_vs_ai.py` | `outputs/doctor_vs_ai/` |
| 模型上限測試（RSF、GB、集成、衍生特徵） | `analysis/21_model_headroom.py` | `outputs/model_headroom.md` |
| P2 第二輪測試（跨年代校正、文獻變項、納入超出 Milan、型態不明者、重新校準） | `analysis/22_p2_more.py` | `outputs/p2_more.md` |
| 效益曲線、兩軸分區、policy value、效用函數規則（簡報第 13–17 頁的資料版） | `analysis/23_benefit_policy.py` | `outputs/benefit_policy.md`、`outputs/figures/18–19` |
| **修訂版 1. 新移植資料、去重複、舊分數規則** | `analysis/24_clean_v2.py` | `data_clean/lr_clean_v2.csv`、`lt_clean_v2.csv`、`outputs/cleaning_log_v2.md` |
| **修訂版 2. NTR 模型比較、和舊分數比較** | `analysis/25_model_v2.py` | `outputs/model_v2.md`、`data_clean/risk_v2_lr.csv` |
| **修訂版 3. 重新分組、切除 vs 移植、A／B／C 分區** | `analysis/26_groups_v2.py` | `outputs/groups_v2.md`、`outputs/figures/20–22` |
| **修訂版 4. 總報告** | `analysis/27_revision_report.py` | `outputs/revision_report.md` |
| **修訂版 5. 簡報用數字；用去重複資料重跑 02、03、08、09** | `analysis/28_course_numbers.py` | `outputs/course_numbers.json`、`outputs/figures/23–25`、`revised/` |
| 影像 a. 盤點舊分割結果 | `analysis/10_seg_audit.py` | `outputs/seg_audit.md`、`outputs/figures/10–11` |
| 影像 b. 準備訓練資料 | `analysis/11_seg_prepare.py` | `data_clean/seg512/` |
| 影像 c. SegFormer-B2 5-fold 訓練 | `analysis/12_seg_train_cv.py` | `models/`、`data_clean/seg512/pred_segformer_fold*.npy` |
| 影像 d. 交叉驗證評估 | `analysis/13_seg_eval.py` | `outputs/seg_cv_results.md`、`outputs/figures/12–13` |
| 影像 e. MVI pilot | `analysis/14_mvi_pilot.py` | `outputs/mvi_pilot.md`、`outputs/figures/14` |
| 影像 f. 分割切片整理匯出 | `analysis/15_export_seg_slices.py` | `segmentation_slices/`、`segmentation_slices_<日期>.zip` |
| 影像 g. 多尺度推論（不重新訓練，需要 GPU） | `analysis/16_seg_tta.py` | `outputs/seg_tta.md`、`data_clean/seg512/pred_segformer_tta.npy` |
| 影像 h. MVI 第二輪、MVI 當中介標籤（需先跑 14、16） | `analysis/17_mvi_more.py` | `outputs/mvi_more.md` |
| **最後採用的完整簡報** | `analysis/35_make_slides_course_v2.py` | `HCC_LR_vs_LT_課程簡報_修訂版_<日期>.pptx`；需先跑 15、24–28 |
| **給李醫師的 ZIP** | `analysis/36_package_doctor.py` | `HCC_給李醫師_<日期>.zip`：說明信、簡報、結果數據 Excel、報告、圖；不含病人層級資料 |
| 第一版課程簡報 | `analysis/31_make_slides_course.py` | `HCC_LR_vs_LT_課程簡報_<日期>.pptx`：依課程要求的六個章節，影像在前、臨床在後；需先跑 15 |
| 補充投影片（第二輪結果，16 頁） | `analysis/32_make_slides_supplement.py` | `HCC_LR_vs_LT_補充投影片_<日期>.pptx`：和課程簡報同一套版面，另存新檔，不會動到課程簡報；需先跑 16、17、22、23 |
| 修訂版簡報（12-16） | `analysis/34_make_slides_revision.py` | `HCC_LR_vs_LT_修訂版_<日期>.pptx`；需先跑 24–27 |
| 舊版簡報 | `analysis/30_make_slides.py` | `HCC_LR_vs_LT_期末簡報_<日期>.pptx` |

### 執行方式

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python analysis\01_clean_lr.py
.\.venv\Scripts\python analysis\02_eda_lr.py
.\.venv\Scripts\python analysis\03_baseline_p2.py
.\.venv\Scripts\python analysis\04_clean_lt.py
.\.venv\Scripts\python analysis\05_p2_competing.py
.\.venv\Scripts\python analysis\06_lr_vs_lt.py
.\.venv\Scripts\python analysis\07_decision_rule.py
.\.venv\Scripts\python analysis\08_p1_recurrence.py
.\.venv\Scripts\python analysis\09_p3_p4_proxy.py
.\.venv\Scripts\python analysis\20_doctor_vs_ai.py
.\.venv\Scripts\python analysis\21_model_headroom.py
.\.venv\Scripts\python analysis\22_p2_more.py
.\.venv\Scripts\python analysis\23_benefit_policy.py
.\.venv\Scripts\python analysis\24_clean_v2.py
.\.venv\Scripts\python analysis\25_model_v2.py
.\.venv\Scripts\python analysis\26_groups_v2.py
.\.venv\Scripts\python analysis\27_revision_report.py
.\.venv\Scripts\python analysis\28_course_numbers.py
.\.venv\Scripts\python analysis\35_make_slides_course_v2.py
.\.venv\Scripts\python analysis\36_package_doctor.py
```

結果打包：`36_package_doctor.py` 產生給李醫師的 ZIP。`99_package.py` 打包的是第一版結果，已不採用。

補充投影片：`.\.venv\Scripts\python analysis\32_make_slides_supplement.py`。投影片上的數字會先對照 `outputs/` 的四份第二輪報告，對不上就中止；執行前請先關閉 PowerPoint 裡同名的檔案。

影像部分需要 NVIDIA GPU（requirements 已指定 CUDA 12.6 版 PyTorch）。在 RTX 4050 Laptop（6 GB）上，每折約 28 分鐘，5 折共約 2.3 小時。`12_seg_train_cv.py` 會跳過已完成的折，中斷後可以直接重跑。

```powershell
.\.venv\Scripts\python analysis\10_seg_audit.py
.\.venv\Scripts\python analysis\11_seg_prepare.py
.\.venv\Scripts\python analysis\12_seg_train_cv.py
.\.venv\Scripts\python analysis\13_seg_eval.py
.\.venv\Scripts\python analysis\14_mvi_pilot.py
.\.venv\Scripts\python analysis\16_seg_tta.py
.\.venv\Scripts\python analysis\17_mvi_more.py
```

`14_mvi_pilot.py` 第一次執行時，會用 GPU 抽取 SegFormer 深度特徵並快取，約 1 分鐘。

## 第一階段結果摘要

分析族群：術前符合 Milan（大小＋顆數）的切除病人 **1,479 人**，追蹤中位數 98 個月。

- **不可移植復發（NTR）是少數但致命的結局。** 5 年累積發生率 16%（可移植復發 32%），而且 72% 發生在術後 2 年內。NTR 病人復發後 5 年存活 33%，可移植復發則是 68%。
- **NTR 和可移植復發的預測因子不同。** 多變項 Cox 中：
  - NTR 與「多顆腫瘤」（HR 1.79）和「ALBI 較差」（每 1 SD HR 1.34）有關。
  - 可移植復發則與男性、C 肝、年齡、低血小板有關，較像「病肝長出新腫瘤」。
  - 這和簡報裡「早期復發反映腫瘤惡性度、晚期復發反映肝臟背景」的說法一致。
- **只用術前臨床資料，區辨力中等。**
  - 交叉驗證 C-index：Cox 0.63、Random Survival Forest 0.64；5 年 AUC 約 0.68–0.69。
  - 分成三組時，5 年 NTR 為 10% / 17% / 22%。
- **時間外驗證**（用較早年代訓練、較新年代測試）：
  - 只用「腫瘤大小＋顆數＋AFP」的簡單模型 C = 0.65，反而比全特徵 Cox 的 0.58 好。
  - 檢驗值在兩個年代之間可能不一致，詳見下方待確認事項。
- 這些區辨力不高的結果，正是加入 MVI 預測與 CT 影像的理由，也就是第二階段要做的事。

## 清理時做的假設（需要和李醫師確認）

1. 合併檔來自兩個來源。用「年齡是否為整數」區分，兩邊的性別編碼相反（X：0 男 1 女；Y：1 男 2 女）。
2. HBsAg / Anti-HCV：1 = 陽性，0 或 2 = 陰性，3 = 未檢/不明（當作缺值）。
3. 腫瘤大小欄位：字母代表第幾顆腫瘤，數字代表軸。來源 X 有 463 列以 mm 記錄，已換算。
4. **第 2 顆腫瘤的長徑（Pre_tumorB1）在合併檔裡不見了**，已從 TTV 反推。最好向李醫師要原始欄位。
5. 來源 Y 未復發者的 DFS_month 是 0，已改用 OS_month 當設限時間。
6. OS_code 2 視為死亡、9 視為失聯設限，兩者意義需確認。
7. 198 位復發病人不知道是否超出 Milan，主分析排除。需確認能否補齊。
8. 本檔沒有術前大血管侵犯與肝外轉移資訊，所以 Milan 只依大小與顆數判斷。
9. 移植組的 OS_code 是 1 = 存活、0 = 死亡，和切除組相反（2026-12-16 已確認）；移植組也沒有復發欄位。

## 影像與先前的分割模型（盤點結果）

腳本 `analysis/10_seg_audit.py`，結果見 `outputs/seg_audit.md`。

- **先前的分割流程：**
  - Method A（腫瘤）經醫師審閱，約 45% 的病人被判定正確；Method B（肝臟）從未被選為正確。
  - 之後由醫師圈出腫瘤位置，再用 SAM 描邊，並對位到其他期別。
  - 最後訓練了一個 U-Net。
- **U-Net 在醫師審閱的代表切片上：** Dice 中位數 0.91，88% 有偵測到腫瘤。其他期別明顯較差（0.72 / 0.50），而且結果呈兩極：不是很準，就是完全沒抓到。
  - 這些分數很可能是訓練集表現，因為 zip 內沒有訓練/測試切分紀錄，所以會偏樂觀。
  - mask 本身也都沒經過醫師確認邊界。
- **影像是 JPG 截圖：** 沒有 HU 值與像素間距，解析度和視野都不一致。
  - 86 張影像有指向腫瘤的彩色箭頭。
  - 肝臟 mask 不可靠：有 139 張影像的腫瘤一半以上落在肝臟 mask 外。

## 腫瘤分割重新訓練：SegFormer MiT-B2，病人層級 5-fold

依照 12-01 會議，改用團隊選定的 SegFormer MiT-B2（ImageNet 預訓練）。以病人為單位分成 5 折，每張影像都由沒看過該病人的模型預測，因此分數是真正的測試表現。結果見 `outputs/seg_cv_results.md`。

- **資料：** 169 位病人、568 張影像，只用 README 建議的訓練標註。
  - 不建議使用的標註區塊設為「忽略」。
  - 彩色箭頭已去除，先補成灰階。
  - 影像補成正方形後縮放到 512×512。
- **訓練：**
  - 損失：交叉熵＋Dice。
  - 增強：旋轉、平移、縮放、亮度、對比、gamma。沒有左右翻轉，以保留解剖方位。
  - 每折固定 40 個 epoch，不用測試折挑模型。
- **結果：**

| 影像 | SegFormer-B2 Dice 中位數 | Dice ≥ 0.7 | 影像偵測率 | 病灶偵測率 | 偽陽性區塊/張 |
|---|---|---|---|---|---|
| 醫師審閱的代表切片（170 張） | 0.90 | 84% | 95% | 90% | 0.08 |
| 其他期別（398 張） | 0.77 | 57% | 86% | 84% | 0.17 |
| 全部（568 張） | 0.82 | 65% | 89% | 86% | 0.15 |

- **和舊 U-Net 比較：**
  - SegFormer 的分數是沒看過該病人的測試分數。舊 U-Net 很可能看過這些影像，分數偏樂觀。
  - 即使如此，SegFormer 在漏抓與偽陽性上都比舊 U-Net 少：
    - 代表切片偵測率 95% vs 88%
    - 全部影像偵測率 89% vs 80%
    - 平均 Dice 0.68 vs 0.61
- **穩定度：** 各折代表切片的 Dice 平均在 0.77–0.85 之間。
- **弱點：**
  - 小腫瘤（最小三分之一：Dice 0.67，偵測 79%）。
  - 對位到其他期別的影像。
  - 有彩色標記的影像（Dice 中位數 0.64）。
- **病灶的定義：** mask 中有約 40% 的連通區塊是小於 30 像素的碎點，不是真的病灶，因此病灶只計算 ≥ 30 像素的區塊。
- **限制：** 標準答案是 SAM 描出、未經醫師確認邊界的 mask，所以 Dice 衡量的是「和現有 mask 的一致程度」。影像也仍是沒有 HU 值的截圖。

## 第二輪（12-14）：還能不能更好，以及簡報構想的資料檢驗

完整內容在 `outputs/final_report.md` 第 3.10、3.11 節。

- **P2 的區辨力已到現有欄位的上限。** 又測了 14 種做法（跨年代檢驗值校正、文獻變項、加入超出 Milan 的病人、復發型態不明者的處理、DeepSurv、直接對累積發生率建模），沒有一種在交叉驗證與時間外驗證都明確勝出。只用大小、顆數、AFP、ALBI 四個變項，就和 14 個變項一樣好。
- **P2 的絕對風險可以修正。** 新年代高估 44%；用 2013–2015 年的病人重新校準後，在 2016–2018 年的病人上，預測 ÷ 實際由 1.44 變成 0.96。校準後幾乎沒有人超過 20%，θ 應改用相對位置定義。
- **分割：** 整張找不到腫瘤時才改用多尺度推論，代表切片偵測率 94.7% → 97.1%，Dice 不變（事後設計的規則，待新影像確認）。多抓到的 4 張代表切片中，有 2 張只碰到腫瘤邊緣（Dice ≤ 0.10）；以 Dice ≥ 0.5 為標準時偵測率沒有變（90.0%），所以幫助有限，見 `outputs/seg_tta.md`。
- **MVI：** 自動分割的影像特徵仍無幫助，瓶頸在邊界形狀。若知道真正的 MVI，Milan 內 NTR 的 C-index 可由 0.62 升到 0.76；目前預測出來的 MVI 加進去沒有進步。
- **簡報第 13–17 頁的構想（效益曲線、兩軸分區、policy value、效用函數）都已做出資料版。** 方向大致相符：NTR 風險越高，移植的相對好處越大；只移植 NTR ≥ 20% 的人，平均 5 年存活略高於全部切除或全部移植。移植組只有 45 人，全部都還不到統計顯著。
- **兩組的加權存活曲線到 5 年為止重疊，10 年時移植較高（74% vs 62%）。** 估計個人化效益時，兩種治療要各用自己的基線風險；一般的 Cox 會高估 5 年的移植效益。

## 下一步

- **等李醫師重寄清理過的資料**（切除約 2,005 人、移植約 210–220 人）。拿到後把 Excel 換成新版，從 `01` 依序重跑。
  - 兩階段分析目前每層只有 11–19 位移植病人，新資料最能改善這部分。
- **醫師基準與 AI 比較：** 請李醫師在 `outputs/doctor_vs_ai/test_set_template.csv` 填入他的方法的分數，再執行 `20_doctor_vs_ai.py`。
- **補 P3、P4 的標籤：**
  - P3 需要移植後復發日期。
  - P4 需要切除後肝衰竭（ISGLS grade B/C）。
  - 補齊後可以取代目前的 Metroticket 2.0 與肝功能佔位設定。
- **影像：**
  - 取得同學的最新影像與肝臟標註。
  - 請醫師修正腫瘤邊界：MVI pilot 顯示邊緣形狀是關鍵訊號，但目前的自動分割抓不到。
- 需要和李醫師確認的移植組與影像組問題，列在 `outputs/final_report.md` 第 6 節。
