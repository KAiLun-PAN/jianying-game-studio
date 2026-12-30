# -*- coding: utf-8 -*-
"""交给模型用的那一个工具：play_game。

Claude Code 这类 Agent 通过 MCP 用它（play_mcp.py），通用 API 那条路直接用它，是同一份。
"""
import json
import os
import re
import time

from .runner import play, compare, summary, compare_summary

NAME = 'play_game'
DESC = u"""真的把这款游戏打开来玩。在看不见的浏览器里打开游戏，按你给的操作一步一步做，交回每一步发生了什么：画面截图、游戏状态、玩家事件、报错、找不到的文件。
时间由你拨：游戏只在 wait 的时候往前走，所以可以先等到某个时刻再点，抓时机的游戏也玩得了；同样的操作重放，结果一模一样。
操作一行一个，或用分号隔开：
  look                         看一眼：截图 + 状态 + 画面上各对象的位置
  wait 500                     游戏里过 500 毫秒
  wait until <条件> max 3000   一帧一帧走到条件成立，最多 3000 毫秒。条件是一句 JavaScript（里面不要写分号）：s 游戏状态，ev 这次等待里新出现的事件类型数组，last 最近一条事件的数据，t 秒
  tap 195 580                  点一下，坐标是截图上的像素；tap #对象id 点登记过的对象；后面加 hold 400 是按住
  drag x1 y1 x2 y2 400         拖动。也可以分开写 down x y、move x y、up
  key Space                    按键（Space、Enter、ArrowLeft 等，或单个字母数字）
  state                        只读状态，不截图
  checks                       跑游戏登记的规则检查
  set 参数=数值                 临时换一个参数的值
  reload                       重新开始
  look boxes                   截图时把登记过的对象的范围画上去，查判定框和画面对不对得上
  hide 3000                    切到后台 3000 毫秒再回来，查暂停和恢复
  image assets/cat.png         量一张图：多大、看得见的部分在哪、占多少、四个角透不透明
  cost                         每帧的更新和绘制花了多少真实毫秒：先写一次清零，做完操作再写一次读数
每次操作之后游戏会自己走一帧。例：look; wait until s.aim max 3000; tap #shutter; look
只想跑一段分析代码时，steps 写 state，把代码放进 script。"""

SCHEMA = {
    'type': 'object',
    'properties': {
        'steps': {'type': 'string', 'description': u'要做的操作，一行一个或用分号隔开'},
        'version': {'type': 'string', 'enum': ['work', 'game'],
                    'description': u'玩哪一份：work 是你正在改的这一份（默认），game 是作者手里的当前版'},
        'compare': {'type': 'boolean', 'description': u'设为 true：同样的操作在当前版和你改的这一份上各玩一遍，说出从哪一步开始不一样'},
        'seed': {'type': 'integer', 'description': u'随机数的种子，默认 1。换一个数等于换一局'},
        'size': {'type': 'string', 'description': u'画面大小，写成 宽x高，默认 390x700。想看别的屏幕比例时用，比如 390x844、360x640'},
        'script': {'type': 'string', 'description': u'可选。steps 做完以后，在游戏页面里跑的一段 JavaScript，用 return 交回结果（能存成 JSON 的）。'
                                                   u'游戏里的函数、Studio、s（当前状态）都能用，另有 px(x, y) 取画面上一点的颜色、contrast(a, b) 算两种颜色的对比度。'
                                                   u'用来做枚举和模拟，比如把所有组合的得分算一遍、让一种打法自动玩一千局'},
    },
    'required': ['steps'],
}
MAX_IMAGES = 6


def note_guide(ctx, g):
    """记下这一轮里模型读了哪份手册（做对照实验时要核实它到底用了什么）。"""
    base = ctx.get('out')
    if not base:
        return
    try:
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, 'guides.txt'), 'a', encoding='utf-8') as f:
            f.write(g['name'] + '\t' + g['title'] + '\n')
    except OSError:
        pass


def run_tool(ctx, args):
    """ctx: {'work': 正在改的那一份, 'game': 当前版（可以没有）, 'out': 放结果的目录, 'over': 作者手调的值, 'chrome': 浏览器路径}
    返回 {'text': 给模型的话, 'images': [png 的路径], 'ok': 有没有玩成}"""
    args = args or {}
    steps = str(args.get('steps') or '')
    ver = 'game' if args.get('version') == 'game' else 'work'
    cmp_ = bool(args.get('compare'))
    try:
        seed = int(args.get('seed') or 1)
    except (TypeError, ValueError):
        seed = 1
    base = ctx.get('out') or os.path.join(ctx['work'], 'play-out')
    os.makedirs(base, exist_ok=True)
    n = len([d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))]) + 1
    out = os.path.join(base, '%02d' % n)
    kw = dict(seed=seed, chrome=ctx.get('chrome'), over=ctx.get('over'), script=args.get('script') or None)
    m = re.match(r'^\s*(\d{2,4})\s*[xX×*]\s*(\d{2,4})\s*$', str(args.get('size') or ''))
    if m:
        kw['size'] = (max(200, min(2000, int(m.group(1)))), max(200, min(2000, int(m.group(2)))))
    game = ctx.get('game')
    has_game = bool(game and os.path.isfile(os.path.join(game, 'index.html')))
    images, shots = [], []
    if cmp_ and not has_game:
        return {'text': u'还没有当前版可以对比（这是第一局）。去掉 compare，直接玩你正在做的这一份。', 'images': [], 'ok': False}
    if ver == 'game' and not has_game:
        return {'text': u'还没有当前版（这是第一局）。不写 version，玩你正在做的这一份。', 'images': [], 'ok': False}
    if cmp_:
        c = compare(game, ctx['work'], steps, out=out, **kw)
        text = compare_summary(c, u'当前版', u'你改的这一份')
        ok = not (c['a'].get('failed') or c['b'].get('failed'))
        differ = set(d['i'] for d in c['diffs'] if 'shot' in d)
        for st in c['b']['steps']:
            if st.get('shot'):
                shots.append('b/' + st['shot'])
                if st['i'] in differ:
                    a = [s for s in c['a']['steps'] if s['i'] == st['i'] and s.get('shot')]
                    if a:
                        shots.append('a/' + a[0]['shot'])
        errors = len(c['a']['errors']) + len(c['b']['errors'])
        if shots:
            text += u'\n附上的截图：' + u'、'.join((u'你改的这一份 ' if s.startswith('b/') else u'当前版 ') + s[2:] for s in shots[:MAX_IMAGES])
    else:
        r = play(ctx['work'] if ver == 'work' else game, steps, out=out, **kw)
        text = summary(r)
        ok = bool(r['ok'])
        shots = [st['shot'] for st in r['steps'] if st.get('shot')]
        errors = len(r['errors'])
    images = [os.path.join(out, s) for s in shots[:MAX_IMAGES] if os.path.isfile(os.path.join(out, s))]
    if len(shots) > MAX_IMAGES:
        text += u'\n这次截图多于 %d 张，只附上前 %d 张。要看后面的，分开再玩一次。' % (MAX_IMAGES, MAX_IMAGES)
    if os.path.isdir(out):
        try:
            with open(os.path.join(out, 'call.json'), 'w', encoding='utf-8') as f:
                json.dump({'steps': steps, 'version': ver, 'compare': cmp_, 'seed': seed, 'ok': ok, 'errors': errors,
                           'shots': shots, 'head': text.split('\n', 1)[0], 'text': text, 'at': time.strftime('%Y-%m-%d %H:%M:%S')},
                          f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return {'text': text, 'images': images, 'ok': ok}
