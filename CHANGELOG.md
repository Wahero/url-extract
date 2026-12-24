# Changelog

## [2.17.0] — 2026-12-24

### Added
- **提示词文档「人读版」形态**（`url_extract/promptdoc_brief.py`，`--prompt-doc-style brief` 为默认）
  - 每条提示词压成一行（`condense_one_line()` 取首句、超长截断），配「怎么用」三步与可选的「可以替换的视觉方案」小节，适合人读与直接复制；`full` 仍是工程版（原文全文 + 判定依据 + 完整待确认表）。
  - `--prompt-doc-variants <file>`：每行一个视觉方案，渲染成可替换清单。
  - `--prompt-doc-brief <file>`：JSON 数组 `[{"title":..,"brief":..}]`，按标题覆盖人读版的一行文案（人工精修优于自动截句）。
- 新增 `tests/test_promptdoc_brief.py`（6 個用例）；全套 422 個測試通過。
- 弱候選再收緊：Markdown 加粗標題/清單項、以句號收尾的完整陳述句不再進入待確認清單——待確認區只留真正「像提示詞但說不準」的條目。

## [2.16.1] — 2026-12-24

### Fixed
- **提示詞判定支援 Markdown 引用塊**：提示詞常寫在 `> …` 裡，原來只認「」『』“”引號，會整段漏掉；現在按「連續引用行」分組逐條提取（相鄰多條提示詞不再被併成一條）。
- **清單條目帶上階段標題**：提取時回溯引用塊之前的小標題（如「**P01 · 粗建模**」），清單裡直接顯示 P01/P02… 而不是提示詞開頭半句。
- **去重改為置信度優先**：同一段文字被多條規則命中時，留置信度高的那條，避免「明明判為提示詞卻被降級成待確認」。
- 弱候選過濾：標題行、表格行、超過 120 字的長段落不再進入待確認清單，清單不再被文檔正文淹沒。

### Added
- 新增 `tests/test_promptdoc_md.py`（5 個用例）；全套 416 個測試通過。

## [2.16.0] — 2026-12-24

### Added
- **提示詞文件（可選預設項）**：從視頻字幕 / 文章正文裡抽取可複用的提示詞，整理成一份獨立的「**提示詞生成提示詞文件**」——不是內容摘要，而是可填空模板：挑一條 → 替換 `{佔位符}` → 粘進模型 → 得到同類新內容。
  - 新增 `url_extract/promptdoc.py`：`detect_prompt_candidates()`（四檔判定：`explicit_quote` 原文明確標註為提示詞 / `quoted_instruction` 引號內祈使句 / `imperative_line` 獨立成段的祈使句 / `weak_mention` 只含關鍵詞）、`split_by_confidence()`、`render_prompt_doc()`。
  - 新增 CLI：`--prompt-doc {off,auto,ask}`（預設 `off`）、`--prompt-doc-out`、`--prompt-doc-threshold`（預設 0.70）。
    - `auto`：檢測到提示詞就自動生成文件；
    - `ask`：生成文件並把**存疑條目列到終端輸出**，由 agent 用 ask_user 讓使用者確認後再併入清單；
    - `off`：關閉（預設）。
  - `result.json` 新增 `prompt_doc` 區塊（路徑 / 已確認與待確認條目 / 候選明細），結構化骨架新增 `fields.prompts`，供 agent「判斷到有提示詞就自動匹配」。
  - 抽取結果與檔名沿用既有來源前綴：`<來源>提示詞_<標題>.md`，與精華主文档分開存放。
- 新增 `tests/test_promptdoc.py`（9 個用例）；全套 411 個測試通過。
- CLI 另加 `--prompt-doc-text`：從本地文本文件抽取提示詞——用於「提示詞只出現在畫面／OCR 文字裡」的情況（例如螢幕錄製視頻）。
- 判定標記收緊：中文「提示詞／指令」必須帶冒號或引號、英文 `prompt:` 必須帶冒號，避免把散文裡的 "prompt engineering" 誤判成提示詞。
- **GitHub 來源補抓 README 正文**（原先只取 stars/forks 等元資訊）：提示詞倉庫這類「正文全是模板」的倉庫，現在能被提示詞文件功能掃到。

## [2.15.1] — 2026-12-16

### Fixed
- **手动水印框坐标口径统一为 (x0, y0, x1, y1)**
  - 此前 `_inpaint()` 把框当成 (x, y, w, h) 处理，而 `--wm-rect` 文档与 `remove_watermarks_batch()` 说明写的是 (x0, y0, x1, y1)——同一个框被当成宽高解释，手动补框会覆盖掉远超预期的大片画面（实测把画面下方字幕整段糊掉）。
  - 现在：`_inpaint()` 按 (x0, y0, x1, y1) 处理；自动检测结果（原本给的是 x,y,w,h）与角标框在调用处统一转换成 (x0, y0, x1, y1)。
- **构建前清理残留的 `card_img/frame_*.jpg`**：上一次构建留下的帧不会被删掉，可能被当成新素材一起交付。

## [2.15.0] — 2026-12-15

### Added
- **照片卡模式**（图文笔记专用）：`content['photos'] = [{'src','caption'}]` → 自动切换到 `templates/card_photo.html.j2`（大图网格 + 说明面板 + 声明页尾），`photos_per_row` 控制每行张数。
- **`--embed-images`：把图片以 base64 内联进 HTML**（`card_builder.embed_local_images()`）
  - 使用**原始字节**内联（不重新编码、不缩放）→ 画质与源文件逐字节一致；产物是单文件 HTML，可单独分发/打印。
  - 修复了一个会静默丢图的坑：内嵌时必须把 `src="..."` 的收尾引号一并写回，否则 data URI 会吞掉后续属性，带 `=` 填充的 base64 图片会整张解码失败（表现为图片空白 + alt 文字外泄）。
  - 照片卡的 alt 属性改用 `striptags`，避免 caption 里的 HTML 标签破坏属性解析。
  - `_normalize_photo_sources()`：content 里可以用绝对路径或任意相对路径引用图片，构建时自动复制进 `<out>/card_img/` 并改写引用。
- 新增 `tests/test_photo_card.py`（3 个用例）；全套 402 个测试通过。

## [2.14.0] — 2026-12-15

### Added
- **微信公众号文章浏览器渲染路径**（`url_extract/wechat.py`）
  - mp.weixin.qq.com 对 requests / defuddle 一律返回「环境异常」验证页；现在 `extract_webpage()` 先走 Playwright + Chromium 渲染（微信内置 UA、414×896 视口、等待 4s），用 `page.evaluate` 取 `#activity-name` / `#js_name` / `#publish_time` / `#js_content.innerText` / `img[data-src]`。
  - 命中「环境异常」页视为失败，自动回退 defuddle；playwright 缺失时打印提示并回退。
  - 产出带 `rendered: true`、`image_list`（内嵌配图直链，出训练卡可直接下载）、`site: 微信公众号 · 账号名`；网页模板头部标注「（浏览器渲染）」并列出配图链接；声明措辞改写为「依据浏览器渲染取得的微信公众号原文正文整理」。
  - 关闭方式：`--no-browser` 或环境变量 `WECHAT_BROWSER=0`；`--self-test` 依赖检查新增 playwright / chromium，端点检查新增 wechat。
  - 网页来源的题材骨架首节标题由「视频定位」改为「内容定位」。
  - 新增 `tests/test_wechat_browser.py`（6 个用例）；全套 399 个测试通过。

## [2.13.0] — 2026-12-15

### Fixed
- **题材判定不再把内容运营类教程误判成运动**
  - 新增 `SPORTS_STRONG`（俯卧撑/深蹲/静蹲/股四头/腘绳/弹力带/每组/呼气/吸气…）强特征加权：命中才给运动题材加分。
  - 新增 `CONTENT_NEGATIVE`（涨粉/粉丝/账号/运营/文案/口播/选题/素材/爆款/钩子/脚本/剪辑/变现/日更/排版/模板…）负向词：命中则判给教学题材并压制运动分。
  - 运动置信度 <0.45 且教学有分时改判教学。
  - 实测：40 天涨粉类口播由 `sports(0.4)` → `tutorial(0.96)`；静蹲/抗阻类仍为 `sports(0.98~1.0)`。

### Added
- **默认交付改为「精炼精简版」**（`--sections {brief,full}`，默认 `brief`）
  - `structured.build_skeleton(data, brief=True)` 只给 4–6 节骨架（定位 / 一句话结论 / 关键动作与剂量 / 安全提示 / 出处与版权），对应「先交精简版，要细节再说完整版」。
  - `--sections full` 保留完整 12 节结构；`result.json` 新增 `sections_mode` 字段。
  - 新增 `tests/test_brief_default.py`（7 个用例）；全套 393 个测试通过。

## [2.12.2] — 2026-12-15

### Added
- **部位覆盖检查支持「主体框」判定**（`limb_check.check_limb_coverage(..., subject_box=...)`）
  - 原规则按画面绝对位置判断（下肢裁切底部 ≥90%、上肢裁切起点 ≤25%），遇到「顶部有大面积计时/肌群图、人物在画面中下部」的素材会误报。
  - 新增 `subject_box`（归一化 [x, y, w, h]，主体在原帧的位置）：给了它就按**主体是否被完整框住**判定——覆盖主体高度 ≥90%、且裁切底边不低于主体脚部、裁切顶边不高于主体头肩。
  - `audit_card_images()` 透传 `ex['subject_box']`，报告里一并回显。
  - 新增 `tests/test_limb_check_extra.py`（6 个用例）；全套 387 个测试通过。

### Changed
- SKILL.md「截图取景与部位覆盖检查」补充 `subject_box` 用法说明。

## [2.12.1] — 2026-12-15

### Added
- **训练卡截图的部位覆盖检查**（`url_extract/limb_check.py`）
  - `classify_exercise_part(exercise)`：按动作名 / 目标关键词把动作粗分为 `lower`（下肢：髋膝踝足）/ `upper`（上肢：含头部、颈肩臂）/ `full`（全身），也可用 `ex['part']` 显式指定。
  - `check_limb_coverage(part, crop, src_size)`：按部位校验取景——下肢动作裁切底部须到画面 ≥90%（脚/踝不被切）、上肢动作裁切起点须 ≤25%（头/肩不被切）、裁切高度均须 ≥30%。
  - `audit_card_images(exercises)`：批量出具覆盖报告，写入 `build_card()` 返回值的 `watermark_report['limb_coverage']`，有问题时打印 `[CARD][覆盖检查]` 警告。
  - content JSON 新增 `src_crop`（原帧归一化裁切坐标）字段用于校验。
  - 新增 `tests/test_limb_check.py`（12 个用例）；全套 382 个测试通过。

### Changed
- SKILL.md 新增「截图取景与部位覆盖检查」小节与硬性规则第 21 条。

## [2.12.0] — 2026-12-14

### Added
- **小红书免登录抽取新链路：SPA `__INITIAL_STATE__` + 平台字幕轨**
  - 2026-12-14 实测发现：discovery 页面（分享链接带 `xsec_token`）虽只是 SPA 外壳，但 `__INITIAL_STATE__` 里仍带完整 `noteData`——标题、描述、作者、互动数、封面、发布/更新时间，以及 `video.media.stream` 的 h264/h265 `master_url` 与 `video.mediaV2.video.subtitles` 字幕轨 URL。
  - 新增 `url_extract/xhs_state.py`（纯函数模块，可离线单测）：`parse_initial_state()` / `note_identity()` / `note_images()` / `note_interactions()` / `video_streams()` / `subtitle_tracks()` / `parse_srt()`。
  - `extract_xiaohongshu()` 新增「路径 0」：优先走状态链路，命中后直接返回 `partial=False`，并回填 `title / desc / author / interact / cover_url / video_url / duration_sec / publish_ts_ms`。
  - **字幕轨直取**：下载平台 `sns-subtitle-s2.xhscdn.com/*.srt` 并解析为全文 + 时间分段，`subtitle.source='platform-subtitle'`，**不经过 ASR**，省去 ffmpeg + whisper 依赖。
  - 旧 oia deeplink 链路（已下线）保留为兜底：状态链路拿不到内容时才继续尝试。
  - 模板 `templates/xiaohongshu.md.j2` 新增「抽取方式」分支与平台字幕专属表述；重要声明在平台字幕场景改写为「未使用 ASR，字幕由平台自动切分」，不再误称 ASR。
  - 新增 `tests/test_xhs_state.py`（9 个用例，纯函数无网络）；全套 370 个测试通过。

### Changed
- 版本号 2.11.0 → 2.12.0（`url_extract/extract.py`、`pyproject.toml`、`tests/test_concise_mode.py` 断言同步）。

## [Unreleased] — 2026-12-12

### Fixed
- 訓練卡題材偵測支援中文數字劑量（五秒 / 一分鐘 / 三十秒 / 六週），避免教學影片因字幕使用中文數字而被誤判為不合格。
- 訓練卡支援英文介面：`--lang en`（或 `card_builder --lang en`）會切換進階、執行要點、週計劃、自測、使用聲明與頁尾標籤為英文；內容 JSON 可維持英文。
- 訓練卡動作圖支援 `crop` 歸一化裁切與精確取幀，避免縮圖裁掉主體；英文動作名稱不再被省略號截斷，奇數動作末項自動跨欄顯示。

## [2.11.0] — 2026-12-12

### Added
- **B站官方字幕不可用時，自動嘗試 OpenCLI 自動字幕**
  - `fetch_bili_subtitle()`：官方字幕為空或接口異常（含 412）時，若 PATH / `OPENCLI_BIN` 有 `opencli`，自動執行 `opencli bilibili subtitle <BV> -f json`。
  - 回傳 `subtitle.source=opencli-auto`、`lan=「B站自动字幕（OpenCLI）」`，並標註「非 UP 主上傳的官方字幕」。
  - 可用 `BILI_OPENCLI_SUBTITLE=0` 關閉；`BILI_OPENCLI_TIMEOUT` 預設 60 秒；`OPENCLI_BIN` 可指定可執行檔。
  - `--self-test` 新增 `opencli` 依賴檢查。
  - 新增 `tests/test_opencli_subtitle.py`（9 個用例，涵蓋成功、關閉、失敗、官方字幕優先、接口異常 fallback）。

### Changed
- **結構化抽取優先使用字幕，不再把簡介與字幕混在一起**
  - `collect_text()` / `collect_body_text()`：有字幕時以字幕為主要素材，簡介僅在無字幕時使用，避免動作位置錯位與重複提綱。
  - 文獻抽取仍追加簡介，以保留作者與期刊資訊；只有《書名/影片名》而無作者、年份或研究規模的條目會被排除。
- **字幕式中文數字支援**
  - 劑量規則支援「四組」「二十秒」「四輪」等中文數字。
  - `extract_actions()` 支援「第一個保持動作\n名稱」與「這叫…」式字幕標題。
  - `extract_faq()` 支援沒有問號、以「嗎／呢／多久」結尾的問句。
  - `extract_levels()` 以換行切句；`TRIAL_RE` 修正「26 項研究」被拆成「2 項6」的問題。
- **FAQ 品質整理**
  - `extract_faq()` 去重（忽略標點差異）、限制為 8 條，並過濾「有人／那我们／然后／第二步」等敘事開頭。
  - 若截到的答案本身仍是問句，標為無答案，不硬湊。
- **運動欄位補強**
  - `extract_levels()` 可用前後文的「平均水平／很強」補抓 15~30 秒、30~60 秒門檻，並清理「再逐步提升」等前綴。
  - `extract_safety()` 合併相鄰碎片、去除「判斷三條安全規則」標題、合併呼氣／憋氣提示。
  - `_clean_action_doses()` 排除整堂課時（如 15 分鐘）、提示語「一次」與「到第十秒」等非處方文字。
  - 教學／科研題材不再把「398 個文件」這類數量詞當成劑量。
- **最終 Markdown 驗證器擴充**
  - 檢查表格欄數一致（支援 `\|` 轉義）、空章節、未完成 TODO／原文錨點。
  - 依來源檢查錯置欄位：GitHub／網頁不得出現影片字幕、UP 主、影片時長。
  - OpenCLI 自動字幕不得寫成「官方字幕」。
- **Windows CLI UTF-8**
  - `main()` / `self_test()` / `structured._main()` 會將 stdout／stderr 設為 UTF-8，終端日誌不再亂碼。
- **Golden fixtures**
  - 新增兩支真實 B 站影片的 fixture 與 `tests/test_golden_bilibili.py`，鎖定題材、動作、劑量、週計劃、FAQ 上限、安全提示、文獻與 `--full`／`--concise` 行為。
- **訓練卡四套版式**
  - 新增 `--card-style A|B|C|D`，預設 `B`（教練板）。
  - `A` 雜誌編輯、`C` 訓練手帳、`D` 瑞士極簡；四套共用 `card_base.css` 與各自 theme CSS。
  - 內容 JSON 新增可選 `eyebrow`、`hero_mark`、`hero_stat`、`hero_stat_label`、`dose_note`、`plan`、`levels`；缺少 `plan`／`levels` 時只顯示執行要點。
  - `render_card_html()` 支援 `style` 參數；`build_card()` 回傳 `card_style` 與 `card_style_label`。
  - 原型與可視化比較：`prototypes/training-card/`。
- **訓練卡自動組卡與 PDF 可靠性**
  - 新增 `url_extract/card_content.py`：從 `structured` 的 actions / doses / plan / levels / safety 自動產生卡片內容。
  - `extract.py --card auto` 現在只需 `--card-video`；未提供 `--card-content` 時自動組卡，並在 `card.result.content_source` 標記 `auto`。
  - `render_pdf()` 在 Playwright Chromium 缺失時自動回退系統 Chrome / Edge；可用 `CARD_BROWSER_CHANNEL` 指定。
  - 修正角標 logo 偵測只找亮字、漏掉白底黑字的問題（改用局部對比絕對值）。
- **平台可靠性**
  - B 站 HTTP 412 轉為 `BilibiliRiskControlError`；429/5xx 轉為 `BilibiliTransientError`；最多 3 次指數退避，普通 4xx 不重試。
  - `SourceError` 新增 `E_RISK` / `E_TRANSIENT` / `E_NETWORK` 分類，呼叫方可機讀。
  - B 站短鏈解析、微視頁面抓取改用 `safe_request`；抖音短鏈 HEAD 失敗時回退 GET，仍走逐跳驗證。
  - 不自動注入設備 Cookie、不繞過風控；無法繼續時回報等待或授權建議。
  - 新增 `tests/test_platform_reliability.py`（14 個用例）。

## [2.10.0] — 2026-12-12

### Changed
- **默認輸出改為「精煉結構化版」**（本條為用戶明確要求）
  - `extract.py` 不帶任何模式開關時即走 `--refined`；新增 `--full` 顯式回退完整版（概覽表 + 評論 + 參考資料），`--concise` 保留為舊純裁剪兼容開關。
  - SKILL.md 調用表重寫：`/url-extract 精華，<URL>` → 精煉結構化；`/url-extract 精華，完整，<URL>` → 完整版；`/url-extract 精華，精簡，<URL>` → 舊純裁剪。
  - 硬性規則新增第 17、18 條：默認交付精煉結構化版（完整版需顯式索取）；聲明措辭須與來源一致（ASR / 官方字幕 / 公開資料整合三者不可混用）。
- **結構化骨架子題擴充：新增「評測 / 硬件」題材**
  - `structured.py`：`PROFILE_KEYWORDS` / `PROFILE_LABELS` / `SECTION_SPECS` / `NARRATIVE_HINTS` / `ANCHOR_KEYWORDS` 新增 `review` 域。
  - 章節骨架：內容定位 · 一句話結論 · **評測對象與測試平台** · 關鍵性能數據 · 優勢與亮點 · 短板與局限 · 適合誰/不適合誰 · 注意事項與避坑 · 常見疑問 · 參考依據 · 原片出處與版權。
  - 新增 `_render_platform()`：從視頻簡介的硬件清單行解析成表格（確定性字段，無需模型）。
  - **強特徵加權**（`REVIEW_STRONG`）：顯卡 / 顯存 / 跑分 / 裝機 / 硬件 / 幀率 / 評測 / 實測 / 測評 額外 ×3，避免被「遊戲」「數據」這類泛詞帶偏。
- **FAQ 抽取不再把標題當問句**：新增 `collect_body_text()`，FAQ 只從簡介 / 正文 / 轉寫 / 標籤抽取（標題常寫成問句，此前會拼出假問答）。
- **聲明措辭修正**：無字幕且**非 ASR**（內容來自公開資料整合）時，聲明改用「並非由視頻音軌或畫面直接提取」，不再聲稱「ASR 轉寫整理」。
- 版本號同步：`url_extract/extract.py` 與 `pyproject.toml` 升至 `2.10.0`。
- 測試數 280 → **290**（新增 `tests/test_default_refined.py`，10 個用例）。

## [2.9.0] — 2026-12-12

### Added
- **精煉結構化模式 `--refined`**（取代「精簡 = 只裁剪 + 整塊轉寫」的預設行為）
  - `url_extract/structured.py`：新增 `detect_profile()`（題材判定：運動 / 教學 / 科研）、`extract_actions()`、`extract_doses()`、`extract_weekly_plan()`、`extract_levels()`、`extract_faq()`、`extract_safety()`、`extract_refs()`、`pick_anchors()`、`build_skeleton()`、`render_structured_markdown()`。
  - **C 案分工**：腳本抽**可判定字段**（劑量 / 動作標題 / 週計劃 / 評估閾值 / FAQ / 安全提示 / 文獻引用），模型只寫**敘述部分**（定位 / 結論 / 原理 / 原則 / 進展 / 局限），每節附「原文錨點」供引用。
  - **章節骨架隨題材變化**：運動（關鍵動作與劑量 / 訓練法則 / 週計劃 / 自測與評估標準 / 安全提示 …）、教學（步驟要點 / 操作要領與常見錯誤 / 練習計劃 / 掌握程度評估 …）、科研（研究問題 / 關鍵發現 / 方法與數據 / 證據強度 / 局限與爭議 …）。
  - `url_extract/templates/structured.md.j2`：結構化 Markdown 模板（頭部引用塊逐行組裝，聲明措辭按 ASR / 官方字幕 / 無字幕三分）。
  - `extract.py` 新增 `--refined`；JSON 輸出新增 `structured` 欄位（domain / profile / sections / fields / transcript）與 `markdown_mode=refined`；`--local-out` 檔名加 `_精煉` 後綴。
  - 工具入口：`python3 -m url_extract.structured result.json [--markdown]` 可單獨查看骨架。

### Changed
- **精簡類指令的預設實現**：由「純裁剪」改為「結構化」；舊 `--concise` 保留為兼容開關。
- **題材未命中自動回退**：三類題材都不命中時回退精簡模式（保留正文避免丟信息），並在 `structured.fallback=true` 標記原因。
- **硬性規則新增第 14、15、16 條**：結構化模式不豁免末尾聲明且措辭須與來源一致；最終文檔禁止出現整塊轉寫（測試斷言任意 150 字連續原文不得出現）；不留轉寫留檔檔案。
- **版本號同步**：`url_extract/extract.py` 與 `pyproject.toml` 升至 `2.9.0`；README 版本徽章同步。
- 測試數 256 → **280**（新增 `tests/test_structured.py`，24 個用例）。

## [2.8.0] — 2026-12-12

### Added
- **訓練卡功能 `--card [ask|auto|off]`**（教學題材 + 有劑量 → 詢問使用者是否生成可打印卡片）
  - `url_extract/card_builder.py`：新增 `detect_card_candidate()`（劑量片段 + 教學特徵詞雙門檻判定，預設劑量 ≥3 且教學詞 ≥3 且無負面詞），命中即判定為「教學題材且有劑量」。
  - **三層去浮水印**：`detect_static_corner_logos()`（跨幀 IoU 鎖定角標 logo，閾值 0.25）、`detect_watermark_boxes()`（關鍵字 OCR + ±45° 旋轉掃描 OCR + 模板匹配）、`remove_watermarks_batch()`（`cv2.inpaint` TELEA 修復）；支援 `rects` 為全幀 list 或逐幀 dict。
  - **手動補框** `--wm-rect "幀號:x0,y0,x1,y1"`：半透明斜向水印殘影由 agent 目視複核後逐幀補齊。
  - `render_card_html()` + `render_pdf()`：Jinja2 模板渲染 → Playwright/Chromium 輸出 **A4 單頁** PDF（循環縮放至 1 頁為止）。
  - `build_card()` 端到端：抽幀 → 去浮水印 → 選幀 → 排版 → PDF（附 `card.html` 與 `card_img/*.jpg`）。
  - **只認關鍵字白名單**：不使用「全大寫 token」等寬鬆判據，避免誤刪影片自身的標題字（如 `WALL SIT`）與教學標註。
  - `extract.py` 新增 `--card` / `--card-video` / `--card-content` / `--card-out` / `--card-keywords`；結果 JSON 新增 `card` 欄位（mode / eligible / dose_hits / marker_hits / evidence / doses / personal_use_notice）。
  - `--card ask` 只做判定與輸出證據，**由 agent 用 `ask_user` 詢問使用者**，不擅自生成；`--card auto` 需同時提供 `--card-video` 與 `--card-content`。

### Changed
- **硬性規則新增第 12、13 條**：
  - 訓練卡頁尾必須包含「僅供個人學習與私人參考使用，不得用於任何商業用途（不可商用）、不得转载、不得作為商業培訓或產品素材」聲明，由 `card_builder.PERSONAL_USE_NOTICE` 統一注入；頁尾同時保留原影片出處與版權歸屬。
  - 訓練卡截圖必須去除平台/頻道浮水印，且去除後必須目視複核、漏網處用手動矩形補框；同時不得誤刪影片自身的字幕與教學標註。
- **SKILL.md 新增「步驟 2.5：訓練卡」章節**：判定規則、`ask_user` 詢問流程、content JSON 結構、去浮水印三層機制表、專屬依賴表。
- **README 新增「🃏 教學視頻？順手給你印一張能貼牆上的卡片」章節**（中英雙語，大白話表述）：什麼時候出卡片、浮水印怎麼處理（含 `cv2.inpaint` 與殘影補框）、版權與不可商用底線、自己動手跑一遍。
- **版本號同步**：`url_extract/extract.py` 與 `pyproject.toml` 均升至 `2.8.0`（2.7.0 已被 `--concise` 精簡模式佔用）。
- `pyproject.toml` 新增可選依賴組 `card`（`opencv-python` / `pillow` / `playwright`）。
- 專案結構與測試數更新：`url_extract/card_builder.py`、`url_extract/templates/train_card.html.j2`、`tests/test_card_builder.py`。

### Tests
- 新增 `tests/test_card_builder.py`（17 項：題材判定門檻 / 劑量抽取 / 聲明文案注入 / 浮水印框檢測 / 模板渲染等）。
- 全量 **256 passed**（原 239 + 新 17）。

## [2.7.0] — 2026-11-21

### Added
- **精简模式 `--concise`**：Markdown 只输出「内容主体 + 末尾重要声明」，省略概览表 / 评论 / 参考资料等其余章节。
  - 透过 `data['concise']` 传递，**同时作用于 `--md`、`--local-out`、`--ima-raw`**，各 sink 无需改动。
  - `_build_markdown_content(data, concise=False)` 新增 `concise` 形参；`_build_context_for_source` 新增 `concise` 上下文字段。
  - 14 套模板（7 中文 + 7 英文）全部支持 `{% if concise %}` 分支；未知来源的通用 fallback 渲染器同步支持。
  - **重要声明在任何模式下都保留**（SKILL.md 硬性规则新增第 11 条）。
  - `--local-out` 在精简模式下写出的文件名自动加 `_精简` 后缀（英文版 `_concise`），避免与完整版互相覆盖。
  - JSON 输出新增 `markdown_mode` 字段（`concise` / `full`）。
  - **README / SKILL.md 新增精简模式说明**，含各来源「保留 / 省略」对照表；明确标注 **精简 ≠ 摘要**（只做结构裁剪，不改写、不概括内容）。
  - **20 个新单测**（`tests/test_concise_mode.py`）：覆盖 zh + en 两套模板、重要声明保留、`data['concise']` 通路、sink 文件名后缀。

### Fixed
- **Windows GBK 解码缺陷**：`run_defuddle()` 用 `subprocess.run(text=True)` 未指定 `encoding`，子行程 stdout 按系统 ANSI 码页（cp936/GBK）解码 → 中文网页触发 `UnicodeDecodeError` → 被误判为「defuddle 不可用」，结果标题为空、正文全丢。已显式指定 `encoding='utf-8', errors='replace'`。
  - 同文件另修两处同类缺陷：yt-dlp 分支临时文件按默认码页写入（后续却用 UTF-8 读）、`extract_github()` 的 `gh` CLI 调用未指定编码。

### Changed
- **版本号同步**：`url_extract/extract.py` 与 `pyproject.toml` 均升至 `2.7.0`。
- **README / SKILL.md 项目结构与测试数修正**：此前仍写「147 个测试」与旧的平面 `templates/` 布局，实际为 239 个测试 + `url_extract/` 套件 + 14 套模板。
- 全量 **239 passed**（原 219 + 新 20）。

## [2.6.5] — 2026-10-28

### A3 法律 / 合规硬化
- **新增 `COMMERCIAL.md`**：明确划分免费 MIT 开源版与付费 Premium 独立商业许可的授权边界（付费版闭源分发、非独占可撤销、不随 MIT 授权商标）。
- **README 新增「使用条款与免责声明 / Terms & Disclaimer」**（中/英）：用户须确保对来源内容有合法使用权、仅限个人学习研究、第三方内容版权归原所有者、付费版边界说明。
- README tests badge 修正为 213 passed。

### A2 护城河加固
- **知识库写入抽象 `KnowledgeSink`**：IMA 不再是单点故障。新增 `IMARawSink` / `IMAUrlSink` / `LocalMarkdownSink`（零依赖本地 Markdown 后备）；`--local-out DIR` 可并行写入本地，任一 sink 成功即视为成功，全失败才 exit 1。
- **来源健康探测 `--self-test`**：检查依赖工具（yt-dlp/ffmpeg/whisper/defuddle/node/npm）与关键端点可达性 + IMA 凭证配置，平台改接口时可即时发现。
- **异常隔离 `SourceError`**：`extract()` 将任意未捕获异常统一包装为带 `source`/`code` 的结构化错误（如 `E_EXTRACT_FAILED`），便于 Agent 调用方机读错误码。

### 测试
- 新增 `tests/test_a2_hardening.py`（7 项：SourceError 包装 / LocalMarkdownSink 写入 / 多 sink 逻辑 / self_test 健康）。
- 全量 220 passed（原 213 + 新 7）。

## [2.6.4] — 2026-10-28

### Security
- **SSRF 防护强化（`validate_url`）**：新增 IP 字面量归一化（覆盖 `127.1`、`2130706433` 十进制、十六进制等绕过写法）、私网/回环/链路本地/保留地址段检查、DNS 解析后私网段检查（fail-soft）、以及 `.internal` / `.local` / `.localhost` 后缀拦截。
- **重定向 SSRF 防护（`safe_request`）**：关闭 requests 自动跳转，改为手动跟随并**逐跳校验**目标主机，防止通过 `30x` 跳转到内网（含云元数据 `169.254.169.254`）。
- **库调用亦受防护**：公开入口 `extract()` 现会调用 `validate_url()`，不再仅 CLI 路径校验。
- **来源侦测修正（`detect_source`）**：由子串匹配改为基于 `urlparse` hostname 的后缀/精确匹配，修复 `youtube.com/watch?v=x&ref=github.com` 被误判为 GitHub 的问题。
- **新增 `SECURITY.md`**：漏洞报告渠道与已知安全边界说明。
- **`SKILL.md` 权限最小化**：注明 Bash 仅用于调用 `yt-dlp` / `ffmpeg` / `whisper` / `defuddle` / `npm` / `pip` / `python` 等本地提取与转写工具。

## [2.6.3] — 2026-10-28

### Fixed
- **关闭运行时自动安装依赖（安全合规）**：移除 `extract.py` 中运行时自动执行 `pip install yt-dlp` 与 `npm i -g defuddle` 的代码，改为缺失时给出明确的手动安装指引并自动降级。依赖改为可选：`pip install url-extract[media]`（yt-dlp）/ `[asr]`（openai-whisper）。
- **IMA 上传失败不再静默成功**：`--ima-raw` / `--upload-ima` 上传失败时 `main()` 现返回退出码 1，避免自动化误判为成功。
- **小红书语音转写标识诚实化**：输出模板现按实际 ASR 后端（Apple Speech / Whisper / Google Speech）标注，Windows / Linux 用户能清楚看到走的是本地 Whisper 而非 macOS 专属的 Apple Speech。

### Added
- **`--lang {zh,en}` 输出语言选项**：新增 7 套英文模板（`*_en.md.j2`），海外用户可生成英文 Markdown 文档（影响 `--md` 输出与 IMA 上传文档）。
- **`--md PATH` 选项**：额外输出一份 Markdown 文档到指定路径，内容受 `--lang` 影响。

### Docs
- README 诚实化：明确本项目输出的是「完整字幕 / 正文转录 + 元数据」，**不是 AI 摘要**；并补充 Windows / Linux 启用小红书完整转写所需的 ffmpeg + openai-whisper 安装说明。

## [2.6.2] — 2026-10-28

### Fixed
- **`pip install .` 不再失敗**：`setup.py` 原本是 IMA 憑證嚮導，會被 setuptools 當成打包腳本執行而卡在 `input()`。已移至 `tools/ima_setup.py`（PKG 打包改用 `pyproject.toml`）。
- **套件化補齊**：程式碼移入 `url_extract/`，`pyproject.toml` 改用 `packages.find` + `package-data`，`xhs_asr.py` 與 `templates/*.j2` 現在會一起被打包（之前安裝後小紅書 ASR 與模板渲染都會失效）。
- **Windows 上測試失敗**：`test_url_validation.py` 讀 `pyproject.toml` 未指定 encoding，繁中 Windows 以 GBK 解碼會拋 `UnicodeDecodeError`。
- **`safe_request` 文件與行為不一致**：docstring 寫「共 3 次」，實際為 2 次；現已改為與程式一致，並補上 `timeout=30` 預設值，避免無 timeout 請求卡死。
- **暫存檔洩漏**：小紅書 CDN→ASR 失敗時會在 `%TEMP%` 留下影片／音檔（單次可達 100MB）。現在失敗會自動清理；`XHS_KEEP_MEDIA=1` 可保留現場。

### Changed
- `safe_request` 現在會重試 HTTP 429 / 5xx（尊重 `Retry-After`，上限 10 秒），4xx 仍不重試。
- `tenacity` 列入正式依賴（原本只在 requirements.txt，安裝套件時會缺）。
- CI 矩陣加入 Windows（3.10–3.12），並新增 wheel 內容檢查，防止再次漏檔。

### Compatibility
- 根目錄保留 `extract.py` / `ima_client.py` / `xhs_asr.py` 作為向後相容入口，`python extract.py ...` 與 `import extract` 行為不變；新入口為 `url-extract` 命令。

## [Unreleased] — v2.6

### Added
- **小红书视频笔记自动 CDN→ASR 抽取（无需登录）**：
  - 关键发现（2026-09-09）：xhslink.cn 短链重定向时携带视频 CDN 直链 + 封面 + 作者 UID，无需登录即可下载。
  - 两条抽取路径：
    - **iOS App 路径**：重定向到 `oia.xiaohongshu.com/oia?deeplink=...`，query 是 URL-encoded JSON（`h5VideoPreloadInfo` 字段）
    - **Web 路径**：xhslink.cn 短链在桌面浏览器返回 SPA，`window.__INITIAL_STATE__` 含 `sns-video-*.mp4?sign=...` + `sns-webpic-*.jpg`
  - 抽取链路：`xhslink.cn → oia/web HTML → _parse_xhs_deeplink 抽 master_url → 下载 h264（h265 兜底，限 100MB）→ ffmpeg 抽 wav → apple-speech 转写 → 完整文本 + 时间分段`
  - 新增 5 个函数：
    - `_parse_xhs_deeplink(html_or_url)`：双路径 deeplink 解析
    - `_fill_xhs_result_from_video_dict(result, data, qs)`：JSON 字段填充 helper
    - `_download_xhs_video(cdn_url, save_path, max_bytes)`：流式下载 + 大小限制
    - `_ffmpeg_extract_audio(video_path, audio_path)`：抽 wav（16kHz 单声道）
    - `_apple_speech_transcribe(audio_path, language)`：调 `apple-speech` CLI 包装器
    - `_try_xhs_video_cdn_pipeline(link, parsed, save_dir)`：主流程编排
  - 模板升级 `templates/xiaohongshu.md.j2`：成功路径显示完整转写 + 时间分段表；partial 路径保留 v2.5 行为
  - 上下文新增字段：`transcript` / `transcript_segments` / `cover` / `video_url` / `author_uid` / `pipeline_status` / `pipeline_stage` / `pipeline_error` / `pipeline_files`
  - **16 个新单测**（`tests/test_new_sources.py`）：覆盖 deeplink 解析（iOS + Web 两条路径）/ pipeline 各 stage 失败降级 / 视频/非视频分流 / env var 控制
- **控制开关**（env var）：
  - `XHS_VIDEO_CDN=0`：关闭视频 CDN 链路（默认开启）
  - `XHS_ASR_ON_DEVICE=1`：强制 on-device STT（默认 server-side，质量高完整；on-device 实测 90s 视频只返回最后 30s）

### Changed
- **`extract_xiaohongshu()`**：v2.5 只返回 partial 元数据；v2.6 先尝试 CDN→ASR 链路，成功返回 `partial=False` + 完整 `transcript` + 元数据，失败降级到 v2.5 行为并记录 `pipeline_stage` / `pipeline_error`
- **`apple-speech` 默认模式**：去掉 `--on-device`（之前默认开启有截断 bug），改成 server-side ASR。设 `XHS_ASR_ON_DEVICE=1` 显式开启 on-device
- **依赖声明**：新增 `ffmpeg` + `apple-speech` 到 SKILL.md「外部依赖」段（任一缺失时静默降级到 partial）

## [v2.6.1] — 2026-09-09

### Added
- **跨平台 ASR backend 抽象**（解决 v2.6 仅 Mac/iOS 可用的平台限制）：
  - 新模块 `xhs_asr.py`：`ASRBackend` 抽象基类 + 3 个实现
  - `AppleSpeechBackend`：Mac/iOS（Minis 沙箱内置 apple-speech CLI）
  - `WhisperBackend`：跨平台（`pip install openai-whisper`，无平台限制）
  - `GoogleCloudSpeechBackend`：云端（需 `GOOGLE_CLOUD_API_KEY`，REST API 无 SDK 依赖）
  - 调度函数：`transcribe_with_fallback()` 按可用性自动 fallback
  - 检测函数：`is_apple_platform()` 仅在 apple-speech 二进制存在时返回 True
  - **28 个新测试**（`tests/test_xhs_asr.py`）：覆盖 backend 可用性检测 / Apple/Whisper/Google 转写 / fallback 链 / env var 控制
- **env var 控制**：
  - `XHS_ASR_BACKEND=auto|apple-speech|whisper|google-cloud-speech`
  - `WHISPER_MODEL=tiny|base|small|medium|large`（默认 `base`）

### 设计原则
- **全平台兼容是基础**：v2.6 把 XHS 视频抽取限制在 Minis iOS 用户，对 Linux/Windows/普通 Mac 用户不友好
- **apple-speech 是 Mac/iOS 检测到时的优选路径**：沙箱体验最佳（本地、低延迟、无 API key）
- **不能用某个 agent 限死项目整体功能**：任何 Python 用户都能用

### Changed
- `_apple_speech_transcribe()` 改为包装层，转调 `xhs_asr.transcribe_with_fallback()`（向后兼容）
- `_try_xhs_video_cdn_pipeline()` 改用 backend 抽象，自动选择最佳 ASR
- pipeline 结果新增 `asr_backend` 字段（`'apple-speech'` / `'whisper'` / `'google-cloud-speech'`）+ `is_apple_platform` 布尔

### Tests
- 总计 **179 passed**（v2.6 151 + v2.6.1 新增 28）
- 全平台测试覆盖：backend 检测、fallback 链、env var 优先级、可用性探测

## [v2.6.0] — 2026-09-09

### Fixed
- 修复 v2.5 `extract_xiaohongshu()` 完全无法获取内容的限制（图文笔记仍只能拿到 item_id，但视频笔记现在能拿到完整转写 + 时间分段 + 封面 + 作者 UID）
- 修复 apple-speech `--on-device` 模式的截断 bug（实测 90s 视频只返回最后 30s，约 149 字符；server-side 返回 432 字符完整转写 + 234 个时间分段）

## [v2.5.2] — 2026-08-07

### Added
- **新来源支持：YouTube / 小红书 / 抖音**（issue #4）：
  - **YouTube**：检测 `youtube.com/watch?v=` / `youtu.be/`，优先 yt-dlp (--dump-json + --write-auto-sub) 拿完整元数据 + 字幕，无 yt-dlp 时降级到 noembed.com 公开代理（仅 title/author/thumbnail）。含轻量 WebVTT parser。
  - **小红书**：检测 `xiaohongshu.com` / `xhslink.com` / `xhslink.cn`，重定向链解析 item_id + type（note/video）。无登录态拿不到内容，标记 partial=True，强提示 WebSearch 补充。
  - **抖音**：检测 `douyin.com` / `v.douyin.com` / `iesdouyin.com`，长链直接解析 video_id。无 X-Sign 签名拿不到内容，标记 partial=True，强提示 WebSearch 补充。
  - 3 个新模板：`templates/{youtube,xiaohongshu,douyin}.md.j2`
  - 32 个新单测：`tests/test_new_sources.py`（detect/resolve/extract/模板渲染/VTT 解析）
  - `_SOURCE_PREFIX` 加 3 个前缀：`YouTube精华_` / `小红书精华_` / `抖音精华_`
- **依赖**：`yt-dlp` 加入 `requirements.txt` 注释（不强制，未装自动降级 noembed）
- **yt-dlp 探测** `_resolve_ytdlp()`：复用 defuddle 模式，按 `YTDLP_BIN` env → PATH yt-dlp → `python -m yt_dlp` → `pip install yt-dlp --break-system-packages -i 阿里源` 顺序探测
- **Popen 临时文件**：`_run_ytdlp_dump_json` 用临时文件代替 PIPE，避免 yt-dlp spawn 子进程时 pipe 阻塞
- **B站风控缓解**（issue #3）：
  - 新增 `--sessdata` / `--bili-jct` / `--dedeuserid` CLI 参数 + `BILIBILI_SESSDATA` / `BILIBILI_BILI_JCT` / `BILIBILI_DEDEUSERID` 环境变量，注入 B站 Cookie 缓解风控。
  - 新增 `--wbi-sign on` 开关，开启后自动给 view/player wbi v2/reply 接口加 wbi 签名（无需登录）。实现参考 [socialsisteryi/bilibili-API-collect](https://github.com/SocialSisterYi/bilibili-API-collect/blob/master/docs/misc/sign/wbi.md)，含 1h mixin_key 缓存。
  - 新增 `BilibiliRiskControlError` 异常类，风控响应（code ∈ {-101, -352, -412, -799, -509, -1200}）自动抛错。
  - 新增 `tenacity` 重试：3 次指数退避（1s/2s/4s），仅对风控响应触发。
  - `fetch_bili_video_info` / `fetch_bili_tags` / `fetch_bili_subtitle` / `fetch_bili_top_replies` 全部走新的 `_bili_get()` 包装器，自动带 Cookie + wbi 签名 + 重试 + 风控检测。
  - 新增 `tests/test_bilibili_cookie_retry.py`：24 个单元测试覆盖 Cookie 注入 / 风控检测 / 重试 / wbi 签名 / 端到端集成。
- **依赖**：`tenacity>=8.0` 加入 `requirements.txt`（推荐装，不装也能跑只是失去重试能力）。
- **CI workflow**：新增 `timeout-minutes: 20` 防止单 job 卡死导致 matrix 撞 6h limit 取消。

### Fixed
- **`run_defuddle()` NameError 修复**：此前引用了未定义的模块级变量 `_DEFUDDLE_CWD` / `_DEFUDDLE_SHELL`，导致每次 defuddle 调用都抛 `NameError` 并被静默吞掉——网页正文提取永远降级到 requests meta 路径（只拿 title/description，无正文）。改为从 `_get_defuddle_cmd()` 缓存解包 cmd/shell/cwd。新增 `tests/test_defuddle_fix.py`：5 个回归测试覆盖 JSON/markdown 格式、cwd/shell 透传、npx 入口、defuddle 不可用降级。

### Changed
- **SKILL.md 重写**：删除过期的 `~/.workbuddy/...`、`<skill_dir>/scripts/deps`、`<managed_python>` 等硬编码命令路径；新增「零配置快速上手」段落；精简 frontmatter `description`。
- **defuddle 跨平台探测**：去掉 `~/.workbuddy/binaries/node/22.22.2/` 路径硬编码，按 `DEFUDDLE_BIN` 环境变量 → `PATH` 中的 defuddle → `PATH` 中的 npx → 自动 `npm i -g defuddle` 顺序探测。向后兼容旧的 workbuddy 布局作为 NODE_PATH 兜底。
- **模板拆 Jinja2**：`_build_markdown_content()` 由 270 行大函数拆为 `templates/{bilibili,github,webpage,weishi}.md.j2` + Python 端只负责拼 context + 选模板。未知 source 走通用 fallback。
- **依赖声明**：新增 `pyproject.toml` + `requirements.txt`（`requests`、`beautifulsoup4`、`jinja2`）。

### Added
- `_SOURCE_PREFIX` 常量集中维护输出文件名前缀。
- `tests/test_templates.py` + `tests/fixtures/*.json`：10 个单元测试覆盖所有来源分支。

- **CI workflow**：新增 `timeout-minutes: 20` 防止单 job 卡死导致 matrix 撞 6h limit 取消。

### Changed (PR #10)
- **CI workflow 安装依赖**：`Install dependencies` 步骤显式装 `tenacity`（之前是 requirements.txt 注释，runner 实际没装），并设置 `timeout-minutes: 20` 防单 job 卡死。

### Added (PR #11, issue #5)
- **ima_client.py v1.4：tenacity 重试**：
  - `api_call()` 用 tenacity `@retry` 装饰，3 次指数退避（1s/2s/4s，最多 10s）
  - 只对 `URLError` / `HTTP 5xx` 重试；HTTP 4xx / 业务 code != 0 → 抛 `ImaAPIBusinessError` 不重试
  - 通过环境变量 `IMA_API_RETRY`（默认 3）/ `IMA_API_BACKOFF`（默认 1）可调
  - 新增自定义异常：`ImaAPIRetryableError`（可重试）/ `ImaAPIBusinessError`（不可重试）
  - no-op fallback：tenacity 未装时装饰器是 pass-through
- **ima_client.py 全函数类型注解**：所有公开函数加 type hint（`tuple[str, str]` / `list[dict[str, Any]]` 等）
- **22 个新测试**：`tests/test_ima_retry.py` 覆盖 `_is_retryable` 14 个 + `api_call` 集成 5 个 + 辅助 3 个
- **修 bug**：`HTTPError` 是 `URLError` 子类，`_is_retryable` 检查顺序必须 HTTPError 先于 URLError

### Changed (PR #12, extract.py Phase 1 重构)
- **C3 模块级副作用移除（lazy init）**：删除模块级 `_DEFUDDLE_CMD = _resolve_defuddle()` / `_YTDLP_CMD = _resolve_ytdlp()`（之前 import 触发 npm install / pip install 30-180s）。改用 `_DEFUDDLE_CACHE` / `_YTDLP_CACHE` 首次调用时再解析。**`import extract` 从 30-180s 缩到 0.1s**
- **C2 `sys.exit(1)` → 异常**：`resolve_bvid` / `parse_repo` 失败 → 抛 `URLError` 而非 `sys.exit(1)`；`import requests` / `import jinja2` 直接 ImportError 自然抛出。`main()` 加 try/except URLError，库使用者可 try/except 捕获
- **C9 `_load_ima_client` 简化**：删除 `importlib.util.spec_from_file_location` 动态加载，改用模块级 `_IMA_CLIENT` + `_get_ima_client()`（首次调用 import + 缓存）
- **C6 版本号统一**：提取 `__version__ = '2.5.2'` 单一来源（与 pyproject.toml 同步），argparse / data / 默认值都引用
- **S2 URL 验证（防 SSRF）**：新增 `validate_url()`，白名单 http/https，黑名单 `localhost` / `127.0.0.1` / `169.254.169.254` / `metadata.google.internal`
- **E1 B站 3 API 并行化**：`extract_bilibili()` 用 `ThreadPoolExecutor(max_workers=3)` 并行 `tags` / `subtitle` / `replies` 三个独立请求（`video_info` 必须先做），串行 ~2-3s → 并行 ~0.5-1s
- **C8 重复 import 清理**：删除 `resolve_xhs_url()` 内 `import re as _re` / `import urllib.parse as _up`，全文替换为模块顶部 import

### Changed (PR #13, extract.py Phase 2 重构)
- **T3 HEADERS 拆分（防跨源 Referer 污染）**：拆 `BASE_HEADERS = {UA}` / `HEADERS (BILI_HEADERS) = {UA, Referer=B站}`。defuddle 降级路径改用 `BASE_HEADERS`（不带 B站 Referer，避免被跨源拒）
- **E4 非 B站路径加重试**：新增 `safe_request(method, url, max_retries=2, backoff=1.0, **kwargs)`，ConnectionError/Timeout 自动重试，HTTPError 不重试。环境变量 `EXTRACT_HTTP_RETRY` 可调。应用：fetch_youtube_noembed / resolve_xhs_url / defuddle fallback
- **E2 YouTube 合并 yt-dlp 调用**：用 `_run_ytdlp_combined` 单进程拿 metadata + 字幕（命令：`--dump-json --write-info-json --write-auto-sub --write-subs`），替代之前的 `_run_ytdlp_dump_json` + `_run_ytdlp_subtitle`。节省 3-5s 启动开销，总超时 102s → 60s
- **D1 删 main 分支**：删除 GitHub 上 1b944518 (v2.5) 的 main 分支（与 master 不同步，且非默认分支）

### Fixed (PR #15, _cos_upload_sdk 两个 bug 修复)
- **Bug 1 (ContentLength)**：旧代码传 int `ContentLength=file_size` 在某些 Python/SDK 版本下触发 http.client 报错。修复：不传 ContentLength，让 SDK 从 Body 自动计算
- **Bug 2 (SDK 返回判断错误, critical)**：cos-sdk-v5 成功返回的是 dict（含 ETag），不是带 status_code 属性的对象。旧代码 `getattr(response, "status_code", None) or response.get("status_code")` 永远返回 None，导致 **所有 --ima-raw 走 SDK 路径之前都误判失败**。修复：用 `response.get("ETag")` 判定成功
- 影响范围：自 PR #2 引入，所有 --ima-raw 走 SDK 路径之前都是 bug 状态

### Added (PR #12-15 测试)
- 17 个新测试（`tests/test_url_validation.py`）覆盖 validate_url 9 个 + 异常化 2 个 + lazy init 2 个 + 版本号 2 个 + ima cache 1 个 + 异常捕获 1 个
- 12 个新测试（`tests/test_refactor_13.py`）覆盖 HEADERS 3 个 + safe_request 5 个 + _run_ytdlp_combined 2 个 + defuddle fallback 1 个 + import 1 个
- 6 个新测试（`tests/test_cos_sdk_etag.py`）覆盖 ContentLength 1 个 + ETag 判定 5 个
- 新增 `tests/conftest.py`：autouse fixture 清理 extract 缓存（解决 lazy init 引入的 test 隔离问题）
- **总测试数 73 → 130，新增 57 个**

### Added (PR #14, docs)
- 新增 `REFACTOR_PROGRESS.md`：记录 2026-08-07 一天完成的 url-extract 重构工作（6 个 PR 详情 + 5 个技术亮点 + 报告进度 + 反思）

## [2.5.1] - 2026-08-04
- 修复 `--ima-raw` 在 B 站无字幕时仍上传空壳 Markdown 的 bug，增加安全守卫。

## [2.5] - 2026-07-22
- 修复 `_build_markdown_content()` 对 B 站无字幕视频只输出空壳的 bug，重写为来源感知的完整结构化输出。
- 新增 `--ima-raw-md` 参数，支持指定外部 Markdown 文件优先上传。

## [2.4] - 2026-07-21
- IMA 凭证改为仅从环境变量读取，不持久化存储。
- `--ima-raw` 上传完整 Markdown 文档（create_media → COS → add_knowledge）。

## [2.3] - 2026-07-20
- 新增 `--ima-raw`：抽取后自动导入 IMA「RAW」个人知识库，导入前搜索去重。

## [2.2] - 2026-07-20
- 集成 IMA OpenAPI：新增 `ima_client.py` + `setup.py`，支持 `--upload-ima` 一键导入知识库。

## [2.1] - 2026-07-20
- 集成 defuddle CLI 替代 WebFetch：网页一步提取、GitHub 降级、B 站/微视内容补充均用 defuddle。

## [2.0] - 2026-07-20
- 通用版发布：支持 B 站 / GitHub / 网页 / 微视 四种来源，平台无关设计。

## [1.0] - 2026-07-19
- WorkBuddy 专版（bili-extract），仅支持 B 站视频。
