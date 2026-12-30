# 技能库是从哪里来的

官方技能都是用自己的话重写的，没有照搬任何一处的原文。下面记的是读过、吸收过的来源，方便回查，也方便以后补充时知道哪些已经看过。

## 自己的经验

- 几款已上线的剧集互动小游戏的研发记录和规则（开场、结束、时长、关卡的规矩；照参考图还原画面；和作者一轮一轮地改；流畅度兜底；审美上的默认）。对应的技能：短局小游戏的规矩、照参考图还原画面、和作者一轮一轮地改，以及美术、手感、性能里的相应小节。
- 本项目自己的研究：玩法设计（四个问题、机制词典）、体验诊断与数值（枚举和模拟的检查）、关卡与内容、叙事与玩法融合。

## 内部调研资料

- 一批写给其他产品里的 Agent 的 Skill 文档和创作实测记录（游戏理解与改编、游戏视觉、试玩自检、Canvas 2D 常见毛病、性能）。只提炼了与平台无关的做法，平台的尺寸、接口、命令、投稿规则都没有带进来。对应的技能：接手与改稿，以及试玩与自修、美术与素材、手感与反馈、性能与稳定里的大部分条目。

## 公开资料

读过正文的才列。许可按所读页面写，「未注明」指那一页没写。

**写给 AI Agent 的 skill 和规则**

| 名称 | 网址 | 许可 | 吸收了什么 |
| --- | --- | --- | --- |
| anthropics/skills（webapp-testing、frontend-design、canvas-design、skill-creator） | https://github.com/anthropics/skills | 多数 Apache 2.0 | 先定色板和字阶；最后一遍只打磨；skill 的写法 |
| Agent Skills 规范 | https://agentskills.io/specification | 未注明 | 目录只放「什么时候用」，正文按需读 |
| awesome-gamedev-agent-skills | https://github.com/gamedev-skills/awesome-gamedev-agent-skills | Apache-2.0 | 反馈分三档的数值；必经缺口取实测的七成；节奏表；对话图的校验；塔防和卡牌的检查；试玩的几种打法 |
| game-creator | https://github.com/opusgamelabs/game-creator | MIT | 主体占屏比例；重开三次表现一致；美化不碰玩法 |
| Claude-Code-Game-Studios | https://github.com/Donchitos/Claude-Code-Game-Studios | MIT | 一个原型只答一个问题；功能超过七样就砍 |
| gstack-game | https://github.com/fagemx/gstack-game | MIT | 输入到回应超过 100 毫秒算问题；评第五十次的感受 |
| develop-web-game（镜像） | https://github.com/davila7/claude-code-templates | 未注明 | 游戏给测试留状态和时间两个口子；截图必须真的看 |
| awesome-copilot · game-engine | https://github.com/github/awesome-copilot | MIT | 声音在第一次点按里启动 |
| GDevelop AI 文档 | https://wiki.gdevelop.io/gdevelop5/interface/ai/ | CC BY-SA 4.0 | 说清什么要变、什么不许变 |

**游戏设计与实现的公开文章**

| 名称 | 网址 | 吸收了什么 |
| --- | --- | --- |
| Tuning Canabalt | https://gamedeveloper.com/design/tuning-canabalt | 跑酷的速度曲线、反应余量、判定比图小 |
| The Math of Idle Games（一、三） | https://www.gamedeveloper.com/design/the-math-of-idle-games-part-i | 价格增长系数、里程碑翻倍、重置的算法、离线收益 |
| Balance in TD games；Kingdom Rush 关卡分析 | https://gamedeveloper.com/design/balance-in-td-games | 击杀收入与塔价的关系、提前叫波 |
| Slay the Spire 用数据调平衡；其维基 | https://slaythespire.wiki.gg/wiki/Mechanics | 能量、手牌、三选一、意图显示 |
| Why Adventure Games Suck | https://grumpygamer.com/why_adventure_games_suck | 先见到锁再拿钥匙；几条线并行 |
| Standard Patterns in Choice-Based Games | https://heterogenoustasks.wordpress.com/2015/01/26/standard-patterns-in-choice-based-games/ | 分支要汇合 |
| 超级马里奥 3D 大陆导演访谈 | https://www.gamedeveloper.com/design/the-structure-of-fun-learning-from-i-super-mario-3d-land-i-s-director | 一关一个主意，起承转合 |
| The Level Design Book | https://book.leveldesignbook.com | 先攒片段再排关；开头慢而静 |
| PvZ 十条教学法（GDC 2012） | https://gamedeveloper.com/design/gdc-2012-10-tutorial-tips-from-i-plants-vs-zombies-i-creator-george-fan | 教学藏进玩法，同屏八个词以内，只帮出错的人 |
| Celeste 的宽容机制 | https://maddymakesgames.com/articles/celeste_and_forgiveness/index.html | 离开平台后仍能跳、提前按的跳照样生效 |
| Fix Your Timestep | https://gafferongames.com/post/fix_your_timestep/ | 固定步长 |
| MDN：Optimizing canvas、Mobile touch | https://developer.mozilla.org/en-US/docs/Web/API/Canvas_API/Tutorial/Optimizing_canvas | 离屏画布、触摸换算 |
| Game Accessibility Guidelines；web.dev 点按目标 | https://gameaccessibilityguidelines.com/basic/ | 对比度、点按目标的大小和间距 |
| StepMania 源码、osu! wiki | https://osu.ppy.sh/wiki/en/Beatmap/Overall_difficulty | 音游的判定窗口 |
| Chromium 小恐龙源码 | https://chromium.googlesource.com/chromium/src/+/106.0.5249.119/components/neterror/resources/offline.js | 跑酷的间距与速度的关系 |
| 维基百科：2048、Suika Game、Wordle、QuizUp、Reigns、Mental chronometry 等条目 | https://en.wikipedia.org | 各品类的基本规则和数值 |
| Kahoot 计分说明 | （帮助页镜像） | 答题的速度计分公式 |

没有查到公开依据、按常见做法写的数值：模拟经营的各项、换装的部位数、互动剧情的选择频率、堆叠的对齐容差、小游戏版密室的谜题数。这些在技能里写的是起步值，用的时候按试玩结果调。

## 还没有、以后要补的

- 用模型生成图片和声音素材的做法（要等接上生成能力）
- 各发布渠道的适配要求（按渠道另写，不进通用技能）
- 更多品类：射击、赛车、钓鱼、切东西、画线、接龙、文字冒险
