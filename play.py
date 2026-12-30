#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""真的把一款游戏打开来玩一遍，说出每一步发生了什么。

    python3 play.py <游戏文件夹> "look; wait 700; tap 195 580; look"
    python3 play.py <游戏文件夹> --file 操作.txt --out 试玩结果
    python3 play.py <改之前的文件夹> "..." --compare <改之后的文件夹>

游戏文件夹里要有 index.html。操作的写法见 play/runner.py 开头，或者运行 python3 play.py --help-steps。
需要本机装有 Chrome、Edge 或 Chromium；不开窗口，不联网。
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from play import play, compare, summary, compare_summary, status      # noqa: E402
from play import runner                                                # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='打开一款游戏，照给的操作玩一遍。')
    ap.add_argument('game', nargs='?', help='放着 index.html 的文件夹')
    ap.add_argument('steps', nargs='?', default='', help='操作，用分号或换行隔开')
    ap.add_argument('--file', help='从文件里读操作（- 表示从标准输入读）')
    ap.add_argument('--out', help='截图和报告放在哪里（默认 play-out/时间）')
    ap.add_argument('--compare', help='另一份游戏文件夹：同样的操作各玩一遍，说出哪里不一样')
    ap.add_argument('--size', default='390x700', help='画面大小，默认 390x700')
    ap.add_argument('--seed', type=int, default=1, help='随机数的种子，默认 1；换一个数就是另一局')
    ap.add_argument('--set', action='append', default=[], metavar='参数=数值', help='开局就换掉一个参数的值，可以写多次')
    ap.add_argument('--own-sdk', action='store_true', help='用游戏文件夹里自带的 studio-sdk.js（检查交付出去的那一份）')
    ap.add_argument('--show', action='store_true', help='把浏览器窗口开出来看')
    ap.add_argument('--chrome', help='浏览器的路径')
    ap.add_argument('--script', help='操作做完以后，在游戏页面里跑的一段 JavaScript 文件，用 return 交回结果')
    ap.add_argument('--json', action='store_true', help='输出完整的 JSON 报告')
    ap.add_argument('--help-steps', action='store_true', help='说明操作怎么写')
    a = ap.parse_args()
    if a.help_steps:
        print(runner.__doc__.strip())
        return 0
    if not a.game:
        ap.print_help()
        st = status(a.chrome)
        print('\n浏览器：' + st['detail'])
        return 2
    steps = a.steps
    if a.file:
        steps = sys.stdin.read() if a.file == '-' else open(a.file, encoding='utf-8').read()
    try:
        w, h = [int(x) for x in a.size.lower().split('x')]
    except ValueError:
        print('--size 写成 宽x高，比如 390x700')
        return 2
    over = None
    if a.set:
        over = {'params': {}}
        for kv in a.set:
            k, _, v = kv.partition('=')
            over['params'][k] = float(v)
    out = a.out or os.path.join('play-out', time.strftime('%m%d-%H%M%S'))
    script = open(a.script, encoding='utf-8').read() if a.script else None
    kw = dict(out=out, size=(w, h), seed=a.seed, chrome=a.chrome, over=over, own_sdk=a.own_sdk, show=a.show, script=script)
    if a.compare:
        c = compare(a.game, a.compare, steps, **kw)
        print(json.dumps(c, ensure_ascii=False, indent=1) if a.json else compare_summary(c, '第一份', '第二份'))
        print('\n截图和报告在 ' + c['out'])
        return 2 if (c['a'].get('failed') or c['b'].get('failed')) else (1 if c['diffs'] else 0)
    r = play(a.game, steps, **kw)
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else summary(r))
    if r['steps']:
        print('\n截图和报告在 ' + r['out'])
    return 2 if r.get('failed') else (1 if r['errors'] else 0)


if __name__ == '__main__':
    sys.exit(main())
