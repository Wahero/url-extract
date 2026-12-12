---
name: url-extract
description: 把链接（B站视频 / YouTube / 小红书 / 抖音 / GitHub 仓库 / 一般网页 / 腾讯微视）变成结构化 Markdown 精华文档，可选上传到 IMA 知识库。v2.10 变更：默认输出改为精炼结构化模式（--refined，默认即启用）——脚本抽剂量/动作/周计划/阈值/FAQ/文献/评测平台等可判定字段，模型写叙述段落，产出表格化要点文档，覆盖评测/硬件、运动、教学、科研四类题材，最终产物不含整块转写；需要完整版请显式说「完整」或加 --full。触发词：精华、总结、提取、生成精华、精简、精炼、结构化、要点版、简洁、concise、B站精华、YouTube摘要、GitHub总结、小红书精华、抖音精华、网页精华。
allowed-tools: Read, Write, Bash, WebSearch
---

> 🔒 **Bash 权限范围（权限最小化）**：本技能仅在本地调用提取 / 转写工具时使用 Bash，具体为 `yt-dlp`、`ffmpeg`、`whisper` / `openai-whisper`、`defuddle`（npm）、`npm`、`pip`、`python` / `python3`。**不会**执行任何用户未指定的任意系统命令。

# URL Extract — 通用内容精华抽取

把任何链接变成结构化 Markdown 草稿或精华文档。**支持 7 种来源**：B 站视频、YouTube、小红书、抖音、GitHub 仓库、一般网页、腾讯微视。**精炼模式必须由 Agent 补完并验证后才能写入本机／IMA；`--ima-raw-md` 用于提供最终 Markdown。**

> ⚠️ **学术测试版（Academic Preview）** — 当视频无字幕时，部分要点来自社区资料整合而非视频原声。正式参考请对照原始视频核实。

## 调用方式与模式选择

| 调用形式 | 行为 |
|---|---|
| `/url-extract 精华，<URL>` | **精炼结构化模式（v2.10 默认）**：脚本抽字段，Agent 补写叙述；不含完整转写。直接 CLI 的 `--md` 是待补写草稿，不是最终成品 |
| `/url-extract 精华，完整，<URL>` | **完整模式**：结构化精华文档（概览 + 内容 + 评论 + 参考资料 + 重要声明），即 v2.9 之前的默认行为 |
| `/url-extract 精华，精简，<URL>` | **旧版纯裁剪**（兼容开关）：只保留内容主体 + 末尾「重要声明」，省略概览表 / 评论 / 参考资料等其余章节 |
| `/url-extract 精华，精简，<URL>` ＋ 上传 IMA | 上传**精简版**到 IMA「RAW」知识库 |

**识别要点**：
- 出现「完整」「全文」「详细版」→ 走**完整模式**（`--full`）。
- 出现「精简」「简洁」→ 走**旧版纯裁剪**（`--concise`）。
- 其余（默认，含「精华」「精炼」「结构化」）→ 走**精炼结构化**（`--refined`，v2.10 起为脚本默认）。

**v2.10 变更**：**默认输出从「完整版」改为「精炼结构化版」**。
脚本层：`extract.py` 不带任何模式开关时即走 `--refined`；需要完整版请显式加 `--full`。
独立 CLI 的 `--md` 会为命中题材输出带 TODO／原文锚点的草稿；`--local-out` 与 `--ima-raw` 会拒绝这类草稿。补写后请以 `--ima-raw-md <最终文件>` 提供成品。
CLI 等价写法：

```bash
# 精炼结构化（默认，v2.10 起）
python3 extract.py "<URL>" --output result.json --md ./out.md

# 显式声明（等价）
python3 extract.py "<URL>" --output result.json --md ./out.md --refined

# 完整版
python3 extract.py "<URL>" --output result.json --md ./out.md --full

# 旧版纯裁剪（兼容）
python3 extract.py "<URL>" --output result.json --md ./out.md --concise
```

精简 ≠ 摘要：只做**结构裁剪**，不改写、不概括内容。**但结构化模式是例外**——它按题材重排为表格与要点，这是刻意的行为升级（见下文「精炼结构化模式」）。

## 零配置快速上手

```bash
# 1. 安装依赖
pip install -r requirements.txt        # Python（含 tenacity 重试）
npm i -g defuddle                      # 可选：自动探测也可

# 2. 抽取任意链接 → 输出 JSON
python3 extract.py "https://b23.tv/xxx" --output result.json

# 3. 一键上传到 IMA（可选，需先 export 凭证）
export IMA_OPENAPI_CLIENTID="你的ClientID"
export IMA_OPENAPI_APIKEY="你的APIKey"
python3 extract.py "https://b23.tv/xxx" --output result.json --ima-raw

# 4. B 站风控缓解（生产环境推荐）
python3 extract.py "https://b23.tv/xxx" --sessdata "你的SESSDATA" --wbi-sign on
```

## 支持来源

| 来源 | 检测规则 | 抽取方式 |
|---|---|---|
| **B站视频** | `bilibili.com` / `b23.tv` / `BV号` | 公共 API（视频信息/标签/字幕/评论）；官方字幕不可用时自动尝试 OpenCLI 自动字幕；SESSDATA cookie + wbi 签名 + tenacity 风控重试 |
| **YouTube 视频** | `youtube.com/watch?v=` / `youtu.be/` | yt-dlp dump-json + 字幕（推荐装 yt-dlp），无 yt-dlp 时降级到 noembed.com 公开代理 |
| **小红书笔记** | `xiaohongshu.com/discovery/item/` / `xhslink.com` / `xhslink.cn` | 视频笔记尽力尝试 CDN→ASR；平台链路可能变化，失败会标记 partial；图文笔记可能仅有基础信息 |
| **抖音视频** | `douyin.com/video/` / `v.douyin.com` / `iesdouyin.com` | 长链直接解析 video_id（无签名拿不到内容，强提示 WebSearch 补充） |
| **GitHub 仓库** | `github.com` | gh CLI → REST API → defuddle 三级降级 |
| **腾讯微视** | `weishi.qq.com` / 微信插件链接 | 微信 UA 模拟 + WebSearch 补充 |
| **一般网页** | 以上都不是 | defuddle CLI 一步提取（无 defuddle 时降级到 requests meta 提取） |

## 工作流程

### 步骤 1：运行抽取脚本

```bash
python3 extract.py "<链接>" --output /tmp/extract_result.json
```

脚本自动检测来源，输出 JSON。`source` 字段指示来源类型。

### 步骤 2：根据来源补充内容

读取 JSON 后按 `source` 字段走不同补充策略：

#### B站视频
- `subtitle.available=true` → 用 `subtitle.full_text` 作为核心素材；若 `subtitle.source=opencli-auto`，必须标注「自动字幕，非官方」
- `subtitle.available=false` → 脚本已尝试 OpenCLI 仍失败时，才用 WebSearch 搜索同标题社区文章 → defuddle 抓正文 → 整合还原；或 agent 自行生成完整 Markdown 后通过 `--ima-raw-md` 上传

**OpenCLI 字幕 fallback**：官方字幕不可用且 PATH / `OPENCLI_BIN` 能找到 `opencli` 时，脚本自动执行 `opencli bilibili subtitle <BV> -f json`；`BILI_OPENCLI_SUBTITLE=0` 可关闭，`BILI_OPENCLI_TIMEOUT` 默认 60 秒。OpenCLI 需要桌面 Chrome 登录态；失败不影响主流程。

**B站风控缓解**（推荐配置,生产环境必看）

- **症状**：extract 报 `BilibiliRiskControlError (code=-352/-412/-101)` 或 `HTTP 412`，表明 IP 触发 B 站风控；`BilibiliTransientError (HTTP 429/5xx)` 表示限流或上游暂时不可用
- **根因**：未登录 IP 高频请求被 B 站风控；429/5xx 多为平台限流或暂时故障
- **解法**（三选一）:
  1. **注入 SESSDATA cookie**（最有效）：
     ```bash
     # 方式 1：CLI 参数
     python3 extract.py "https://b23.tv/xxx" --sessdata "你的SESSDATA值"
     # 方式 2：环境变量（推荐 cron 场景）
     export BILIBILI_SESSDATA="你的SESSDATA值"
     export BILIBILI_BILI_JCT="bili_jct值"  # 可选
     export BILIBILI_DEDEUSERID="你的UID"   # 可选
     ```
     获取方式：浏览器登录 B 站 → DevTools → Application → Cookies → 复制 `SESSDATA`/`bili_jct`/`DedeUserID` 字段值
  2. **开启 wbi 签名**（无需登录，但有 1 次额外 nav 接口调用）:
     ```bash
     python3 extract.py "https://b23.tv/xxx" --wbi-sign on
     ```
  3. **降低频率 + 错峰**：cron 场景避免高峰期
- **重试机制**：默认 3 次指数退避（1s/2s/4s），对风控、429/5xx、连接错误与超时生效；普通 4xx 立即失败，不无界重试
- **错误码**：`E_RISK`（风控）/ `E_TRANSIENT`（限流或上游暂时错误）/ `E_NETWORK`（连接或超时）
- **边界**：不自动注入设备 Cookie、不绕过平台风控；无法继续时应等待、降低频率或取得合法授权后重试

#### YouTube 视频
- 优先：yt-dlp（需 `pip install yt-dlp`）拿完整元数据（title/channel/upload_date/view_count/like_count/description/字幕）
- 降级：noembed.com 公开代理，仅 title/author/thumbnail
- 字幕：自动下载 zh-Hans > zh-Hant > en 的 vtt 字幕，含轻量 WebVTT parser
- 输出：`templates/youtube.md.j2`（类似 B 站结构）

#### 小红书笔记（视频 CDN→ASR：尽力尝试，不能保证可用）

旧版实测（2026-09）记录了两种可能的短链解析路径：
- **iOS App 路径**：尝试解析 `oia.xiaohongshu.com/oia?deeplink=...` 中的媒体信息
- **Web 路径**：尝试从 SPA 页面状态中解析视频 CDN URL

这些路径的**当前可用性尚未被本次核实**，不应把旧实测当成平台现行保证。

**当前代码会尝试以下链路；平台接口或短链行为变化时可能失败，不能将「免登录完整转写」当成保证**：

```
xhslink.cn 短链
  ↓ curl 重定向 (User-Agent: iPhone Safari)
oia.xiaohongshu.com/oia?deeplink=...
  ↓ _parse_xhs_deeplink() 抽 h264 master_url + 封面
下载 .mp4 (h264 优先，h265 兜底，限 100MB)
  ↓ ffmpeg 抽 wav (16kHz 单声道)
apple-speech transcribe --language zh-CN
  ↓ STT 转写
成功时返回转写文本 + 时间分段 + 封面 + 元数据；失败时标记 partial 与失败阶段
```

**模板**：`templates/xiaohongshu.md.j2`（v2.6 升级：转写时显示完整文本 + 时间分段表格）

**字段**（成功路径返回）：
- `transcript`：完整转写文本
- `transcript_segments`：时间分段列表（每段含 `timestamp` + `substring`）
- `cover`：本地封面文件路径
- `video_url`：CDN 视频 URL
- `author_uid`：作者 UID
- `partial=False`：成功时不标记部分抽取

**降级**（CDN→ASR 链路失败时自动走）：
- `partial=True` + `pipeline_status='failed'` + `pipeline_stage`（失败阶段）
- 保留 v2.5 行为：只返回 item_id + 强 note 提示用户用 WebSearch 补充

**控制开关**（env var）：
- `XHS_VIDEO_CDN=0`：关闭视频 CDN 链路（默认开启）
- `XHS_ASR_ON_DEVICE=1`：强制 on-device STT（默认 server-side，速度慢但质量高；on-device 实测 90s 视频只返回最后 30s）

**外部依赖**（任意一个缺失时降级到 partial=True）：
- `ffmpeg`：抽 wav
- `apple-speech`：转写（macOS 14+ / iOS 17+ 自带）

**限制**：
- 仅视频笔记（`kind=='video'`）；图文笔记无 CDN 链接，走 partial 降级
- 视频下载上限 100MB
- ASR 转写超时 150s

#### 抖音视频（降级方案）
- 现实：需要 App 内置 UA + X-Sign 签名才能拿到内容
- 沙箱可做的：从长链 `douyin.com/video/{id}` 或 `modal_id=` 解析 video_id
- 模板：`templates/douyin.md.j2`（轻量，标记 partial=True）
- 用户补充方式：同小红书（WebSearch + defuddle）

#### GitHub 仓库
- 脚本已自动三级降级（gh CLI → REST API → defuddle）
- `note` 含 "defuddle" → 用了 defuddle 提取
- `note` 含 "全部失败" → 需换链接或人工补充

#### 腾讯微视
- **强制 WebSearch 补充**：用 `title` + `author` 搜索同话题公开报道
- 找到 URL 后用 defuddle 抓取报道正文

#### 一般网页
- defuddle 已一步提取完整正文（`content_markdown` 字段）
- 无需额外补充

### 步骤 2.5：训练卡（Teaching Card）— 教学题材专用

> 启用参数：`--card [ask|auto|off]`（默认 off）。用 `--card`（等价 `--card ask`）启用。

**判定**：脚本会扫描转写文本，命中「剂量片段 + 教学特征词」时判定为**教学题材且有剂量**，
结果写进结果 JSON 的 `card` 字段：

```json
"card": {
  "mode": "ask",
  "eligible": true,
  "dose_hits": 15,
  "marker_hits": 9,
  "evidence": ["剂量片段：20–40 秒、40–60 秒…", "教学特征词：动作、保持、发力…"],
  "doses": [{"dose": "20–40 秒", "kind": "时长区间", "context": "…"}],
  "personal_use_notice": "本训练卡仅供个人学习与私人参考使用，不得用于任何商业用途（不可商用）…"
}
```

**必须询问用户**（`--card ask` 模式，agent 行为准则）：

1. 若 `card.eligible == false` → 不询问，直接输出精华文档。
2. 若 `card.eligible == true` → **用 `ask_user` 询问用户是否生成训练卡**，不要擅自生成。
   问句示例：「这篇是教学题材且带剂量，是否额外生成一张可打印训练卡？可选版式 A 杂志编辑 / B 教练板（默认）/ C 训练手帐 / D 瑞士极简。」
   选项建议：生成 B（默认）/ 选 A / 选 C / 选 D / 只要精华文档。
   如果用户没特别指定版式，使用 `B`；`result.json` 的 `card.style` 会记录当前选择。
3. 用户同意后按下面「构建流程」执行；用户拒绝则正常输出精华文档。

**构建流程**（agent 负责判断动作与剂量，脚本负责抽帧与排版）：

```bash
# 2a) 自动组卡：不需要手写 card_content.json
python3 extract.py "<URL>" -o result.json --card auto \
    --card-video /path/to/video.mp4 --card-style B
#    → 脚本从 structured 的 actions / doses / plan / levels / safety 自动组卡
#    → result.json 的 card.result.content_source = "auto"

# 2b) 手动组卡（需要精细调整动作名/要点/帧位时）
python3 -m url_extract.card_builder --video /path/to/video.mp4 --content card_content.json \
    --out ./train_card --source-url "https://…" --keywords GYMZONE,bilibili \
    --hero-frame 12 --card-style B
# 产出：train_card/训练卡.pdf（A4 单页）+ card.html + card_img/*.jpg
```

**卡片版式**（`--card-style`）：

| 值 | 版式 | 特点 |
|---|---|---|
| `A` | 杂志编辑 | 奶油纸色、衬线标题、留白多 |
| `B` | 教练板（默认） | 深绿＋莱姆色、剂量最醒目 |
| `C` | 训练手帐 | 暖纸色、圆角、柔和绿色 |
| `D` | 瑞士极简 | 白底、黑线、严格网格、高可读性 |

`extract.py` 同样接受 `--card-style A|B|C|D`，默认 `B`。卡片也支持 `--lang en`：标签、使用声明与页尾会切换为英文，内容 JSON 请一并使用英文。

content JSON 结构（`plan` / `levels` 为可选，缺省时只显示「执行要点」面板）：

```json
{
  "title": "肌腱训练", "title_accent": "卡",
  "subtitle": "5 个动作 · 零器械 · 总计约 5 分钟",
  "eyebrow": "TRAINING CARD / 等长力量",
  "badges": [{"text": "每周 2–3 次"}],
  "hero_mark": "ISO", "hero_quote": "…", "hero_note": "…",
  "hero_stat": "7/10", "hero_stat_label": "长保持强度", "hero_frame": 12,
  "exercises": [{
    "name": "单杠悬垂", "en": "DEAD HANG", "goal": "上肢拉力链",
    "dose": "20–40 秒 × 2 组", "dose_note": "组间休息 1 分钟",
    "points": ["要点一", "要点二"], "advance": "进阶：加重而不是加时间",
    "frame": 96
  }],
  "tips": ["…"], "tips_title": "执行要点",
  "warn": "…",
  "plan_title": "本周安排",
  "plan": [{"day": "周一", "text": "俯卧撑 / 分腿蹲 / L 字支撑"}],
  "levels_title": "自测等级",
  "levels": [{"range": "< 15 秒", "text": "从跪姿开始"}],
  "source_lines": ["<b>来源</b>：…"]
}
```

**截图去水印**（脚本自动 + agent 复核）：

| 机制 | 说明 |
|------|------|
| 角标 logo | **跨帧一致性**检测：同一角落的叠加水印在所有帧位置固定（成对 IoU 高），场景内容则每帧不同 → 自动整块去除 |
| 斜向文字水印 | **旋转扫描 OCR**：把画面按 −45°…45° 旋转，让斜字变水平再识别，命中后反变换回原图坐标去除；关键字支持模糊匹配（容错 OCR 误读） |
| 模板匹配 | `--wm-template <图>` 提供水印素材，多角度匹配去除 |
| 手动补框 | agent 目视复核后，用 `--wm-rect "x0,y0,x1,y1"` 补掉漏网水印（像素坐标，可重复）；也可写 `--wm-rect "帧号:x0,y0,x1,y1"` 只补指定帧 |

**agent 必须目视复核**：生成后打开 `card_img/*.jpg` 逐张看一遍。
残留水印用 `--wm-rect` 补框重跑；**画面里的视频自身字幕/标注（如 "WALL SIT"、体线标注）不能误删**。

### 步骤 3：生成 Markdown 文档

直接调用 `extract.py` 末尾的 `_build_markdown_content(data, concise=False)` 即可（脚本本身已封装），或参照 `templates/` 下的来源模板。

输出文件名：`<来源前缀>精华_<标题>.md`（前缀见 `extract._SOURCE_PREFIX`）

> 交付前必须通过 `_validate_final_markdown()`：检查表格栏数、空章节、TODO／原文锚点，以及来源声明（GitHub／网页不得出现影片栏位；OpenCLI 自动字幕不得写成官方字幕）。未通过时 sink 会拒绝写入。

#### 精简模式（v2.7）

`--concise` 让 Markdown 只保留「内容主体 + 末尾重要声明」。透过 `data['concise']` 传递，**同时作用于 `--md`、`--local-out` 与 `--ima-raw`**，无需改各 sink。

各来源在精简模式下的保留 / 省略：

| 来源 | 保留 | 省略 |
|---|---|---|
| B站视频 | 视频简介、字幕全文（无字幕则「精华内容」占位提示） | 视频概览表、高赞评论、参考资料 |
| YouTube | 字幕内容、视频描述 | 视频概览表、参考资料 |
| 一般网页 | 正文内容 | 概览表、参考资料 |
| GitHub | README | 仓库概览表、参考资料 |
| 小红书 | 成功时为转写文本 + 时间分段；失败时标记部分抽取 | 封面图、参考资料 |
| 抖音 | 「部分抽取」提示与补充指引 | 参考资料 |
| 腾讯微视 | 视频信息与 WebSearch 补充指引 | 参考资料 |

> 精简模式**始终保留**末尾的「重要声明」（学术测试版声明）——这是硬性规则，不可省略。
> 精简模式下章节标题不带「一、二、三」序号（章节数减少后编号会断档且无意义）。
> `--local-out` 在精简模式下写出的文件名自动加 `_精简` 后缀（英文版 `_concise`），避免与完整版互相覆盖。
> JSON 输出会记录 `markdown_mode` 字段（`concise` / `full`）。

#### 精炼结构化模式（v2.9 起，v2.10 起为**默认**）

**解决的问题**：旧精简模式把字幕全文原样塞进文档，用户实际拿到的是「一大块没格式整理的文字」，不叫精简。

**分工（C 案：脚本抽字段 + 模型写叙述）**

| 谁 | 做什么 |
|---|---|
| 脚本（`url_extract/structured.py`） | 题材判定（评测/硬件、运动 / 教学 / 科研）、抽取**可判定字段**：剂量、动作标题、周计划、评估阈值、FAQ、安全提示、文献引用、评测平台硬件清单、原文锚点 |
| 模型（agent） | 只写**叙述部分**：定位、一句话结论、原理、原则、进展、局限——每节都附「原文锚点」供引用，写完删除锚点块 |

**章节骨架随题材变化**

| 题材 | 章节 |
|---|---|
| 评测 / 硬件 | 内容定位 · 一句话结论 · **评测对象与测试平台** · 关键性能数据 · 优势与亮点 · 短板与局限 · 适合谁/不适合谁 · 注意事项与避坑 · 常见疑问 · 参考依据 · 原片出处与版权 |
| 运动 / 健身 | 视频定位 · 一句话结论 · 核心原理 · **关键动作与剂量** · 训练法则 · 周计划 · 预期进展 · 自测与评估标准 · 常见疑问 · 安全提示 · 研究依据 · 原片出处与版权 |
| 教学 / 技能 | 内容定位 · 一句话结论 · 步骤要点 · 操作要领与常见错误 · 练习计划 · 掌握程度评估 · 常见疑问 · 注意事项 · 参考依据 · 原出处与版权 |
| 科研 / 论文 | 研究定位 · 核心结论 · 研究问题与背景 · 关键发现 · 方法与数据 · 证据强度与出处 · 局限与争议 · 常见疑问 · 原出处与版权 |

**agent 标准流程**

```bash
# 1. 抽取 + 生成骨架（脚本侧）
python3 extract.py "<URL>" --output result.json --md ./draft.md --refined
#    → stderr 打印题材判定与字段命中数；result.json 含 data['structured']（骨架 + 字段 + 转写工作稿），draft.md 是草稿
# 2. 读 result.json['structured']，把 draft.md 里的 TODO(结构化叙述) 段落补写成正文
#    （可用 python3 -m url_extract.structured result.json 查看骨架 JSON）
# 3. 写最终文档：只保留结构化内容，删掉所有 TODO 与「原文锚点」块
# 4. 验证最终文档后再上传 / 落地：
#    --ima-raw --ima-raw-md <最终md>
#    --local-out <目录> --ima-raw-md <最终md>
```

`--ima-raw`／`--local-out` 会拒绝含结构化 TODO 或「原文锚点」的未完成草稿。`--ima-raw-md` 必须指向已补写完成的最终 Markdown；此参数也可与 `--local-out` 一起使用。

**题材未命中时自动回退**：题材判定不落在四类之内 → 回退到旧精简模式（保留正文，避免丢信息），并在 `result.json` 的 `structured.fallback = true` 标记原因。

> **评测题材判定要点**：强特征词（显卡 / 显存 / 跑分 / 装机 / 硬件 / 帧率 / 评测 / 实测 / 测评）额外加权，避免被「游戏」「数据」这类泛词带偏；非评测题材不受影响（见 `tests/test_default_refined.py`）。
> **声明措辞纪律**：无字幕且**非 ASR**（即内容来自公开资料整合而非音轨转写）时，声明**不得**出现「ASR 转写整理」字样，须改用「依据视频简介、标签、评论区与公开资料整合还原」。

> `--local-out` 在结构化模式下写出的文件名加 `_精炼` 后缀（英文版 `_refined`）；必须同时提供最终 Markdown（`--ima-raw-md`）。
> JSON 输出会记录 `markdown_mode` 字段（`refined` / `concise` / `full`）、`markdown_status`（`draft` / `ready`）与 `structured` 骨架。

---

## ⛔ 硬性规则

1. **去除 meta tag**：MD 不得含 YAML frontmatter、HTML `<meta>` 标签
2. **不生成弹幕内容**：B 站视频弹幕不纳入精华
3. **B站评论必含子回复**：`top_sub_reply` 点赞数接近主评论时必须展示
4. **链接必须真实**：参考资料所有链接来自实际抓取结果
5. **时区**：所有时间显示为北京时间（CST，UTC+8）
6. **搬运视频标原出处**：搬运翻译类视频标注原 YouTube 链接
7. **微视强制降级**：必须走 WebSearch 搜索补充
8. **GitHub 限流降级**：API 限流时自动降级到 defuddle
9. **优先 defuddle**：一般网页和内容补充优先 defuddle 而非 WebFetch
10. **文档尾部声明**：所有 MD 必须附学术测试版声明（即使字幕完整）
11. **精简模式不豁免声明**：`--concise` 只省略「概览表 / 评论 / 参考资料」等章节，末尾「重要声明」必须保留
12. **训练卡必附私人使用声明**：训练卡页尾必须包含「仅供个人学习与私人参考使用，不得用于任何商业用途（不可商用）、不得转载、不得作为商业培训或产品素材」声明，由 `card_builder.PERSONAL_USE_NOTICE` 统一注入；页尾同时保留原视频出处与版权归属
13. **训练卡截图去水印**：训练卡内的画面截图必须去除平台/频道水印；去除后必须目视复核，漏网处用手动矩形补框；同时不得误删视频自身的字幕与教学标注
14. **结构化模式不豁免声明**：`--refined` 产出的文档末尾「重要声明」必须保留，且措辞必须与实际来源一致（ASR 转写 / 官方字幕 / 无字幕推断三者不可混用）
15. **结构化模式禁止整块转写**：最终文档**不得**出现字幕全文或连续大段原文；叙述部分必须改写为要点，引用只保留短句摘录（脚本侧由测试断言「任意 150 字连续原文不得出现」）
16. **不留转写留档**：「精炼结构化」是唯一交付物；**不得**额外产出「完整转写.md」之类的转写档案文件（转写只作为工作态留在 `result.json`）
17. **默认交付精炼结构化**：用户只说「精华」而未指明「完整 / 全文 / 详细」时，默认产出**精炼结构化版**，并说明完整版需显式索取；不得默认输出带完整概览表 + 全量评论 + 长参考清单的完整版
18. **声明措辞与来源一致**：内容若来自公开资料整合而非音轨转写，声明**不得**写「ASR 转写整理」；ASR / 官方字幕 / 公开资料整合三者措辞不可混用
19. **自动字幕不得冒充官方字幕**：`subtitle.source=opencli-auto` 时，文档必须写「自动字幕（OpenCLI），非官方」；官方字幕不可用时先试 OpenCLI，仍失败才转向社区资料
20. **最终 Markdown 必须通过验证**：写入 `--local-out`／`--ima-raw` 前检查表格欄数、空章节、TODO／原文锚点与来源声明；未通过时拒绝写入，先修正再交付

---

## IMA 知识库集成

### 凭证配置

```bash
export IMA_OPENAPI_CLIENTID="your_client_id"
export IMA_OPENAPI_APIKEY="your_api_key"
# 或运行引导脚本
python tools/ima_setup.py
```

> 凭证仅通过环境变量运行时传递，**不写入任何文件**。

获取地址：<https://ima.qq.com/agent-interface>

### 使用方式

```bash
# 上传 Markdown 到 RAW 知识库（推荐）
python3 extract.py "https://b23.tv/xxx" --output result.json --ima-raw

# 上传 agent 生成的外部 Markdown
python3 extract.py "https://b23.tv/xxx" --output result.json --ima-raw --ima-raw-md "./精华.md"

# 导入 URL 到指定知识库
python3 extract.py "https://example.com/article" --output result.json --upload-ima --ima-kb "我的知识库"

# 仅抽取（不导入 IMA）
python3 extract.py "https://b23.tv/xxx" --output result.json
```

### IMA v2.5.2 强化

- `api_call()` 自动重试：网络错误 / HTTP 5xx → tenacity 3 次指数退避（1s/2s/4s）
- 业务错误（HTTP 4xx / code != 0）抛 `ImaAPIBusinessError`，**不重试**
- 调优环境变量：`IMA_API_RETRY`（默认 3）/ `IMA_API_BACKOFF`（默认 1）
- COS 上传「SDK 优先 + Legacy 兜底」：`_cos_upload(prefer='auto')`，自动选 cos-python-sdk-v5

### IMA 模块文件

| 文件 | 说明 |
|---|---|
| `ima_client.py` | IMA OpenAPI 客户端 v1.4（tenacity 重试 + 类型注解 + ETag 判定） |
| `tools/ima_setup.py` | 凭证引导脚本，交互式输入 |

所有 IMA 请求仅发往 `https://ima.qq.com`，凭证永不出现在代码中。

---

## 依赖

- **Python 3.10+**（pyproject.toml 标 3.10+）：
  - 必需：`requests` + `beautifulsoup4` + `jinja2`（见 `requirements.txt`）
  - 可选（强烈推荐）：`tenacity`（B 站风控重试 + IMA API 重试）
  - 可选：`cos-python-sdk-v5`（IMA COS 上传 SDK 优先）
  - 可选：`yt-dlp`（YouTube 完整元数据 + 字幕）
- **Node.js 18+**（一般网页提取）：
  - 推荐：`defuddle`（`npm i -g defuddle`；脚本也支持自动探测 `npx defuddle`）
- **ffmpeg**（PATH）：小红书视频抽取链路需要
- **ASR backend**（小红书视频抽取需要，至少一个）：
  - **Apple 平台**（Mac / iOS）：自动用 `apple-speech`（Minis 沙箱内置 / Mac 装 Minis 客户端即可）
  - **跨平台**：装 `pip install openai-whisper`（自动 fallback）
  - **云端**：设 `GOOGLE_CLOUD_API_KEY` 环境变量（Google Cloud Speech-to-Text）

## 训练卡功能依赖（v2.8.0 起，可选）

仅在生成训练卡时需要：

| 依赖 | 用途 | 缺失时 |
|------|------|---------|
| `opencv-python`（cv2） | 水印检测（笔画掩码、跨帧 IoU）+ `cv2.inpaint` 修复 | 无 cv2 时跳过自动去水印，仅按手动矩形擦除 |
| `playwright` + Chromium | HTML → A4 PDF 渲染 | 无法生成 PDF，仅输出 card.html |
| `ffmpeg` | 抽帧（整段顺序解码，避免 DASH 分片 seek 偏移） | 无法取帧 |
| `tesseract`（eng） | 识别水平/斜向水印文字 | 仅保留角标 logo 检测与手动矩形 |

安装：
```bash
pip install -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com opencv-python-headless
pip install playwright && playwright install chromium
apt-get install -y tesseract-ocr
```

## ASR Backend 配置（v2.6.1 起跨平台兼容）

设计原则——**全平台兼容是基础，apple-speech 是 Mac/iOS 检测到时的优选路径，不限制项目整体功能**。

| 平台 | 推荐 ASR backend | 安装方法 |
|---|---|---|
| **Mac / iOS（Minis 沙箱）** | apple-speech（默认优选） | 沙箱内置；Mac 装 Minis 客户端即可 |
| **Linux / Windows / 其它 Mac** | whisper（默认 fallback） | `pip install openai-whisper` |
| **任意平台（云端）** | google-cloud-speech | 设 `GOOGLE_CLOUD_API_KEY` env var |

**控制开关**（env var）：

| env var | 默认 | 说明 |
|---|---|---|
| `XHS_ASR_BACKEND` | `auto` | `auto` 按优先级尝试可用 backend；也可强制指定 `apple-speech` / `whisper` / `google-cloud-speech` |
| `XHS_ASR_ON_DEVICE` | 未设 | apple-speech 专用：`1` 开启 on-device STT（实测有截断，默认 server-side） |
| `WHISPER_MODEL` | `base` | whisper 模型选择：`tiny` / `base` / `small` / `medium` / `large` |

**代码层面**：

- 新模块 `xhs_asr.py` 定义 `ASRBackend` 抽象基类
- 三个实现：`AppleSpeechBackend` / `WhisperBackend` / `GoogleCloudSpeechBackend`
- 调度函数：`transcribe_with_fallback(audio_path, language)` 自动按优先级尝试
- 检测函数：`is_apple_platform()` 返回 `True` 当且仅当 `apple-speech` 二进制存在

**Auto 模式 fallback 链**：

```
1. apple-speech（Mac/iOS）→ 可用时优先
  ↓ 失败 / 不可用
2. whisper（任意平台）→ 装了 openai-whisper 即可用
  ↓ 失败 / 不可用
3. google-cloud-speech（云端）→ 有 API key 即可用
  ↓ 全失败
→ pipeline stage=transcribe，partial=True 降级
```

## 项目结构

```
url-extract/
├── SKILL.md                  # 本文件
├── README.md                 # 项目说明（双语）
├── CHANGELOG.md              # 完整版本历史
├── SECURITY.md               # 安全策略与漏洞报告
├── COMMERCIAL.md             # 商业许可边界
├── REFACTOR_PROGRESS.md      # 2026-08-07 重构工作汇报
├── url_extract/              # 套件本體（extract.py / card_builder.py / ima_client.py / xhs_asr.py / templates/）
│   ├── card_builder.py       # 訓練卡構建器 v1.0（題材判定 / 去浮水印 / A4 PDF）
│   └── templates/            # Markdown 模板（Jinja2，14 个 = 7 中文 + 7 英文）+ 訓練卡模板
│       ├── train_card.html.j2 # 訓練卡模板（含私人使用 / 不可商用聲明）
│       ├── bilibili.md.j2 / bilibili_en.md.j2
│       ├── github.md.j2 / github_en.md.j2
│       ├── webpage.md.j2 / webpage_en.md.j2
│       ├── weishi.md.j2 / weishi_en.md.j2
│       ├── youtube.md.j2 / youtube_en.md.j2
│       ├── xiaohongshu.md.j2 / xiaohongshu_en.md.j2
│       └── douyin.md.j2 / douyin_en.md.j2
├── extract.py                # 向後相容入口（= url_extract.extract）
├── ima_client.py             # 向後相容入口
├── xhs_asr.py                # 向後相容入口
├── tools/ima_setup.py        # IMA 凭证引导
├── pyproject.toml            # Python 包元数据
├── requirements.txt          # 依赖清单
├── tests/                    # 256 个单元测试
│   ├── test_bilibili_cookie_retry.py   (24 用例)
│   ├── test_new_sources.py             (43 用例，含 XHS v2.6 16 个)
│   ├── test_ima_client.py              (7 用例)
│   ├── test_ima_retry.py               (22 用例)
│   ├── test_cos_sdk_etag.py            (6 用例)
│   ├── test_defuddle_fix.py            (5 用例)
│   ├── test_url_validation.py          (17 用例)
│   ├── test_refactor_13.py             (12 用例)
│   ├── test_templates.py               (10 用例)
│   ├── test_concise_mode.py            (20 用例，精简模式 zh + en)
│   ├── test_card_builder.py             (17 用例，訓練卡題材判定 / 去浮水印 / 聲明注入)
│   ├── test_a2_hardening.py / test_security_ssrf.py
│   └── fixtures/
└── .github/workflows/test.yml   # GitHub Actions CI（pytest 3.10/3.11/3.12）
```

## 测试与 CI

- **256 个测试**覆盖：B 站风控 / 新来源（含 XHS v2.6 视频抽取）/ IMA 重试 / COS SDK ETag / 模板渲染 / URL 验证 / defuddle 修复 / **精简模式（--concise，zh + en）** / SSRF 硬化 / **訓練卡（--card：題材判定 / 去浮水印 / 聲明注入）**
- **CI**: GitHub Actions 跑 pytest 矩阵（Python 3.10 / 3.11 / 3.12）
- **本地跑测试**：
  ```bash
  pip install -r requirements.txt
  python3 -m pytest tests/ -v
  ```

## 版本历史

详见 [CHANGELOG.md](CHANGELOG.md)

最近一次大规模重构：2026-08-07（详见 [REFACTOR_PROGRESS.md](REFACTOR_PROGRESS.md)）
- 8 个 PR 合并（PR #8-15）
- 4 个 issue 关闭
- 13 / 33 报告项修复
- 130 个测试（0 回归）
