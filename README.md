<div align="center">

# URL Extract

### 把「看不完」的内容，变成「读得完」的精华
### Turn "too much to watch" into "quick to read"

不用再花 40 分钟看一条 8 分钟就能读完的视频。
贴一条链接，拿回一篇干净、有结构、能存档的文字。

`B站` · `YouTube` · `小红书` · `抖音` · `微视` · `GitHub` · `任意网页`

<p align="center">
  <img src="assets/url-extract-banner.svg" alt="URL Extract — 把「看不完」的内容，变成「读得完」的精华" width="100%">
</p>

<sub align="center">头图为内置 SMIL 动效的 SVG（无 JS、无外部依赖）。若你的浏览器/GitHub 未播放动画，会静态显示，构图不受影响；静态版见 <a href="assets/url-extract-banner.png">PNG</a>。</sub>

[![Tests](https://img.shields.io/badge/tests-360%20passed-brightgreen)](tests/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![CI](https://github.com/Wahero/url-extract/actions/workflows/test.yml/badge.svg)](.github/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Version](https://img.shields.io/badge/version-2.11.0-blue)](CHANGELOG.md)

**[简体中文](#-简体中文) · [English](#-english)**

</div>

---

<a id="-简体中文"></a>

## 简体中文

### 这是什么？

你的一天，有多少时间被"无聊但好像该看"的内容吃掉了？

- 通勤时刷到的 30 分钟播客视频，其实核心就 5 条结论
- 收藏夹里 200 条小红书，想说"以后再看"，从此再也没打开
- 深夜躺在床上，屏幕亮得刺眼，但你真的还想再看一个小时的视频吗
- 想快速判断一个 GitHub 项目值不值得用，结果在读了一堆安装说明

**URL Extract 只做一件事：把任何一条链接，变成一篇可以直接阅读、可以直接存档的结构化文字。**

默认是**精炼结构化版**（要点 + 表格，不含整块转写）；想要**完整字幕 / 正文转录**的长文档，加 `--full` 即可。

从 **v2.10 起，默认进入「精炼结构化模式」**：脚本先抽取可判定字段，再由 AI 助手补写叙述。独立运行 CLI 时，草稿骨架保存在 JSON；加 `--md` 才会写出带 TODO 的 Markdown 草稿。草稿需补写并通过检查后，才能作为成品写入本机或 IMA。

想要**带完整字幕 / 正文转录**的长文档，加 `--full`；想要"浓缩成几条要点"这件事，从 v2.10 开始就是默认行为。

### 三种用法，看你当下的处境

#### 🌙 现在不方便看视频

在地铁上、在被窝里、在开会前的五分钟。把链接丢进去，几分钟后拿回一篇能直接读的精华。**眼睛比耳朵自由** —— 可以扫读、可以回看、可以在任何一秒钟停下。

#### 📌 这条内容很好，但今天没时间

一键抽取 → 存成文字 → 躺进你的知识库。**好东西不漏，时间不挤。**

#### 🗂 我要的是一份能搜索的资料库

一天看十条，一个月就是三百条，半年后你只会记得"好像看过"。抽成文字后可以直接归档（目前支持 **IMA 知识库**一键入库），从此**可以被搜到、被引用、被整理**，而不是消失在收藏夹深处。

### 它支持什么

| 你手上的链接 | 你会拿到 |
|---|---|
| **B 站视频** `b23.tv/xxx` | 结构化要点文档（默认）／ 视频概览 + 字幕内容整理 + 标签与评论要点（`--full`）；官方字幕不可用时，若本机有 OpenCLI，会尝试自动字幕 |
| **YouTube** `youtu.be/xxx` | 完整字幕 + 播放量 / 点赞 / 时长 / 发布日期 |
| **小红书** 视频笔记 | 尝试 CDN→ASR 转写；链路与 ASR 依赖可能变化，失败时会标为部分结果 |
| **小红书** 图文笔记 | 基础信息（正文抽取仍有限，见下方诚实说明） |
| **抖音** `douyin.com/video/xxx` | 视频 ID 与基础信息，正文可能不完整 |
| **腾讯微视** | 基础信息 + 公开报道补充 |
| **GitHub 仓库** | 这个项目到底是做什么的、值不值得用 |
| **任意网页** 博客 / 新闻 / 公众号文章 | 去广告去杂讯后的正文精华 |

> 一次贴一条，输出一篇。多个链接也可以依次批量跑。
> 输出语言可用 `--lang en` 切换为英文（默认中文）。

### 输出长什么样

**默认（v2.10 起）：精炼结构化模式。** Agent 工作流由脚本抽字段、AI 助手补写要点；独立 CLI 将草稿骨架写入 JSON，指定 `--md` 时会输出带 TODO 的 Markdown 草稿：

```markdown
# 标题

> 来源 · 作者 · 时长 · 发布时间 · 结构化题材

## 内容定位            ## 一句话结论
## 评测对象与测试平台  ## 关键性能数据
## 优势与亮点          ## 短板与局限
## 适合谁 / 不适合谁   ## 注意事项与避坑
## 常见疑问            ## 参考依据        ## 原片出处与版权

---

> ⚠️ 重要声明
    始终保留
```

**你能拿它做什么：** 直接读 / 存成 Markdown / 丢进知识库 / 交给 AI 继续加工。

### 想看完整字幕 / 正文转录？用 `--full`

`--full` 保留 v2.9 之前的完整结构（概览表 + 评论 + 参考资料 + 整段转写）：

```markdown
# 标题

> 来源 · 作者 · 时长 · 发布时间

## 一、概览
    一眼看懂这篇文章/这条视频在讲什么（含关键数据表）

## 二、完整字幕（转录）
    视频的完整字幕文本，按原文呈现，不再需要边看边记

## 三、参考资料
    所有来源链接，方便你回去核对原文
```

### 「精炼」到底做了什么？

「精炼」不等于「把一大块转写甩给你」。精炼模式会先判定题材，再由脚本把可判定的信息抽成表格——模型只负责把原理、结论、进展写成要点。

| 题材 | 脚本抽出的表格 |
|---|---|
| **评测 / 硬件** | 评测对象与测试平台、关键性能数据、优势与亮点、短板与局限、适合谁 / 不适合谁、注意事项与避坑 |
| **运动 / 健身** | 剂量、动作清单、周计划、评估阈值、FAQ、安全提示、文献引用 |
| **教学 / 技能** | 步骤要点、操作要领与常见错误、练习计划、掌握程度评估、FAQ |
| **科研 / 论文** | 关键发现、方法与数据、证据强度、局限与争议、FAQ |

- 最终文档**不含整块转写**，也不会额外产出「完整转写.md」之类的转写档案。
- 题材不在四类之内（vlog、闲聊等）会自动回退到旧的精简模式，正文不会丢。
- 想保留旧行为（纯裁剪）仍然可以：`--concise`。

### 只想留内容主体？用 `--concise`

旧版纯裁剪：只留**内容本身**，概览表 / 评论 / 参考资料全部省略：

```markdown
# 标题

> 来源 · 作者 · 时长 · 发布时间

## 二、完整字幕（转录）
    只留内容主体，概览表 / 评论 / 参考资料全部省略

---

> ⚠️ 重要声明
    始终保留
```

> **精简 ≠ 摘要。** `--concise` 只做**结构裁剪**（去掉概览表、评论、参考资料），**不删改一个字的内容**，也不做任何 AI 概括。字幕有多长，精简版就有多长。
>
> 想要"浓缩成几条要点"，那是**默认行为**（精炼结构化版），不是 `--concise`。

### 🃏 教学视频？顺手给你印一张能贴墙上的卡片

以前你丢一个健身、康复、训练类的视频链接进来，拿到的是一篇**文字总结**——读是读完了，
但真想照着练的时候，还得自己回想"那个动作到底做几组来着"。

从 v2.8 开始多了一个选项：**顺手给你印一张卡片。**

A4 一页，横向排开几个动作，每个动作配一张**从视频里截出来的真实画面**、一条醒目的剂量
（"30–60 秒 × 3 组"）、几句"怎么做"的要点，右下角还有一块"执行要点 & 进度"。
打印出来贴墙上，或者塞进手机备忘录，练的时候瞄一眼就行。

#### 什么时候才会出现这张卡片？

不是所有视频都配得上卡片，所以流程是**先判断，再问一句**：

1. 脚本先读一遍转写文本，看有没有**剂量**（`20–40 秒`、`× 3 组`、`每周 2–3 次`）
   和**教学**（`动作`、`保持`、`发力`、`要领`）这两类特征。
2. 两边都不够 → 判定为**普通内容**，不出卡片，你拿到的还是老样子的精华文档。
3. 两边都够 → 判定为**教学题材**，但**不会自己闷头做**——助手会先问你一句：
   「这篇带剂量，要不要顺便来张训练卡？」你说要才做，你说不要就当没这回事。

> 为什么多这一问？因为卡片是额外产物，要抽帧、要修图，耗时耗力。不是人人都要，
> 先问一句反而更礼貌。

#### 卡片上那些截图，水印怎么处理？

从视频里截出来的画面，上头通常压着平台 logo 和一圈斜着的半透明水印字。
卡片是给自己看的，所以这些得抹掉。做法分三层：

| 麻烦 | 怎么办（大白话） |
|---|---|
| 右上角的平台 logo | **同一个位置每帧都不动** → 把多帧摆在一起比一比，那个"每帧都一模一样"的地方就是 logo，直接抹平 |
| 斜着的半透明水印 | 把画面**转个角度**让字变正 → OCR 认字 → 认出是水印就转回原位抹掉（认字用了模糊匹配，`GYMLONE` 也能认成 `GYMZONE`） |
| 抹完还有残影 | 手工补：把残影的坐标框出来再抹一次（`--wm-rect "帧号:x0,y0,x1,y1"`） |

补图用的是 `cv2.inpaint`（类似修图软件里的"内容填充"），把字迹那块的像素按周围颜色补平。

**一句实话**：半透明水印不一定一次就抹得干净，所以流程里硬性要求**生成完必须过一遍眼**
（逐张看 `card_img/*.jpg`），漏的补个坐标框重来。这条不能省，否则卡片上会留痕。

顺带说个容易踩的坑：判断"这是不是水印"**不能只看是不是大写英文**——不然视频自己的标题字
（比如画面角上写着 `WALL SIT`）会被当成水印一起抹掉。所以只认你指定的关键字白名单。

#### 版权和底线（这条是强制的）

卡片页尾会自动盖上：

> **使用声明：本训练卡仅供个人学习与私人参考使用，不得用于任何商业用途（不可商用）、不得转载、不得作为商业培训或产品素材。**

同时保留原视频出处，以及"画面版权归原作者"的说明。

说白了：**这是给你自己看的学习笔记，不是用来二次传播或者拿去卖的东西。**
去水印只动平台叠加层，出处该留还留。

#### 想自己用？

```bash
# 脚本会判定是不是「教学题材 + 有剂量」，结果写进结果 JSON 的 card 字段；
# 训练卡默认关闭，用 --card 开启询问（--card ask 等价）
python3 extract.py "https://www.bilibili.com/video/BVxxx/" --card

# 你说"要"之后，可直接自动组卡（不需要 card_content.json）：
python3 extract.py "https://www.bilibili.com/video/BVxxx/" --card auto \
    --card-video video.mp4 --card-style B

# 或手动提供内容 JSON：
python3 -m url_extract.card_builder --video video.mp4 --content card_content.json \
    --out ./train_card --keywords GYMZONE,bilibili --card-style B
# 产出：训练卡.pdf（A4 单页）+ card.html + card_img/*.jpg（已去水印）
```

卡片版式可选 `A` 杂志编辑 / `B` 教练板（默认）/ `C` 训练手帐 / `D` 瑞士极简；`extract.py` 也接受 `--card-style`。卡片支持 `--lang en`，会同步切换卡片标签与使用声明为英文。

需要的额外依赖（都可缺，缺了降级）：`opencv-python`、`playwright` + Chromium、`ffmpeg`、`tesseract`。
完整参数表与内容 JSON 结构见 [SKILL.md](SKILL.md) 的「步骤 2.5：训练卡」。

### 接上知识库 / 存到本地

| 你想怎么做 | 效果 |
|---|---|
| 想要一份精华文档存进知识库 | `--ima-raw`：完整／精简模式可直接上传；精炼模式须加 `--ima-raw-md ./final.md` |
| 想自己先改一改再入库 | `--ima-raw --ima-raw-md ./final.md`：优先上传已完成的最终版本 |
| 只想**记下这条原始链接** | `--upload-ima`：把网址导入指定知识库 |
| 想存成**本地 Markdown 文件**（不依赖任何云服务） | `--local-out ./out`：完整／精简模式可直接写入；精炼模式须同时提供已完成文件 `--ima-raw-md ./final.md` |
| 只想要**内容主体**，不要概览/评论/参考资料 | `--concise`：旧版纯裁剪，可与上面任意一项叠加使用 |
| 想要**带完整转写**的长文档 | `--full`：保留概览表 + 评论 + 参考资料 + 整段转写 |

> 多个目标可同时生效：例如 `--ima-raw --local-out ./out --ima-raw-md ./final.md`，云端与本地各存一份。精炼草稿会被拒绝写入。
> 精简模式下 `--local-out` 写出的文件名会自动加 `_精简` 后缀（英文版为 `_concise`），精炼结构化模式加 `_精炼`（`_refined`），不会与完整版互相覆盖。

**入库准备（只需一次）：** 到 [IMA 开放平台](https://ima.qq.com/agent-interface) 微信扫码登录，拿到 Client ID 与 API Key，设成环境变量即可。**凭证不会写进任何文件、不会留存，会话结束即失效。**

### 怎么用起来？

**方式一：作为 AI 技能安装（推荐）**

如果你用 AI 编程助手（Claude Code、Codex 等），它可以作为一项技能直接装上，之后你只需要说一句"帮我把这个链接变精华"：

```bash
npx skills add Wahero/url-extract
```

**方式二：作为独立命令行工具**

```bash
pip install -r requirements.txt

# 默认输出精炼结构化版（v2.10 起）
python3 extract.py "https://b23.tv/xxx" -o result.json

# 完整版：概览表 + 评论 + 参考资料 + 整段转写
python3 extract.py "https://b23.tv/xxx" -o result.json --full

# 输出英文版文档（适合海外来源或团队）
python3 extract.py "https://b23.tv/xxx" -o result.json --lang en

# 先输出精炼草稿供 Agent 补写；未完成草稿不会写入本机或 IMA
python3 extract.py "https://b23.tv/xxx" -o result.json --md ./draft.md

# 将已经补写完成的文档写入本机（也可同时加 --ima-raw）
python3 extract.py "https://b23.tv/xxx" -o result.json --local-out ./out --ima-raw-md ./final.md

# 只导出单篇 Markdown 文件
python3 extract.py "https://b23.tv/xxx" -o result.json --md ./note.md

# 旧版纯裁剪：只保留内容主体 + 重要声明，省略概览/评论/参考资料
python3 extract.py "https://b23.tv/xxx" -o result.json --concise
python3 extract.py "https://b23.tv/xxx" -o result.json --concise --local-out ./out

# 完整／精简模式可直接上传；精炼模式需提供已完成的最终 Markdown
export IMA_OPENAPI_CLIENTID="你的ClientID"
export IMA_OPENAPI_APIKEY="你的APIKey"
python3 extract.py "https://b23.tv/xxx" -o result.json --ima-raw --ima-raw-md ./final.md

# 检查各平台支持状态（依赖是否齐全、接口是否可用）
python3 extract.py --self-test
```

需要的东西不多，主要依赖 Python 3.10+。YouTube 建议额外装 `yt-dlp`，网页正文抽取建议装 `defuddle`。缺了也能跑，只是效果会打折 —— 程序会自动降级，不会直接失败。

### 诚实说明：它能做到什么，做不到什么

我们不想让你用完才发现"原来不行"。

| 情况 | 实际表现 |
|---|---|
| **小红书笔记** | 图文正文抽取有限；视频笔记会尽力尝试 CDN→ASR，但链路可能因平台变化失败，失败时返回部分结果 |
| **抖音** | 没有签名的情况下拿不到完整正文，只能给出基础信息并标注"内容不完整" |
| **YouTube 字幕** | 依赖自动生成的中文字幕；**完全没有字幕时无法转写** |
| **B站自动字幕** | 官方字幕不可用时，若本机有 OpenCLI，会尝试读取 B站自动字幕；自动字幕可能有误识，文档会标注「非官方」 |
| **小红书语音转写** | 依赖可用的媒体链路、ffmpeg 与 ASR backend；平台端点和本地依赖可能变化，转写结果需核对 |
| **语音转写本身** | 机器识别，难免有错字漏字。**医学、法律、金融等专业内容，请务必回看原视频或咨询专业人士** |
| **内容精炼 / 摘要** | 默认进入精炼结构化模式；CLI 先产生待 Agent 补写的草稿，未完成草稿不会写入本机或 IMA。`--full` 输出完整材料；`--concise` 只做结构裁剪，不改写、不概括内容 |
| **声明措辞** | 三种来源分别措辞：官方字幕 / ASR 转写 / 公开资料整合，**不会混用**；无字幕且非 ASR 时，文档会明说内容并非取自音轨或画面 |
| **内容来源** | 当某条链接本身无字幕、无正文时，部分内容会由公开资料整合而来，**并非全部来自原视频的音频或画面** —— 需要精确引用时请核对原文 |

一句话：**它是一把很好的"省时间"工具，不是"替代原始信息"的工具。**

### 许可与商用（License & Commercial）

- 本仓库的**开源版本**以 [**MIT License**](LICENSE) 发布（SPDX: `MIT`），免费使用、修改、分发，只需保留版权与许可声明。
- **第三方付费包与高级版本**（如将来在 Agensi.io 等市场上架的 Premium Pack）以**独立的商业许可**发布，不属于本 MIT 开源仓库的一部分。
- 项目名称 "URL Extract" 与相关标识不随 MIT 许可授权，未经授权不得用于衍生项目的宣传或冒充官方。
- 本项目与 B 站、YouTube、小红书、抖音、腾讯等平台**无任何隶属或合作关系**，请遵守各平台服务条款，仅将本工具用于**个人学习与研究**，尊重原作者版权。
- 问题反馈与安全漏洞报告：请通过 [GitHub Issues](https://github.com/Wahero/url-extract/issues) 提交。

### 使用条款与免责声明（Terms & Disclaimer）

- **使用前提**：你须确保对所要抽取的来源内容拥有合法的访问与使用权（含平台服务条款、原作者授权）。本工具**不授予**任何内容的使用权。
- **用途限制**：本工具仅供**个人学习与研究**使用，不得用于商业再分发、规避平台技术措施或侵犯他人权益的行为。
- **内容版权**：抽取得到的文字、字幕、转写内容，其版权归原作者 / 平台所有；本工具仅做技术性提取，不构成对任何权利的转让或许可。
- **付费版本边界**：未来上架的 Premium 付费版本（如 Agensi.io 上的 Premium Pack）以独立商业许可提供，与本项目 MIT 开源代码分属不同授权体系；购买付费版本不代表获得本仓库代码的任何额外权利，亦不授予商标使用权（详见 [COMMERCIAL.md](COMMERCIAL.md)）。
- **风险自担**：使用本工具产生的任何后果（含因平台规则变更导致内容不可用、账号风险等）由使用者自行承担。

### 声明

- 当前版本为**学术测试版（Academic Preview）**，不建议用于生产环境或关键业务。
- **训练卡产物**（`--card`）附「仅供个人学习与私人参考使用，不得用于任何商业用途（不可商用）」声明，页尾保留原视频出处与版权归属。
- **精炼结构化版（默认）不含整块转写**：内容以要点与表格呈现，**不保留原话逐句**，需要引用原话请加 `--full` 或回看原视频。
- 抽取质量受原内容质量影响很大 —— 原视频本身水分多，抽出来也只能是"浓缩的水"。

---

<div align="center">

**把时间还给自己。**
内容看不完，不代表你要看完全部。

</div>

---

<a id="-english"></a>

## English

### What is this?

How much of your day gets eaten by content you "feel you should watch"?

- A 30-minute podcast video from your commute that really has just 5 takeaways
- 200 saved Xiaohongshu posts marked "read later" — never opened again
- Lying in bed at night, screen too bright, wondering if you really want another hour of video
- Trying to judge whether a GitHub repo is worth using, and getting stuck in install docs

**URL Extract does exactly one thing: turn any link into clean, structured, archivable text.**

Not a one-line summary. Not machine translation. What you get is the **full transcript plus metadata** — organized, sectioned, with an overview — ready to read the moment it arrives.
It does **not** re-summarize the content with AI. If you want condensed bullet points, that is an optional next step (hand it to your host AI, or wait for the optional refinement feature in a future Premium version).

### Three ways to use it

#### 🌙 When you can't watch a video right now

On the subway, in bed, five minutes before a meeting. Drop in a link, get back a readable digest in minutes. **Your eyes are freer than your ears** — skim, re-read, pause at any second.

#### 📌 Great content, but no time today

Extract → save as text → straight into your knowledge base. **Nothing gets lost, no time gets squeezed.**

#### 🗂 You want a searchable library

Ten items a day is three hundred a month; six months later all you remember is "I think I saw that." Once extracted, you can archive directly (currently supports one-click upload to the **IMA Knowledge Base**) — searchable, quotable, organized, instead of buried in your bookmarks.

### What it supports

| Your link | What you get |
|---|---|
| **Bilibili** `b23.tv/xxx` | Structured digest (default) / video overview + organized subtitles + tags & comment highlights (`--full`); if official subtitles are unavailable and OpenCLI is installed, auto-subtitles are attempted |
| **YouTube** `youtu.be/xxx` | Full subtitles + views / likes / duration / publish date |
| **Xiaohongshu (RED)** video notes | Best-effort CDN→ASR transcription; platform endpoints and local ASR dependencies may change, and failures produce partial results |
| **Xiaohongshu** image-text notes | Basic info only (text extraction still limited — see honest notes below) |
| **Douyin** `douyin.com/video/xxx` | Video ID and basic info; full text may be unavailable |
| **Tencent Weishi** | Basic info + public-report enrichment |
| **GitHub repos** | What this project actually does, and whether it's worth using |
| **Any web page** blogs / news / articles | Clean body text, ads and noise removed |

> One link in, one article out. Multiple links can be processed in batch, one by one.
> Output language can be switched to English with `--lang en` (default: Chinese).

### What the output looks like

**Default (since v2.10): refined structured mode.** In the Agent workflow, the script extracts fields and the Agent writes the narrative. Standalone CLI stores the draft skeleton in JSON; `--md` writes a Markdown draft with TODO slots. Complete it before using an output sink:

```markdown
# Title

> Source · Author · Duration · Published · Structured topic

## Positioning          ## One-line conclusion
## Test platform        ## Key performance data
## Strengths            ## Limitations
## Who it's for         ## Caveats & pitfalls
## FAQ                  ## References          ## Source & rights

---

> ⚠️ Important Disclaimer
    Always kept
```

**What you can do with it:** read it / save as Markdown / feed your knowledge base / hand it to another AI.

### Want the full transcript? Use `--full`

`--full` restores the pre-v2.10 structure (overview table + comments + references + the whole transcript):

```markdown
# Title

> Source · Author · Duration · Published

## 1. Overview
    What this is about at a glance (with key data table)

## 2. Full Transcript
    The video's complete subtitle text, presented verbatim — no need to watch and take notes

## 3. References
    All source links, so you can verify against the original
```

### What "refined" actually does

"Refined" doesn't mean "here's a big blob of transcript". The script first detects the topic, then extracts every decidable field into tables — the model only writes the conclusion, the reasoning, the limitations.

| Topic | Tables the script extracts |
|---|---|
| **Review / hardware** | Test platform, key performance data, strengths, limitations, who it's for, caveats & pitfalls |
| **Sports / fitness** | Doses, move list, weekly plan, assessment thresholds, FAQ, safety notes, citations |
| **Tutorial / skill** | Steps, key points and common mistakes, practice plan, mastery criteria, FAQ |
| **Research / paper** | Key findings, method & data, strength of evidence, limitations & disputes, FAQ |

- The final document **contains no verbatim transcript block**, and no extra "full transcript.md" archive is produced.
- If the topic isn't one of the four (vlogs, chit-chat), it falls back to the old concise mode so no content is lost.
- The old behaviour (pure trimming) is still available: `--concise`.

### Don't want all those sections? Use `--concise`

Legacy pure trimming — keep **the content itself** and drop the overview table, comments, and references:

```markdown
# Title

> Source · Author · Duration · Published

## 2. Full Transcript
    Content body only — the overview table, comments, and references are dropped

---

> ⚠️ Important Disclaimer
    Always kept
```

> **Concise ≠ summary.** `--concise` only **trims structure** (drops the overview table, comments, and references). It **does not rewrite or summarize a single word** of the content. The transcript is as long as it was.
>
> Want it "condensed into a few bullet points"? That's the **default** now (the refined structured version), not `--concise`.

### 🃏 Teaching video? Get a printable card on the side

You drop in a fitness, rehab, or training video and you get back a **written summary** — fine to read,
but the moment you actually want to *follow along*, you're trying to remember "how many sets was that again?".

Since v2.8 there's an option: **it can also print you a card.**

One A4 page, the moves laid out side by side, each with a **real frame pulled from the video**, a bold dose
("30–60 sec × 3 sets"), a few "how to do it" cues, and an "execution notes & progress" box in the corner.
Print it, stick it on the wall, or drop it in your phone notes — glance at it while you train.

#### When do you actually get a card?

Not every video deserves a card, so the flow is **decide first, then ask once**:

1. The script reads the transcript looking for **doses** (`20–40 sec`, `× 3 sets`, `2–3 times a week`)
   and **teaching cues** (`move`, `hold`, `drive`, `key point`).
2. Not enough of either → it's **ordinary content**, no card; you still get the usual digest.
3. Enough of both → it's **teaching material**, but it **won't just quietly make one** — the assistant asks first:
   "This one has real doses in it — want a printable training card too?" You say yes and it builds one; you say no and nothing happens.

> Why the extra question? A card is a bonus artifact: it means pulling frames and retouching images, which takes time.
> Not everyone wants it, so asking first is just polite.

#### What about the watermarks on those screenshots?

Frames pulled from a video usually carry a platform logo and a diagonal semi-transparent watermark across them.
The card is for your own eyes, so those come off. Three layers:

| The nuisance | How it gets handled (plain English) |
|---|---|
| Platform logo, top corner | **It never moves between frames** → line several frames up side by side, and whatever looks *identical every time* is the logo → flatten it out |
| Diagonal translucent text | **Rotate the frame** until the text sits level → OCR reads it → if it's the watermark, rotate back and erase it (matching is fuzzy, so `GYMLONE` still reads as `GYMZONE`) |
| Leftover ghosts | Patch by hand: box the ghost's coordinates and erase again (`--wm-rect "frame:x0,y0,x1,y1"`) |

The cleanup uses `cv2.inpaint` (the same "content fill" you know from photo editors), painting over the text pixels using the surrounding color.

**Honestly:** a translucent watermark doesn't always come off clean in one pass, so the workflow **requires a visual check**
after generation (open every `card_img/*.jpg`), and any leftover gets patched with a coordinate box and a re-run. That step is not optional — otherwise the card ships with traces on it.

One trap worth mentioning: deciding "is this a watermark?" **cannot rely on "is it uppercase?"** — otherwise the video's own title text
(say `WALL SIT` printed in the corner) gets erased along with the watermark. Only your own keyword list counts.

#### Copyright and the line you shouldn't cross (mandatory)

Every card ends with a stamped notice:

> **Notice: For personal study and private reference only. Not for any commercial use, not for redistribution, not as commercial training or product material.**

The original video's source and a "footage belongs to the original creator" note are kept too.

Plainly: **this is a study note for you — not something to re-share or sell.**
The watermark removal only touches platform overlays; the attribution stays where it belongs.

#### Want to drive it yourself?

```bash
# The script decides whether it's "teaching material with doses" and writes the verdict into
# the result JSON's card field. Cards are off by default; use --card (same as --card ask).
python3 extract.py "https://www.bilibili.com/video/BVxxx/" --card

# After you say yes, auto-build the card (no card_content.json needed):
python3 extract.py "https://www.bilibili.com/video/BVxxx/" --card auto \
    --card-video video.mp4 --card-style B

# Or provide a hand-authored content JSON:
python3 -m url_extract.card_builder --video video.mp4 --content card_content.json \
    --out ./train_card --keywords GYMZONE,bilibili --card-style B
# Output: 训练卡.pdf (single A4 page) + card.html + card_img/*.jpg (watermarks removed)
```

Card styles: `A` editorial / `B` coach (default) / `C` notebook / `D` Swiss. `extract.py` also accepts `--card-style`. Cards support `--lang en` to switch labels and notices to English.

Extra dependencies (all optional, everything degrades gracefully): `opencv-python`, `playwright` + Chromium, `ffmpeg`, `tesseract`.
The full flag list and the content JSON schema live in [SKILL.md](SKILL.md) under "Step 2.5: Training Card".

### Connect a knowledge base / save locally

| What you want | How |
|---|---|
| Archive a digest document | `--ima-raw`: full/concise modes upload directly; refined mode requires `--ima-raw-md ./final.md` |
| Edit it yourself first | `--ima-raw --ima-raw-md ./your.md`: your version takes priority |
| Just **remember the link** | `--upload-ima`: imports the URL into a chosen knowledge base |
| Save as a **local Markdown file** (no cloud needed) | `--local-out ./out`: full/concise output writes directly; refined mode also requires a completed file via `--ima-raw-md ./final.md` |
| Only want the **content body**, no overview/comments/references | `--concise`: legacy structural trimming, combinable with any of the above |
| Want the **full transcript** in a long document | `--full`: overview table + comments + references + the whole transcript |

> Multiple targets can combine: e.g. `--ima-raw --local-out ./out --ima-raw-md ./final.md`. Unfinished refined drafts are rejected by both sinks.
> In concise mode, files written by `--local-out` get a `_concise` suffix; the refined structured mode uses `_refined`. Neither ever overwrites the full version.

**One-time setup:** sign in at the [IMA Open Platform](https://ima.qq.com/agent-interface) with WeChat, get a Client ID and API Key, and set them as environment variables. **Credentials are never written to any file and never persisted — they expire when the session ends.**

### How to use it

**Option 1: Install as an AI skill (recommended)**

If you use an AI coding assistant (Claude Code, Codex, etc.), install it as a skill and just say "turn this link into a digest":

```bash
npx skills add Wahero/url-extract
```

**Option 2: Run it yourself**

```bash
pip install -r requirements.txt

# Refined mode: CLI emits a draft; complete it before writing to a sink
python3 extract.py "https://b23.tv/xxx" -o result.json
python3 extract.py "https://b23.tv/xxx" -o result.json --md ./draft.md

# Full version: overview table + comments + references + the whole transcript
python3 extract.py "https://b23.tv/xxx" -o result.json --full

# Output an English document (handy for overseas sources or teams)
python3 extract.py "https://b23.tv/xxx" -o result.json --lang en

# Save a completed refined Markdown locally (also add --ima-raw to upload it)
python3 extract.py "https://b23.tv/xxx" -o result.json --local-out ./out --ima-raw-md ./final.md

# Export a single Markdown file only
python3 extract.py "https://b23.tv/xxx" -o result.json --md ./note.md

# Legacy concise mode: content body + disclaimer only, no overview/comments/references
python3 extract.py "https://b23.tv/xxx" -o result.json --concise
python3 extract.py "https://b23.tv/xxx" -o result.json --concise --local-out ./out

# Upload a completed refined Markdown to IMA (set credentials first)
export IMA_OPENAPI_CLIENTID="your-client-id"
export IMA_OPENAPI_APIKEY="your-api-key"
python3 extract.py "https://b23.tv/xxx" -o result.json --ima-raw --ima-raw-md ./final.md

# Check support status per platform (deps present? endpoints reachable?)
python3 extract.py --self-test
```

Requirements are light: Python 3.10+. `yt-dlp` is recommended for YouTube, `defuddle` for web page extraction. Everything degrades gracefully — missing extras won't break the run, just reduce quality.

### Honest notes: what it can and cannot do

We'd rather tell you now than have you find out later.

| Situation | Actual behavior |
|---|---|
| **Xiaohongshu notes** | Image-text extraction is limited; video notes attempt CDN→ASR, but platform changes or missing dependencies may result in partial output |
| **Douyin** | Without request signing, only the video ID and basic info — marked as "partial" |
| **YouTube subtitles** | Depends on auto-generated Chinese subtitles; **no subtitles = no transcript** |
| **Bilibili auto-subtitles** | If official subtitles are unavailable and OpenCLI is installed, Bilibili auto-subtitles are attempted; they may contain recognition errors and are labeled as non-official |
| **Xiaohongshu speech-to-text** | Requires a working media route, ffmpeg, and an ASR backend. The platform route can change; verify transcripts against the original |
| **Transcription accuracy** | Machine ASR inevitably has errors. **For medical, legal, or financial content, always check the original video or consult a professional** |
| **Summarization / refinement** | Default mode is refined structured. Standalone CLI emits a draft for the Agent to complete; unfinished drafts are rejected by local/IMA sinks. `--full` exports the full material; `--concise` only trims structure and never rewrites or condenses content. |
| **Disclaimer wording** | The three sources get three different wordings — official subtitles / ASR transcript / compiled public material — and they are **never mixed up**. When there is no subtitle and no ASR, the document states plainly that the content was not taken from the audio or frames. |
| **Content sourcing** | When a link has no subtitles or body text, parts of the digest are compiled from public sources — **not all from the video's own audio or visuals**. Verify against the original before precise citation |

In one sentence: **this is a great time-saving tool, not a replacement for the original content.**

### License & Commercial Use

- The **open-source version** in this repository is released under the [**MIT License**](LICENSE) (SPDX: `MIT`) — free to use, modify, and distribute, provided the copyright and license notice are retained.
- **Third-party premium packs** (e.g., a future Premium Pack listed on marketplaces like Agensi.io) are distributed under a **separate commercial license** and are not part of this MIT-licensed repository.
- The name "URL Extract" and related branding are **not** licensed under MIT and may not be used to promote derivative projects or imply official endorsement.
- This project is **not affiliated with** Bilibili, YouTube, Xiaohongshu, Douyin, Tencent, or any other platform. Please comply with each platform's terms of service, use this tool for **personal learning and research only**, and respect original authors' copyrights.
- Bug reports and security disclosures: please use [GitHub Issues](https://github.com/Wahero/url-extract/issues).

### Terms of Use & Disclaimer

- **Usage prerequisite**: You must ensure you have lawful access to and rights to use the source content you extract (including each platform's ToS and the original author's permission). This tool **grants no rights** to any extracted content.
- **Use restriction**: This tool is for **personal learning and research only**. Do not use it for commercial redistribution, circumventing platform technical measures, or infringing others' rights.
- **Content copyright**: Extracted text, subtitles, and transcripts remain the property of their original authors / platforms. The tool only performs technical extraction and conveys no transfer or license of any rights.
- **Paid-tier boundary**: A future Premium paid tier (e.g. a Premium Pack on Agensi.io) is offered under a separate commercial license, distinct from this project's MIT open-source code. Buying it grants no extra rights to the repository code and no trademark license (see [COMMERCIAL.md](COMMERCIAL.md)).
- **Use at your own risk**: Any consequence of using this tool (including content becoming unavailable due to platform policy changes, or account risk) is borne solely by the user.

### Disclaimer

- The current version is an **Academic Preview** — not recommended for production or business-critical use.
- Output quality depends heavily on the source material — squeeze watery content and you get concentrated water.
- **Training cards** (`--card`) carry a "personal study and private reference only, not for commercial use" notice, and keep the original video's source and copyright attribution in the footer.
- **The refined structured version (default) carries no verbatim transcript**: content is presented as bullet points and tables, **not word-for-word**. Use `--full` or revisit the original video when you need the exact wording.

---

<div align="center">

**Give your time back to yourself.**
You don't have to finish everything to have read enough.

</div>

---

<sub>License: MIT · 中文 / English · Feedback and new source support are always welcome · 欢迎提交新的来源支持与改进建议</sub>
