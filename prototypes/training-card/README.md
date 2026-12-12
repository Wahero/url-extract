# 訓練卡樣式原型

同一份「6 個等長動作」內容，四種 A4 單頁版面。
**入口：** [index.html](index.html)

> 這些是樣式原型，不是最終量產模板。`FRAME` 區塊代表正式生成時替換的影片裁切圖；選定方向後再接回 `train_card.html.j2` 與卡片內容 JSON。

> **已接入正式模板（2026-12-12）**：`--card-style A|B|C|D`，預設 `B`。
> `rendered/A.html … D.html` 是用正式 Jinja 模板與 `sample-card.json` 產生的四版 HTML，可與原型對照。
> 真實影片幀與自動卡產物含第三方畫面，不隨 repo 提供；可用 `--card auto` 在本地生成。
> 重新產生樣板：`python prototypes/training-card/render_styles.py`。


## 四種方向

| 原型 | 性格 | 適合 |
|---|---|---|
| [A · 雜誌編輯](editorial.html) | 奶油紙色、襯線標題、紅色重點、留白多 | 貼牆、存檔、想要編輯感 |
| [B · 教練板](coach.html) | 深綠＋萊姆色、模組卡、劑量最醒目 | 健身房、快速掃視、勾選 |
| [C · 訓練手帳](notebook.html) | 暖紙色、圓角、柔和綠色 | 個人日常、手帳、打卡 |
| [D · 瑞士極簡](swiss.html) | 白底、黑線、藍色重點、嚴格網格 | 正式列印、分享、最高可讀性 |

## 預覽

### A · 雜誌編輯

![A · 雜誌編輯](screenshots/editorial.jpeg)

### B · 教練板

![B · 教練板](screenshots/coach.jpeg)

### C · 訓練手帳

![C · 訓練手帳](screenshots/notebook.jpeg)

### D · 瑞士極簡

![D · 瑞士極簡](screenshots/swiss.jpeg)

## 怎麼看

1. 直接打開 [index.html](index.html)，點「打開完整原型」。
2. 在原型頁按 `Ctrl/Cmd + P` 可列印 A4；頁面已設定 `@page A4 portrait`。
3. 四個原型都使用相同內容，方便只比較版面與層級。

## 建議

- 想要**有特色但不複雜**：A（雜誌）或 D（瑞士）。
- 想要**運動感與快速掃視**：B（教練板）。
- 想要**親和、日常使用**：C（訓練手帳）。

已接入正式模板：`--card-style A|B|C|D`，預設 `B`。正式模板位於 `url_extract/templates/train_card.html.j2` 與 `card_theme_*.css`；內容 JSON 欄位見 `SKILL.md` 的「步驟 2.5：訓練卡」。
