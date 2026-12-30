# -*- coding: utf-8 -*-
"""真的把游戏打开来玩。

一次试玩 = 一份游戏 + 一串操作。工具在看不见的浏览器里打开游戏，按顺序执行操作，
交回每一步发生了什么：画面（截图）、游戏状态、玩家事件、报错、找不到的文件。

时间是可以拨的（见 shim.js），所以：
  - 抓时机的游戏也能玩：先 wait 到那一刻，再 tap；
  - 同样的操作重放，结果一模一样，可以拿来对比改动前后的两版。

操作的写法（一行一个，或用分号隔开；也可以给一个 JSON 列表）：
  wait 500                     游戏里过 500 毫秒
  wait until s.aim max 3000    一帧一帧走，直到条件成立，最多 3000 毫秒
                               条件是一句 JavaScript：s 游戏状态，ev 这次等待里新出现的事件类型，last 最近一条事件的数据，t 秒
  tap 195 580                  点一下（坐标是画面上的像素，默认画面 390×700）
  tap #shutter                 点登记过的对象的正中间（# 后面是对象的 id）
  tap 195 580 hold 400         按住 400 毫秒再松开
  down 100 300 / move 200 300 / up        分开写的按下、移动、松开
  drag 100 300 280 300 400     用 400 毫秒从一点拖到另一点
  key Space                    按一个键；key ArrowLeft hold 200 按住
  look                         看一眼：截图 + 状态 + 画面上的对象
  look boxes                   同上，并把登记过的对象的范围画在截图上（查判定框和画面对不对得上）
  state                        只读状态，不截图
  checks                       跑游戏自己登记的规则检查
  set span=2200                临时换一个参数的值
  reload                       重新开始
  hide 3000                    切到后台 3000 毫秒再回来（查暂停、恢复、回来后时间会不会跳）
  image assets/cat.png         量一张图：多大，看得见的部分在哪、占多少，四个角透不透明
  cost                         从上一次 cost 到现在，每一帧里游戏的更新和绘制花了多少真实毫秒（先写一次清零，做完操作再写一次读数）

还有一种只能用 JSON 写的操作：{"do": "run", "js": "..."}，在游戏页面里跑一段 JavaScript，把返回值交回来。
用它做枚举和模拟：游戏里的函数、Studio、s（当前状态）都能用，写 return 交回结果。命令行用 --script 文件。

每次操作（点、拖、按键、换参数）之后，游戏会自己走一帧，画面才跟得上刚才那一下。
"""
import base64
import json
import mimetypes
import os
import re
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .cdp import Chrome, PlayError, find_chrome, NO_CHROME

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.join(os.path.dirname(HERE), 'sdk', 'studio-sdk.js')
MAX_WAIT = 120000                 # 一步最多拨两分钟
VERBS = 'wait tap down move up drag key look state checks set reload run hide image cost'

KEYS = {'space': (' ', 'Space', 32), 'enter': ('Enter', 'Enter', 13), 'escape': ('Escape', 'Escape', 27),
        'arrowleft': ('ArrowLeft', 'ArrowLeft', 37), 'arrowup': ('ArrowUp', 'ArrowUp', 38),
        'arrowright': ('ArrowRight', 'ArrowRight', 39), 'arrowdown': ('ArrowDown', 'ArrowDown', 40),
        'left': ('ArrowLeft', 'ArrowLeft', 37), 'up': ('ArrowUp', 'ArrowUp', 38),
        'right': ('ArrowRight', 'ArrowRight', 39), 'down': ('ArrowDown', 'ArrowDown', 40),
        'tab': ('Tab', 'Tab', 9), 'backspace': ('Backspace', 'Backspace', 8), 'shift': ('Shift', 'ShiftLeft', 16)}


def status(chrome=None):
    exe = find_chrome(chrome)
    return {'ready': bool(exe), 'detail': ('用 ' + os.path.basename(exe)) if exe else NO_CHROME}


# ---------------------------------------------------------------- 操作的写法
def _num(v, what):
    try:
        return float(v)
    except (TypeError, ValueError):
        raise PlayError('%s 要写数字，这里是「%s」' % (what, v))


def parse(steps):
    """把一串操作变成统一的列表。出错时说清是哪一句。"""
    if isinstance(steps, (list, tuple)):
        out = []
        for s in steps:
            if isinstance(s, str):
                out += parse(s)
            elif isinstance(s, dict) and s.get('do') in VERBS.split():
                out.append(dict(s, text=s.get('text') or _text(s)))
            else:
                raise PlayError('看不懂这一步：%s。能用的操作：%s' % (json.dumps(s, ensure_ascii=False), VERBS))
        return out
    out = []
    for line in re.split(r'[;\n]+', str(steps or '')):
        line = line.strip()
        if not line or line.startswith('//'):
            continue
        w = line.split()
        verb, a = w[0].lower(), w[1:]
        hold = 0
        if verb in ('tap', 'key') and len(a) >= 2 and a[-2].lower() == 'hold':
            hold, a = _num(a[-1], 'hold'), a[:-2]
        if verb == 'wait':
            m = re.match(r'^wait\s+until\s+(.+?)(?:\s+max\s+(\d+))?$', line, re.I)
            if m:
                st = {'do': 'wait', 'until': m.group(1).strip(), 'max': float(m.group(2) or 5000)}
            elif len(a) == 1:
                st = {'do': 'wait', 'ms': _num(a[0], 'wait')}
            else:
                raise PlayError('wait 后面写毫秒数，或者写 until 条件：「%s」' % line)
        elif verb == 'tap':
            if len(a) == 1 and a[0].startswith('#'):
                st = {'do': 'tap', 'id': a[0][1:]}
            elif len(a) == 2:
                st = {'do': 'tap', 'x': _num(a[0], 'tap 的 x'), 'y': _num(a[1], 'tap 的 y')}
            else:
                raise PlayError('tap 后面写 x y，或者写 #对象id：「%s」' % line)
            if hold:
                st['hold'] = hold
        elif verb in ('down', 'move'):
            if len(a) != 2:
                raise PlayError('%s 后面写 x y：「%s」' % (verb, line))
            st = {'do': verb, 'x': _num(a[0], 'x'), 'y': _num(a[1], 'y')}
        elif verb == 'up':
            st = {'do': 'up'}
        elif verb == 'drag':
            if len(a) not in (4, 5):
                raise PlayError('drag 后面写 x1 y1 x2 y2，最后可以加毫秒数：「%s」' % line)
            st = {'do': 'drag', 'from': [_num(a[0], 'x1'), _num(a[1], 'y1')], 'to': [_num(a[2], 'x2'), _num(a[3], 'y2')],
                  'ms': _num(a[4], '毫秒') if len(a) == 5 else 300}
        elif verb == 'key':
            if len(a) != 1:
                raise PlayError('key 后面写一个键名，比如 Space、ArrowLeft、a：「%s」' % line)
            st = {'do': 'key', 'key': a[0]}
            if hold:
                st['hold'] = hold
        elif verb == 'look' and a and a[0].lower() == 'boxes':
            st = {'do': 'look', 'boxes': True}
        elif verb in ('look', 'state', 'checks', 'reload', 'cost'):
            st = {'do': verb}
        elif verb == 'hide':
            if len(a) != 1:
                raise PlayError('hide 后面写毫秒数：「%s」' % line)
            st = {'do': 'hide', 'ms': _num(a[0], 'hide')}
        elif verb == 'image':
            if len(a) != 1:
                raise PlayError('image 后面写图片的路径，比如 assets/cat.png：「%s」' % line)
            st = {'do': 'image', 'path': a[0]}
        elif verb == 'set':
            vals = {}
            for kv in a:
                k, eq, v = kv.partition('=')
                if not eq:
                    raise PlayError('set 后面写 参数=数值：「%s」' % line)
                vals[k] = _num(v, k)
            st = {'do': 'set', 'params': vals}
        else:
            raise PlayError('看不懂「%s」。能用的操作：%s' % (line, VERBS))
        st['text'] = line
        out.append(st)
    return out


def _text(s):
    d = s.get('do')
    if d == 'wait':
        return ('wait until %s max %g' % (s['until'], s.get('max', 5000))) if s.get('until') else 'wait %g' % s.get('ms', 0)
    if d == 'tap':
        return ('tap #%s' % s['id']) if s.get('id') else 'tap %g %g' % (s.get('x', 0), s.get('y', 0))
    if d in ('down', 'move'):
        return '%s %g %g' % (d, s.get('x', 0), s.get('y', 0))
    if d == 'drag':
        return 'drag %g %g %g %g %g' % tuple(list(s.get('from', [0, 0])) + list(s.get('to', [0, 0])) + [s.get('ms', 300)])
    if d == 'key':
        return 'key %s' % s.get('key', '')
    if d == 'hide':
        return 'hide %g' % s.get('ms', 0)
    if d == 'image':
        return 'image %s' % s.get('path', '')
    if d == 'look' and s.get('boxes'):
        return 'look boxes'
    if d == 'run':
        return 'run（一段 JavaScript，%d 个字符）' % len(str(s.get('js', '')))
    if d == 'set':
        return 'set ' + ' '.join('%s=%g' % kv for kv in sorted((s.get('params') or {}).items()))
    return str(d)


# ---------------------------------------------------------------- 把游戏文件夹变成一个地址
def serve(root, own_sdk=False):
    """起一个只听本机的小服务，原样送出游戏文件夹。studio-sdk.js 默认换成工作室当前的那一份。"""
    root = os.path.realpath(root)
    missing = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            rel = urllib.parse.unquote(self.path.split('?', 1)[0].split('#', 1)[0]).lstrip('/') or 'index.html'
            full = os.path.realpath(os.path.join(root, rel))
            if rel == 'studio-sdk.js' and not own_sdk:
                full = SDK
            elif not (full == root or full.startswith(root + os.sep)):
                full = ''
            if full and os.path.isdir(full):
                full = os.path.join(full, 'index.html')
            if not full or not os.path.isfile(full):
                if rel != 'favicon.ico':
                    missing.append(rel)
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            data = open(full, 'rb').read()
            ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
            if full.endswith(('.js', '.mjs')):
                ctype = 'text/javascript'
            if ctype.startswith('text/') or ctype == 'application/json':
                ctype += '; charset=utf-8'
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, 'http://127.0.0.1:%d/index.html' % srv.server_address[1], missing


# ---------------------------------------------------------------- 一次试玩
class Session(object):
    def __init__(self, url, out, size=(390, 700), seed=1, chrome=None, over=None, show=False):
        self.url, self.out, self.size, self.seed, self.over = url, out, (int(size[0]), int(size[1])), int(seed), over
        self.seen, self.err_seen, self.shots, self.console, self.dialogs, self.down_at = 0, 0, 0, [], [], None
        self.c = Chrome(chrome, self.size, show)
        try:
            c = self.c
            c.on_event = self._event
            c.call('Page.enable')
            c.call('Runtime.enable')
            c.call('Emulation.setDeviceMetricsOverride', width=self.size[0], height=self.size[1], deviceScaleFactor=1, mobile=True)
            c.call('Emulation.setTouchEmulationEnabled', enabled=True, maxTouchPoints=2)
            shim = open(os.path.join(HERE, 'shim.js'), encoding='utf-8').read().replace('__SEED__', str(self.seed))
            c.call('Page.addScriptToEvaluateOnNewDocument', source=shim)
            self.load()
        except Exception:
            self.close()
            raise

    def _event(self, m):
        k, p = m.get('method'), m.get('params') or {}
        if k == 'Page.javascriptDialogOpening':
            self.dialogs.append(str(p.get('message', ''))[:200])
            self.c.send_only('Page.handleJavaScriptDialog', accept=True)
        elif k == 'Runtime.consoleAPICalled' and p.get('type') in ('error', 'warning', 'assert'):
            txt = ' '.join(str(a.get('value', a.get('description', ''))) for a in p.get('args', []))[:300]
            if txt and len(self.console) < 20:
                self.console.append(txt)

    def js(self, expr):
        r = self.c.call('Runtime.evaluate', expression=expr, returnByValue=True, awaitPromise=True, userGesture=True)
        if r.get('exceptionDetails'):
            d = r['exceptionDetails']
            raise PlayError('页面里出错了：' + str((d.get('exception') or {}).get('description') or d.get('text') or '')[:300])
        return (r.get('result') or {}).get('value')

    def load(self):
        self.c.take_events()
        self.seen = self.err_seen = 0
        r = self.c.call('Page.navigate', url=self.url)
        if r.get('errorText'):
            raise PlayError('游戏页面打不开：' + r['errorText'])
        if not self.c.wait_event('Page.loadEventFired', 20):
            raise PlayError('游戏页面 20 秒还没有加载完')
        if not self.js('!!window.__play'):
            raise PlayError('页面没有按预期加载（时间控制没有装上）')
        self.js('__play.settle()')
        if self.over:
            self.js('window.Studio && Studio.control && Studio.control(%s), 0' % json.dumps({'t': 'init', 'over': self.over}))
        self.advance(50)

    def advance(self, ms, until=None):
        cond = 'null'
        if until:
            cond = ('(function(){var I=(window.Studio&&Studio.inspect)?Studio.inspect():null,s=(I&&I.state)||{},all=I?I.events:[],'
                    'ev=all.filter(function(e){return e.n>%d}).map(function(e){return e.type}),'
                    'last=all.length?all[all.length-1].data:{},t=__play.now()/1000;return (%s);})' % (self.seen, until))
        return self.js('__play.advance(%s, %s)' % (json.dumps(float(ms)), cond))

    def touch(self, kind, x=None, y=None):
        pts = [] if kind == 'touchEnd' else [{'x': float(x), 'y': float(y), 'id': 0}]
        self.c.call('Input.dispatchTouchEvent', type=kind, touchPoints=pts)

    def release(self):
        before = self.js('__play.clicks()')
        self.touch('touchEnd')
        self.js('__play.afterTap(%d, 60)' % before)

    def snap(self):
        return self.js('__play.snapshot()')

    def brief(self, s, full=False):
        """从一次快照里挑出这一步新发生的事。full 时带上状态和对象。"""
        sdk = s.get('sdk')
        out = {'t': s['t']}
        ev = [e for e in (sdk['events'] if sdk else []) if e['n'] > self.seen]
        if ev:
            self.seen = ev[-1]['n']
            out['events'] = [{'type': e['type'], 'data': e['data']} for e in ev]
        errs, known = [], set()
        for e in s.get('errors', []) + (sdk['errors'] if sdk else []):
            k = e['message'] + '|' + e.get('where', '')
            if k not in known:
                known.add(k)
                errs.append({'message': e['message'], 'where': e.get('where', '')})
        if len(errs) > self.err_seen:
            out['errors'] = errs[self.err_seen:]
            self.err_seen = len(errs)
        if full:
            out['state'] = sdk['state'] if sdk else None
            if sdk and sdk.get('canvas'):
                b, sz = sdk['canvas'], sdk['manifest']['size']
                kx, ky = b['w'] / float(sz['w'] or 1), b['h'] / float(sz['h'] or 1)
                out['objects'] = [{'id': o['id'], 'name': o['name'], 'kind': o['kind'], 'text': o.get('text'),
                                   'x': round(b['x'] + o['x'] * kx), 'y': round(b['y'] + o['y'] * ky),
                                   'w': round(o['w'] * kx), 'h': round(o['h'] * ky)} for o in sdk['objects']]
                out['params'] = dict((p['key'], p['value']) for p in sdk['manifest']['params'])
            if not sdk:
                out['page_text'] = s.get('text', '')
            out['loop'] = s.get('loop', 0) > 0 or not s.get('usesLoop')
        return out

    def where(self, st):
        """一步操作指的是画面上的哪一点。"""
        if st.get('id'):
            sdk = self.snap().get('sdk')
            if not sdk:
                raise PlayError('这款游戏没有登记对象，不能用 #%s，请直接写坐标' % st['id'])
            for o in self.brief({'t': 0, 'sdk': sdk, 'errors': []}, full=True).get('objects', []):
                if o['id'] == st['id']:
                    return o['x'] + o['w'] / 2.0, o['y'] + o['h'] / 2.0
            raise PlayError('画面上没有 id 是「%s」的对象。现在有：%s' % (st['id'], '、'.join(o['id'] for o in sdk['objects']) or '（空）'))
        return float(st.get('x', 0)), float(st.get('y', 0))

    def do(self, i, st):
        d, res = st['do'], {'i': i, 'do': st['do'], 'text': st.get('text') or _text(st)}
        full = False
        if d == 'wait':
            if st.get('until'):
                r = self.advance(min(float(st.get('max', 5000)), MAX_WAIT), st['until'])
                res['hit'] = bool(r and r.get('hit'))
            else:
                self.advance(min(float(st.get('ms', 0)), MAX_WAIT))
        elif d == 'tap':
            x, y = self.where(st)
            res['at'] = [round(x), round(y)]
            self.touch('touchStart', x, y)
            if st.get('hold'):
                self.advance(min(float(st['hold']), MAX_WAIT))
            self.release()
        elif d == 'down':
            x, y = self.where(st)
            self.touch('touchStart', x, y)
            self.down_at = (x, y)
        elif d == 'move':
            if self.down_at is None:
                raise PlayError('move 之前要先 down')
            x, y = self.where(st)
            self.touch('touchMove', x, y)
            self.down_at = (x, y)
        elif d == 'up':
            if self.down_at is None:
                raise PlayError('up 之前要先 down')
            self.release()
            self.down_at = None
        elif d == 'drag':
            (x1, y1), (x2, y2), ms = st['from'], st['to'], min(float(st.get('ms', 300)), MAX_WAIT)
            n = max(2, int(ms / 16.667))
            self.touch('touchStart', x1, y1)
            for k in range(1, n + 1):
                self.advance(ms / n)
                self.touch('touchMove', x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n)
            self.release()
        elif d == 'key':
            name = str(st.get('key', ''))
            key, code, vk = KEYS.get(name.lower(), (None, None, None))
            if key is None:
                if len(name) == 1 and name.isalnum():
                    key, code, vk = name, ('Key' + name.upper()) if name.isalpha() else ('Digit' + name), ord(name.upper())
                else:
                    raise PlayError('不认识的键「%s」。能用的：Space、Enter、Escape、ArrowLeft/Right/Up/Down、单个字母或数字' % name)
            txt = key if len(key) == 1 else ''
            self.c.call('Input.dispatchKeyEvent', type='keyDown', key=key, code=code, windowsVirtualKeyCode=vk, text=txt)
            if st.get('hold'):
                self.advance(min(float(st['hold']), MAX_WAIT))
            self.c.call('Input.dispatchKeyEvent', type='keyUp', key=key, code=code, windowsVirtualKeyCode=vk)
            self.js('__play.settle()')
        elif d == 'look':
            self.js('__play.settle()')
            self.shots += 1
            name = 'shot-%02d.png' % self.shots
            if st.get('boxes'):
                self.js('__play.boxes(true)')
            with open(os.path.join(self.out, name), 'wb') as f:
                f.write(base64.b64decode(self.c.call('Page.captureScreenshot', format='png')['data']))
            if st.get('boxes'):
                self.js('__play.boxes(false), 0')
            res['shot'] = name
            full = True
        elif d == 'state':
            full = True
        elif d == 'checks':
            r = self.js('(window.Studio && Studio.control) ? Studio.control({t:"checks"}) : null')
            res['checks'] = r if r is not None else []
            if r is None:
                res['note'] = '这款游戏没有登记规则检查'
        elif d == 'set':
            self.js('window.Studio && Studio.control && Studio.control(%s), 0' % json.dumps({'t': 'set', 'over': {'params': st.get('params') or {}}}))
        elif d == 'reload':
            self.load()
        elif d == 'hide':
            self.js('__play.setHidden(true), 0')
            self.advance(min(float(st.get('ms', 0)), MAX_WAIT))
            self.js('__play.setHidden(false), 0')
            self.js('__play.frame()')
        elif d == 'cost':
            res['cost'] = self.js('__play.cost()')
        elif d == 'image':
            res['image'] = self.js('__play.image(%s)' % json.dumps(str(st.get('path', ''))))
        elif d == 'run':
            code = ('(async function(){var I=(window.Studio&&Studio.inspect)?Studio.inspect():null,s=(I&&I.state)||{},px=__play.px,contrast=__play.contrast;\n%s\n})()' % str(st.get('js', '')))
            r = self.c.call('Runtime.evaluate', expression=code, returnByValue=True, awaitPromise=True, userGesture=True, timeout=30000)
            if r.get('exceptionDetails'):
                dd = r['exceptionDetails']
                res['run_error'] = str((dd.get('exception') or {}).get('description') or dd.get('text') or '')[:400]
            else:
                res['result'] = (r.get('result') or {}).get('value')
        if d in ('tap', 'down', 'move', 'up', 'drag', 'key', 'set'):
            self.js('__play.frame()')
        res.update(self.brief(self.snap(), full))
        return res

    def close(self):
        if self.c:
            self.c.close()
            self.c = None


def play(target, steps, out=None, size=(390, 700), seed=1, chrome=None, over=None, own_sdk=False, show=False, script=None):
    """打开 target（一个放着 index.html 的文件夹，或者本机地址），照 steps 玩一遍，返回报告。不抛异常。"""
    t0 = time.time()
    out = out or tempfile.mkdtemp(prefix='play-')
    rep = {'ok': False, 'target': str(target), 'seed': seed, 'size': [int(size[0]), int(size[1])], 'steps': [],
           'errors': [], 'missing': [], 'console': [], 'notes': [], 'out': out}
    srv = sess = None
    try:
        plan = parse(steps)
        if script:
            plan.append({'do': 'run', 'js': str(script), 'text': 'run（一段 JavaScript，%d 个字符）' % len(str(script))})
        if not plan:
            raise PlayError('没有给操作。至少写一个 look 看看画面。')
        if re.match(r'^https?://(127\.0\.0\.1|localhost)(:\d+)?/', str(target)):
            url, missing = str(target), []
        elif os.path.isdir(str(target)):
            if not os.path.isfile(os.path.join(str(target), 'index.html')):
                raise PlayError('这个文件夹里没有 index.html，打不开：%s' % target)
            srv, url, missing = serve(str(target), own_sdk)
        else:
            raise PlayError('试玩的对象要是一个放着 index.html 的文件夹，或者本机地址：%s' % target)
        os.makedirs(out, exist_ok=True)
        sess = Session(url, out, size, seed, chrome, over, show)
        first = sess.snap()
        if first['view']['w'] != rep['size'][0]:
            rep['notes'].append('页面没有按手机宽度排版（画面宽 %d，页面按 %d 宽排）。多半是 index.html 缺了 viewport 声明，手机上会缩得很小。'
                                % (rep['size'][0], first['view']['w']))
        if not first.get('sdk'):
            rep['notes'].append('这款游戏没有接工作室的桥（studio-sdk.js），读不到状态和对象，只能看画面和页面文字。')
        for i, st in enumerate(plan, 1):
            try:
                rep['steps'].append(sess.do(i, st))
            except PlayError as e:
                rep['steps'].append({'i': i, 'do': st['do'], 'text': st.get('text') or _text(st), 'failed': str(e)})
                rep['failed'] = '第 %d 步「%s」没做成：%s' % (i, st.get('text') or _text(st), e)
                break
        else:
            rep['ok'] = True
        last = sess.snap()
        rep['final'] = sess.brief(last, full=True)
        rep['game_ms'] = last['t']
        if last.get('loop', 0) == 0 and last.get('usesLoop') and last.get('frames', 0) > 3:
            rep['notes'].append('游戏的画面循环停了（没有下一帧在排队）。如果不是有意的，多半是循环里出了错。')
        rep['console'], rep['dialogs'] = sess.console, sess.dialogs
        rep['missing'] = sorted(set(missing))
    except PlayError as e:
        rep['failed'] = str(e)
    except Exception as e:                                   # 工具自己的毛病也要说人话
        rep['failed'] = '试玩工具出了问题：%s: %s' % (type(e).__name__, e)
    finally:
        if sess:
            sess.close()
        if srv:
            srv.shutdown()
            srv.server_close()
    for st in rep['steps']:
        rep['errors'] += st.get('errors', [])
    rep['errors'] += [e for e in (rep.get('final') or {}).get('errors', [])]
    rep['real_ms'] = int((time.time() - t0) * 1000)
    if os.path.isdir(out):
        try:
            with open(os.path.join(out, 'report.json'), 'w', encoding='utf-8') as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return rep


def _short(v, n=700):
    s = json.dumps(v, ensure_ascii=False, separators=(',', ':'))
    return s if len(s) <= n else s[:n] + '…（太长，完整的在 report.json）'


def summary(rep):
    """给模型和人看的一段话：每一步发生了什么。"""
    L = []
    if rep.get('failed') and not rep['steps']:
        return '试玩没有开始：' + rep['failed']
    n_err = len(rep['errors'])
    L.append('试玩 %d 步，游戏里过了 %.2f 秒，%s。' % (len(rep['steps']), rep.get('game_ms', 0) / 1000.0,
                                               ('有 %d 处报错' % n_err) if n_err else '没有报错'))
    for st in rep['steps']:
        head = '%2d  %s' % (st['i'], st['text'])
        bits = []
        if 'failed' in st:
            bits.append('没做成：' + st['failed'])
        if st.get('do') == 'wait' and 'hit' in st:
            bits.append('条件成立，停在 %.2f 秒' % (st['t'] / 1000.0) if st['hit'] else '等到头条件也没有成立')
        if st.get('at') and st['text'].startswith('tap #'):
            bits.append('点在 %d,%d' % tuple(st['at']))
        for e in st.get('events', []):
            bits.append('事件 %s%s' % (e['type'], ('：' + str(e['data'].get('text'))) if e['data'].get('text') else (' ' + _short(e['data'], 160)) if e['data'] else ''))
        for e in st.get('errors', []):
            bits.append('报错：%s%s' % (e['message'], ('（%s）' % e['where']) if e.get('where') else ''))
        if st.get('shot'):
            bits.append('画面 ' + st['shot'])
        if 'checks' in st:
            bad = [c for c in st['checks'] if not c.get('ok')]
            bits.append('规则检查 %d 条，%s' % (len(st['checks']), ('没过：' + '；'.join('%s（%s）' % (c['name'], c.get('err', '')) for c in bad)) if bad else '全过'))
        if st.get('note'):
            bits.append(st['note'])
        if 'image' in st:
            im = st['image'] or {}
            if not im.get('ok'):
                bits.append('量不了：' + str(im.get('why', '')))
            elif not im.get('box'):
                bits.append('图 %d×%d，整张是透明的' % (im['w'], im['h']))
            else:
                b = im['box']
                bits.append('图 %d×%d；看得见的部分从 (%d,%d) 起 %d×%d，占整张的 %s%%；四个角的不透明度 %s（0 是全透明，255 是不透明）'
                            % (im['w'], im['h'], b['x'], b['y'], b['w'], b['h'], im['filled'], '、'.join(str(c) for c in im['corners'])))
        if 'cost' in st:
            c = st['cost'] or {}
            bits.append(('这段时间 %d 帧，每帧的更新和绘制平均 %s 毫秒，95%% 的帧不超过 %s 毫秒，最慢 %s 毫秒（这台电脑上的数，只用来比较改前改后）'
                         % (c['frames'], c['avg'], c['p95'], c['max'])) if c.get('frames') else '这段时间没有画面帧')
        if 'run_error' in st:
            bits.append('这段代码出错了：' + st['run_error'])
        if 'result' in st:
            bits.append('结果 ' + _short(st['result'], 6000))
        L.append(head + ('   → ' + '；'.join(bits) if bits else ''))
        if st.get('do') in ('look', 'state'):
            L.append('      时间 %.2f 秒' % (st['t'] / 1000.0) + ('' if st.get('loop', True) else '，画面循环已经停了'))
            if st.get('state') is not None:
                L.append('      状态 ' + _short(st['state']))
            if st.get('objects'):
                L.append('      对象 ' + ' · '.join('%s#%s %d,%d %d×%d%s' % (o['name'], o['id'], o['x'], o['y'], o['w'], o['h'],
                                                                         ('「%s」' % o['text']) if o.get('text') else '') for o in st['objects']))
            if st.get('page_text'):
                L.append('      页面文字 ' + st['page_text'])
    if rep.get('failed'):
        L.append(rep['failed'])
    for m in rep.get('missing', []):
        L.append('找不到文件：' + m)
    for d in rep.get('dialogs', []):
        L.append('游戏弹了一个对话框（已自动点掉）：' + d)
    for c in rep.get('console', [])[:6]:
        L.append('控制台：' + c)
    for n in rep.get('notes', []):
        L.append('注意：' + n)
    return '\n'.join(x for x in L if x)


def compare(a, b, steps, **kw):
    """同一串操作，在两份游戏上各玩一遍，说出从哪一步开始不一样。"""
    out = kw.pop('out', None) or tempfile.mkdtemp(prefix='play-')
    ra = play(a, steps, out=os.path.join(out, 'a'), **kw)
    rb = play(b, steps, out=os.path.join(out, 'b'), **kw)
    diffs = []
    for sa, sb in zip(ra['steps'], rb['steps']):
        d = {}
        ea, eb = [e['data'].get('text') or e['type'] for e in sa.get('events', [])], [e['data'].get('text') or e['type'] for e in sb.get('events', [])]
        if ea != eb:
            d['events'] = [ea, eb]
        if sa.get('state') != sb.get('state') and ('state' in sa or 'state' in sb):
            ka, kb = sa.get('state') or {}, sb.get('state') or {}
            if isinstance(ka, dict) and isinstance(kb, dict):
                d['state'] = dict((k, [ka.get(k), kb.get(k)]) for k in sorted(set(ka) | set(kb)) if ka.get(k) != kb.get(k))
            else:
                d['state'] = {'*': [ka, kb]}
        if sa.get('hit') != sb.get('hit'):
            d['hit'] = [sa.get('hit'), sb.get('hit')]
        if sa.get('result') != sb.get('result') and ('result' in sa or 'result' in sb):
            d['result'] = [sa.get('result'), sb.get('result')]
        if sa.get('shot') and sb.get('shot'):
            try:
                same = open(os.path.join(ra['out'], sa['shot']), 'rb').read() == open(os.path.join(rb['out'], sb['shot']), 'rb').read()
            except OSError:
                same = False
            if not same:
                d['shot'] = ['a/' + sa['shot'], 'b/' + sb['shot']]
        ea2, eb2 = [e['message'] for e in sa.get('errors', [])], [e['message'] for e in sb.get('errors', [])]
        if ea2 != eb2:
            d['errors'] = [ea2, eb2]
        if d:
            diffs.append(dict(d, i=sa['i'], text=sa['text']))
    return {'a': ra, 'b': rb, 'diffs': diffs, 'out': out}


def compare_summary(c, name_a='甲', name_b='乙'):
    L = ['同一串操作在两份上各玩了一遍（%s：%d 步，%s：%d 步）。' % (name_a, len(c['a']['steps']), name_b, len(c['b']['steps']))]
    for r, n in ((c['a'], name_a), (c['b'], name_b)):
        if r.get('failed'):
            L.append('%s：%s' % (n, r['failed']))
    if not c['diffs']:
        L.append('每一步的事件、状态和画面都一样。')
    for d in c['diffs']:
        L.append('%2d  %s' % (d['i'], d['text']))
        if 'events' in d:
            L.append('      事件  %s：%s ｜ %s：%s' % (name_a, '、'.join(d['events'][0]) or '无', name_b, '、'.join(d['events'][1]) or '无'))
        if 'hit' in d:
            L.append('      等待  %s：%s ｜ %s：%s' % (name_a, '成立' if d['hit'][0] else '没成立', name_b, '成立' if d['hit'][1] else '没成立'))
        for k, (va, vb) in sorted((d.get('state') or {}).items()):
            L.append('      状态 %s  %s：%s ｜ %s：%s' % (k, name_a, _short(va, 120), name_b, _short(vb, 120)))
        if 'result' in d:
            L.append('      代码的结果  %s：%s ｜ %s：%s' % (name_a, _short(d['result'][0], 800), name_b, _short(d['result'][1], 800)))
        if 'shot' in d:
            L.append('      画面不一样  %s ｜ %s' % (d['shot'][0], d['shot'][1]))
        if 'errors' in d:
            L.append('      报错  %s：%s ｜ %s：%s' % (name_a, '；'.join(d['errors'][0]) or '无', name_b, '；'.join(d['errors'][1]) or '无'))
    return '\n'.join(L)
