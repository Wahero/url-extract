# HANDOFF — URL Extract

> 更新日期：2026-12-13  
> 分支：`master`  
> 最新 commit：`f5a48ca docs: rewrite README for end users`（HANDOFF 隨後單獨提交）  
> 版本：`2.11.0`（release 後另有 4 個修正 commit，尚未切新版本）  
> 本文件不記錄：短片逐版生成流程、渲染除錯細節、token 用量。

---

## 1. 目前狀態

- `master` 已推送到 GitHub，最新 CI（`0ec4570`）為綠燈。
- 本機測試：`362 passed`。
- v2.11.0 已發佈，但 release **不包含**之後的修正：
  - `2dbd9dd`：中文數字劑量偵測
  - `9d60cf9`：訓練卡英文標籤與輸出
  - `6c68db4`：訓練卡動作主體裁切／精確取幀
  - `0ec4570`：crop 測試移除 numpy 依賴
- README 重寫與訓練卡示意圖已提交並推送（`f5a48ca`）。
- 工作區仍有大量未提交的訓練卡、短片與報告檔案；**不要直接 `git add .`**。
- 12 秒短片與其他影片原型（合計約 1.5 GB）仍只在本機，未進 repo。

---

## 2. 已完成的重要工作

### 2.1 訓練卡 / 提取器

- v2.11.0：四種卡片版式（A 雜誌 / B 教練板 / C 手帳 / D 瑞士）、OpenCLI 字幕 fallback、平台可靠性與 P0/P1/P2 修正。
- 訓練卡英文介面：`--lang en` 會切換卡片標籤、使用聲明與頁尾。
- 動作圖裁切：`crop` 支援、精確取幀、避免縮圖裁掉主體；英文動作名稱不再被省略號截斷；奇數動作末項跨欄。
- 這些程式與測試已 commit，勿重做。

### 2.2 README 重寫

- `README.md` 已改成 151 行、使用者導向的大白話版本。
- 不再放 CLI 參數、依賴、API、測試、架構等技術內容。
- 加入訓練卡示例圖：`assets/training-card-demo.png`。
- 已移除 GYMZONE 相關圖片與字樣；目前示意圖使用「男生進化論」的等長訓練卡。
- 目前 README 為**簡體中文**，與現有橫幅、卡片一致。
- 靜態預覽：`readme-preview.html`（由臨時腳本產生，尚未納入 repo）。
- **已 commit：`f5a48ca docs: rewrite README for end users`。**

### 2.3 4 動作訓練卡

- 新增 `prototypes/training-card/rendered/card-B-4actions/`：
  - 4 個動作，**2×2（上下各兩個）**。
  - 內容：俯臥撐最低點、深度分腿蹲、空心體保持、靠牆倒立。
  - 卡內補了「訓練順序」與「為什麼是 4 個」，避免 A4 中間空白。
  - 素材來源：B站 `BV14jxt6xEPE`，UP主「男生進化論」。
- 相關腳本：
  - `prototypes/training-card/make_4card.py`（產生卡片）
  - `prototypes/training-card/enhance_4card.py`（插入訓練順序／why 區塊）
- 卡片 PNG：`prototypes/video-12s/assets/card-02-4actions.png`
- **注意：目前 PDF 產生時間早於 `card.html`，仍是加入「訓練順序／why」之前的版本**，需要重出。

### 2.4 12 秒短片（成品）

- 成品：`prototypes/video-12s/renders/url-extract-12s.mp4`
- 無聲版：`prototypes/video-12s/renders/url-extract-12s-silent.mp4`
- 音軌：`prototypes/video-12s/renders/sound-design.wav`
- 第三段靜態圖：`prototypes/video-12s/third-scene.png`
- 專案：`prototypes/video-12s/`
- 短片細節不在此展開；目前只確認成品存在、12 秒、有聲。

---

## 3. 待辦

### P0 — 交付前必須處理

- [x] **Review README 與示意圖，確認後 commit**（已完成：`f5a48ca`）  
  - `README.md`
  - `assets/training-card-demo.png`
- [ ] **決定短片專案是否進 repo**  
  - `prototypes/video-12s/`、`video-5s/`、`video-6s-pixel/`、`video-6s-vortex/` 內含字型、frames、renders，合計約 1.5 GB，目前全部留在本機。  
  - 建議只保留最終 MP4 或放到 release artifact；不要把 `renders/frames/`、字型、暫存 PNG 全部 commit。
  - 若保留專案，先加 `.gitignore` 排除 `renders/frames/`、`*.wav` 等。
- [ ] **重出 4 動作卡 PDF**  
  - 目前 `card.html` 已加入訓練順序／why，但 PDF 是舊版。
  - 需用 `render_pdf` 重新從 `card-B-4actions/card.html` 產生 PDF，或重新跑完整卡片流程。

### P1 — 內容一致性

- [ ] **README 示意圖要不要換成 4 動作卡？**  
  - 目前 `assets/training-card-demo.png` 是 6 動作的等長卡。
  - 若專案現在主打「4 動作、2×2、一張 A4」，建議換成 `card-02-4actions.png` 並更新 caption。
- [ ] **README 語言**  
  - 目前簡體；若目標讀者偏繁體，需整份轉換。
- [ ] **預覽產生器**  
  - `readme-preview.html` 是臨時腳本產生的；如果 README 會持續改，建議把產生器放進 `tools/` 或移除這個檔案，避免日後過期。
- [ ] **版本發佈**  
  - v2.11.0 未包含 4 個 post-release 修正；若要對外發佈，建議切 `v2.11.1` 並更新 CHANGELOG。

### P2 — 清理

- [ ] 整理未追蹤的報告與舊資料：
  - `obsolete_skill_v261/`
  - 多份 `url-extract-*報告*.md`
  - `url-extract-analysis-report.md`
  - 根目錄的 `url-extract-精華_*.md`、`url-extract-實測成品_*.md`
- [ ] 決定 `prototypes/knowledge-card/`（Nano Banana 流程卡）是否保留；目前未 commit。
- [ ] 確認 `url-extract-12s1.mp4`、`url-extract-12s2.mp4` 等重複輸出是否刪除，只留主檔。

---

## 4. 重要檔案

| 路徑 | 用途 | 狀態 |
| --- | --- | --- |
| `README.md` | 使用者導向 README | 已 commit（`f5a48ca`） |
| `assets/training-card-demo.png` | README 訓練卡示意圖 | 已 commit（`f5a48ca`） |
| `HANDOFF.md` | 本交接文件 | 本次 commit |
| `readme-preview.html` | README 靜態預覽 | 未 commit |
| `prototypes/training-card/rendered/card-B-4actions/` | 4 動作卡 HTML/PDF/圖 | 未 commit |
| `prototypes/video-12s/renders/url-extract-12s.mp4` | 12 秒成片 | 未 commit |
| `url_extract/card_builder.py` | 卡片建置、裁切、精確取幀 | 已 commit |
| `url_extract/templates/card_base.css` | 卡片樣式、主體裁切、跨欄 | 已 commit |
| `tests/test_card_builder.py` | 卡片測試 | 已 commit |
| `CHANGELOG.md` | v2.11.0 與後續修正 | 已 commit |

---

## 5. 驗證方式

```bash
# 全部測試
python -m pytest -q

# README 預覽（若保留產生器）
# 重新產生 readme-preview.html 後開瀏覽器檢查

# 4 動作卡 PDF（重出後）
# 檢查 card-B-4actions/训练卡_等长力量_4动作.pdf 是否包含訓練順序／why
```

- 最後一次本機測試：**362 passed**。
- 最新 CI：`0ec4570` 綠燈；`f5a48ca` 推送後待 CI 結果。
- 發佈前請再跑一次 `python -m pytest -q`，確認沒有受未提交檔案影響。

---

## 6. 風險與注意

- **不要 `git add .`**：工作區有大量暫存報告、frames、字型與短片素材。
- 訓練卡畫面來自公開影片，頁尾已標示來源與個人學習用途；不要移除出處。
- 目前 README 示意圖與 4 動作卡是兩張不同的卡；若同時展示，請確認文案一致。
- v2.11.0 release 頁面與 `master` 已有差異；若使用者是從 release 下載，會缺少後續修正。

---

## 7. 建議的下一步

1. ~~確認 README 與示意圖，commit `docs: rewrite README for end users`~~（已完成 `f5a48ca`）。
2. 重出 4 動作卡 PDF，確認訓練順序／why 有進 PDF。
3. 決定短片只留 MP4 或保留完整專案；把 frames／字型排除在 git 外。
4. 清理未追蹤報告，切 `v2.11.1`（若需要對外發佈）。
