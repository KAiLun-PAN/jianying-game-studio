#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""不需要任何模型就能跑的检查。

    python3 tests/run_tests.py

它验证六件事：
1. 文件工具的沙箱：出不了工程目录，改不了作者的原件和工作室的桥。
2. 通用 API 这条路：起一个本地的模拟接口，按 OpenAI Chat Completions 的流式格式
   让「模型」依次调用工具写出一款游戏，检查工作室这边的循环、工具执行和对话历史。
3. 测试代理 + 服务端：建工程、做第一局、试改、采用、撤回、恢复、手改，全部走真实的 HTTP 接口。
4. 游戏和工作室之间的桥（studio-sdk.js）：自动检查不留痕迹。这一项需要 node 或 jsc，没有就跳过。
5. 试玩工具：真的在浏览器里把示例游戏打开来玩，抓时机、读状态、截图、重放、对比两版、报错、MCP。
   这一项需要本机有 Chrome、Edge 或 Chromium，没有就跳过。
6. 创作手册：目录、三档配置、按需读取，以及读了哪份会被记下来。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import agents                                    # noqa: E402
import play                                      # noqa: E402
from agents import guides                        # noqa: E402
from agents.base import FileTools                # noqa: E402

OK = []


def check(name, cond):
    OK.append((name, bool(cond)))
    print(('  通过  ' if cond else '  没过  ') + name)


class Ctl(object):
    stopped, kill = False, None


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


# ---------------------------------------------------------------- 1 沙箱
def test_sandbox():
    print('文件工具的沙箱')
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, 'assets'))
        os.makedirs(os.path.join(d, '.ref'))
        for rel, text in (('game.js', 'let a = 1;\nlet b = 1;\n'), ('studio-sdk.js', 'sdk'), ('assets/cat.png', 'x'), ('.ref/look.txt', 'ref')):
            with open(os.path.join(d, rel), 'w') as f:
                f.write(text)
        ft = FileTools(d)
        check('能读工程里的文件', ft.read_file('game.js').startswith('let a'))
        check('能读参考素材', ft.read_file('.ref/look.txt') == 'ref')
        check('出不了工程目录', raises(lambda: ft.read_file('../../etc/passwd')))
        check('绝对路径也出不去', raises(lambda: ft.write_file('/tmp/evil.js', 'x')) or not os.path.exists('/tmp/evil.js'))
        check('改不了工作室的桥', raises(lambda: ft.write_file('studio-sdk.js', 'x')))
        check('改不了作者的原件', raises(lambda: ft.write_file('assets/cat.png', 'x')))
        check('写不了以点开头的文件', raises(lambda: ft.write_file('.studio/meta.json', 'x')))
        check('替换的文字出现两次时拒绝', raises(lambda: ft.edit_file('game.js', ' = 1;', ' = 2;')))
        ft.edit_file('game.js', 'let a = 1;', 'let a = 2;')
        check('替换恰好一次时成功', ft.read_file('game.js').startswith('let a = 2;'))
        check('聊思路时不能写', raises(lambda: FileTools(d, readonly=True).write_file('x.js', '1')))
    finally:
        shutil.rmtree(d)


# ---------------------------------------------------------------- 2 通用 API
SCRIPT = [
    [('list_files', {})],
    [('read_file', {'path': 'GAME.md'}), ('read_file', {'path': 'game.js'})],
    [('write_file', {'path': 'game.js', 'content': 'GAME'}), ('write_file', {'path': 'GAME.md', 'content': '# 模拟'})],
    [('edit_file', {'path': 'game.js', 'old': 'GAME', 'new': None})],
    None,
]
FINAL = u'第一局可以玩了。\n\n```studio\n{"name": "模拟游戏", "title": "第一局", "changed": ["写出了游戏"], "ask": null}\n```'
SEEN = []


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])).decode('utf-8'))
        SEEN.append({'auth': self.headers.get('Authorization'), 'path': self.path, 'body': body})
        step = SCRIPT[min(len(SEEN) - 1, len(SCRIPT) - 1)]
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()

        def send(delta, finish=None):
            self.wfile.write(('data: ' + json.dumps({'choices': [{'delta': delta, 'finish_reason': finish}]}) + '\n\n').encode('utf-8'))

        if step is None:
            for i in range(0, len(FINAL), 7):
                send({'content': FINAL[i:i + 7]})
            send({}, 'stop')
        else:
            send({'content': u'我看一下。'})
            for i, (name, args) in enumerate(step):
                if args.get('new', 0) is None:
                    args = dict(args, new=open(os.path.join(ROOT, 'tests', 'sample', 'game.js'), encoding='utf-8').read())
                raw = json.dumps(args, ensure_ascii=False)
                send({'tool_calls': [{'index': i, 'id': 'call_%d_%d' % (len(SEEN), i), 'type': 'function', 'function': {'name': name, 'arguments': ''}}]})
                for j in range(0, len(raw), 400):                       # 参数分片到达，和真实接口一样
                    send({'tool_calls': [{'index': i, 'function': {'arguments': raw[j:j + 400]}}]})
            send({}, 'tool_calls')
        self.wfile.write(b'data: [DONE]\n\n')


def test_chat_api():
    print('通用 API（本地模拟接口）')
    srv = HTTPServer(('127.0.0.1', 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp()
    try:
        work = os.path.join(d, 'work')
        shutil.copytree(os.path.join(ROOT, 'agents', 'scaffold'), work)
        shutil.copy2(os.path.join(ROOT, 'sdk', 'studio-sdk.js'), work)
        agent = agents.make({'provider': 'openai', 'base_url': 'http://127.0.0.1:%d/v1' % srv.server_address[1], 'model': 'mock-model', 'api_key': 'test-key'})
        check('配置齐全时可用', agent.status()['ready'])
        check('缺密钥时说得出缺什么', '密钥' in agents.make({'provider': 'openai', 'base_url': 'x', 'model': 'y'}).status()['detail'])
        events = []
        res = agent.run({'prompt': u'【作者说】做一局', 'mode': 'do', 'cwd': work, 'skill': u'工作说明', 'session': None, 'state': d, 'limit': 60}, events.append, Ctl())
        game = open(os.path.join(work, 'game.js'), encoding='utf-8').read()
        check('没有报错', res['error'] is None)
        check('请求发到了 /v1/chat/completions，带着密钥', SEEN[0]['path'] == '/v1/chat/completions' and SEEN[0]['auth'] == 'Bearer test-key')
        check('工作说明作为系统消息发出', SEEN[0]['body']['messages'][0]['role'] == 'system' and u'工作说明' in SEEN[0]['body']['messages'][0]['content'])
        check('四个文件工具都交给了模型', sorted(t['function']['name'] for t in SEEN[0]['body']['tools']) == ['edit_file', 'list_files', 'read_file', 'write_file'])
        check('一共来回 5 轮', len(SEEN) == 5)
        check('工具结果按 tool 消息还给模型', any(m['role'] == 'tool' and u'字节' in m['content'] for m in SEEN[1]['body']['messages']))
        check('分片到达的大参数拼对了，游戏写进了工程', 'Studio.run' in game and len(game) > 3000)
        check('最终回复带着 studio 代码块', '```studio' in res['text'])
        check('过程被翻译成了作者看得懂的步骤', [e['label'] for e in events if e['t'] == 'step'][:3] == [u'在工程里找相关的地方', u'读游戏说明', u'看了一遍现在的游戏'])
        check('文字是流式送出的', len([e for e in events if e['t'] == 'delta']) > 5)
        hist = json.load(open(os.path.join(d, 'history.json'), encoding='utf-8'))
        check('对话历史存了下来', [h['role'] for h in hist] == ['user', 'assistant'])
        del SEEN[:]
        res2 = agent.run({'prompt': u'【聊思路】怎么办', 'mode': 'talk', 'cwd': work, 'skill': 'x', 'session': None, 'state': d, 'limit': 60}, events.append, Ctl())
        check('聊思路时只给读的工具', sorted(t['function']['name'] for t in SEEN[0]['body']['tools']) == ['list_files', 'read_file'])
        check('第二轮带上了上一轮的对话', len([m for m in SEEN[0]['body']['messages'] if m['role'] in ('user', 'assistant')]) >= 3)
        check('聊思路时写文件被拒绝，没有报错退出', res2['error'] is None)
        idx = guides.index('all')
        del SEEN[:]
        SCRIPT[:] = [[('read_skill', {'name': idx[0]['name']}), ('read_skill', {'name': 'nothing'})], None]
        events = []
        job = {'prompt': u'【作者说】做一局', 'mode': 'do', 'cwd': work, 'skill': u'工作说明\n' + guides.section(idx), 'session': None, 'state': d, 'limit': 60,
               'guides': idx, 'tools': {'work': work, 'game': None, 'out': os.path.join(d, 'run1'), 'play': False, 'skills': idx}}
        agent.run(job, events.append, Ctl())
        back = [m['content'] for m in SEEN[-1]['body']['messages'] if m['role'] == 'tool']
        check('通用 API：手册的目录在工作说明里，全文要用工具读', u'技能库' in SEEN[0]['body']['messages'][0]['content'] and 'read_skill' in [t['function']['name'] for t in SEEN[0]['body']['tools']])
        check('通用 API：读得到手册全文，读不存在的那份会被告知现有哪些', len(back) == 2 and back[0].startswith(u'# ' + idx[0]['title']) and idx[0]['name'] in back[1])
        check('通用 API：读了哪份手册被记了下来', open(os.path.join(d, 'run1', 'guides.txt'), encoding='utf-8').read().strip() == idx[0]['name'] + '\t' + idx[0]['title'])
        check('通用 API：没有浏览器时不给试玩工具', 'play_game' not in [t['function']['name'] for t in SEEN[0]['body']['tools']])
        if play.status()['ready']:
            del SEEN[:]
            SCRIPT[:] = [[('play_game', {'steps': 'wait 700; tap #shutter; look'})], None]
            events = []
            job = {'prompt': u'【作者说】你自己玩一遍', 'mode': 'do', 'cwd': work, 'skill': 'x', 'session': None, 'state': d, 'limit': 60,
                   'tools': {'work': work, 'game': None, 'out': os.path.join(d, 'plays'), 'over': None, 'chrome': None, 'play': True}}
            res3 = agent.run(job, events.append, Ctl())
            back = [m['content'] for m in SEEN[-1]['body']['messages'] if m['role'] == 'tool']
            check('通用 API：试玩工具交给了模型', 'play_game' in [t['function']['name'] for t in SEEN[0]['body']['tools']])
            check('通用 API：模型要试玩，工作室真的玩了并把结果还给它', res3['error'] is None and back and u'试玩 3 步' in back[-1] and u'事件 shot' in back[-1])
            check('通用 API：试玩这一步作者看得懂', u'自己打开游戏玩了一遍' in [e['label'] for e in events if e['t'] == 'step'])
    finally:
        srv.shutdown()
        shutil.rmtree(d)


# ---------------------------------------------------------------- 3 服务端 + 测试代理
def test_server():
    print('服务端全流程（测试代理）')
    d = tempfile.mkdtemp()
    import subprocess
    port = 8900 + os.getpid() % 90
    env = dict(os.environ, STUDIO_PROVIDER='fake', STUDIO_PROJECTS=d, STUDIO_PORT=str(port), STUDIO_CONFIG=os.path.join(d, 'none.json'))
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = 'http://127.0.0.1:%d' % port

    def call(method, path, body=None, trusted=True):
        req = urllib.request.Request(base + urllib.request.quote(path, safe='/?=&'), method=method,
                                     data=None if body is None else json.dumps(body).encode('utf-8'),
                                     headers={'X-Studio': '1', 'Content-Type': 'application/json'} if trusted else {})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            return e.code, {}

    def wait(pid):
        for _ in range(100):
            time.sleep(0.2)
            m = call('GET', '/api/project/' + pid)[1]
            if not m.get('running'):
                return m
        return m

    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(base + '/api/status', timeout=1)
                break
            except Exception:
                time.sleep(0.1)
        check('没带工作室的请求头，改不了东西', call('POST', '/api/projects', {'text': 'x'}, trusted=False)[0] == 403)
        pid = call('POST', '/api/projects', {'text': u'等月亮'})[1]['id']
        check('路径穿越被拒绝', call('GET', '/p/' + pid + '/game/../../../server.py')[0] in (400, 404))
        call('POST', '/api/project/' + pid + '/chat', {'text': u'做一局', 'mode': 'do'})
        m = wait(pid)
        check('第一局自动存成 v1', len(m['versions']) == 1 and m['versions'][0]['by'] == 'ai' and m['name'] == u'月亮入镜')
        check('当前版里有游戏文件', os.path.getsize(os.path.join(d, pid, 'game', 'game.js')) > 3000)
        call('POST', '/api/project/' + pid + '/hand', {'offsets': {'title': {'dx': 0, 'dy': -20}}, 'note': u'手调标题'})
        call('POST', '/api/project/' + pid + '/chat', {'text': u'太难了，让新手容易点', 'mode': 'do'})
        m = wait(pid)
        game = open(os.path.join(d, pid, 'game', 'game.js'), encoding='utf-8').read()
        work = open(os.path.join(d, pid, '.studio', 'work', 'game.js'), encoding='utf-8').read()
        check('试改只落在副本里，当前版没动', 'value: 1400' in game and 'value: 2200' in work and m['trial'])
        check('作者说要保留的被记了下来', u'同一位置的得分不变' in m['rules'])
        m = call('POST', '/api/project/' + pid + '/adopt', {})[1]
        check('采用后写入当前版并存成新版本', 'value: 2200' in open(os.path.join(d, pid, 'game', 'game.js'), encoding='utf-8').read() and m['versions'][-1]['by'] == 'ai')
        m = call('POST', '/api/project/' + pid + '/undo', {})[1]
        check('撤回 AI 一轮：文件回去了，手改还在', 'value: 1400' in open(os.path.join(d, pid, 'game', 'game.js'), encoding='utf-8').read() and m['hand']['offsets'].get('title'))
        m = call('POST', '/api/project/' + pid + '/restore', {'n': 1})[1]
        check('恢复整版到 v1：连当时的手改一起回去', m['hand']['offsets'] == {} and m['versions'][-1]['by'] == 'restore')
        call('POST', '/api/project/' + pid + '/chat', {'text': u'太难了', 'mode': 'do'})
        wait(pid)
        m = call('POST', '/api/project/' + pid + '/drop', {})[1]
        check('放弃后副本回到当前版', m['trial'] is None and 'value: 1400' in open(os.path.join(d, pid, '.studio', 'work', 'game.js'), encoding='utf-8').read())
        call('POST', '/api/project/' + pid + '/chat', {'text': u'读一下技能', 'mode': 'do'})
        m = wait(pid)
        last = m['chat'][-1]
        first = guides.index('all')[0]['title']
        check('这一轮读了哪份手册、在什么配置下做的，都跟着消息记下来', last.get('guides') == [first] and last.get('setup', {}).get('guides') == 'all' and u'读了技能「%s」' % first in last['steps'])
        check('状态接口报出这次给模型的技能', first in call('GET', '/api/status')[1].get('guides', []))
        req = urllib.request.Request(base + '/api/skills?name=' + urllib.request.quote(u'我的节奏游戏心得.md'), method='POST', headers={'X-Studio': '1'},
                                     data=u'# 我的节奏游戏心得\n> 什么时候读：作者要做跟着音乐点的游戏时。\n\n判定要宽，谱面要能读。先做三十秒。'.encode('utf-8'))
        up = json.loads(urllib.request.urlopen(req, timeout=10).read().decode('utf-8'))
        lib = call('GET', '/api/skills')[1]['skills']
        check('技能库接口：官方的和刚上传的都在', up.get('src') == 'mine' and any(x['name'] == up['name'] for x in lib) and any(x['src'] == 'official' for x in lib))
        check('能读一份技能的全文', call('GET', '/api/skills/' + up['name'])[1].get('text', '').startswith(u'# 我的节奏游戏心得'))
        call('POST', '/api/project/' + pid + '/state', {'skills': [up['name']]})
        call('POST', '/api/project/' + pid + '/chat', {'text': u'读一下技能「我的节奏游戏心得」', 'mode': 'do'})
        m = wait(pid)
        check('作者上传的技能，模型读得到；给这款游戏指定的技能记在工程里', m['chat'][-1].get('guides') == [u'我的节奏游戏心得'] and m.get('skills') == [up['name']])
        call('POST', '/api/skills/' + up['name'] + '/toggle', {'on': False})
        check('关掉以后，状态里这次给模型的技能就少了它', u'我的节奏游戏心得' not in call('GET', '/api/status')[1].get('guides', []))
        call('POST', '/api/skills/' + up['name'] + '/delete', {})
        check('自己上传的可以删掉', not any(x['name'] == up['name'] for x in call('GET', '/api/skills')[1]['skills']))
        if play.status()['ready']:
            call('POST', '/api/project/' + pid + '/chat', {'text': u'你自己玩一遍', 'mode': 'do'})
            m = wait(pid)
            last = m['chat'][-1]
            ps = last.get('plays') or [{}]
            check('AI 自己玩了一遍，记录跟着这条消息', bool(ps[0].get('ok')) and len(ps[0].get('shots', [])) == 2 and u'玩了一遍' in last['text'])
            raw = b''
            if ps[0].get('shots'):
                raw = urllib.request.urlopen(base + urllib.request.quote('/p/' + pid + '/plays/' + ps[0]['dir'] + '/' + ps[0]['shots'][0]), timeout=10).read()
            check('试玩的截图能在工作室里看到', raw[:4] == b'\x89PNG')
            check('试玩不改游戏，没有多出一份试改', m['trial'] is None)
            check('状态接口说得出 AI 能不能试玩', call('GET', '/api/status')[1].get('play', {}).get('ready') is True)
    finally:
        proc.kill()
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 4 游戏和工作室之间的桥
def js_engine():
    cands = [shutil.which('node'), os.path.expanduser('~/.local/node/bin/node'), shutil.which('jsc'),
             '/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc']
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def test_sdk():
    print('游戏和工作室之间的桥')
    eng = js_engine()
    if not eng:
        print('  跳过  这台电脑上没有找到 node 或 jsc')
        return
    read = lambda *a: open(os.path.join(ROOT, *a), encoding='utf-8').read()
    # 给桥一个假的宿主：它发出去的消息都记在 posted 里，定时器立刻执行
    pre = ('var posted = [], handlers = {};\n'
           'var win = { parent: { postMessage: function (m) { posted.push(JSON.parse(JSON.stringify(m))); } },\n'
           '  addEventListener: function (k, fn) { (handlers[k] = handlers[k] || []).push(fn); } };\n'
           'var Studio;\n'
           '(function (window, setTimeout, clearTimeout) {\n' + read('sdk', 'studio-sdk.js') +
           '\nStudio = window.Studio; })(win, function (fn) { fn(); return 0; }, function () {});\n')
    d = tempfile.mkdtemp()
    try:
        f = os.path.join(d, 'sdk_test_all.js')
        with open(f, 'w', encoding='utf-8') as fh:
            fh.write(pre + read('tests', 'sdk_test.js'))
        out = subprocess.run([eng, f], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30).stdout.decode('utf-8', 'replace')
    finally:
        shutil.rmtree(d, ignore_errors=True)
    lines = [l.split('\t', 1) for l in out.splitlines() if l[:3] in ('ok\t', 'no\t')]
    for flag, name in lines:
        check(name, flag == 'ok')
    check('桥的检查脚本完整跑完（8 条）', len(lines) == 8)
    if len(lines) != 8:
        print(out[-600:])


# ---------------------------------------------------------------- 5 试玩工具
NOBRIDGE = u'''<!doctype html><html><head><meta charset="utf-8"><title>点点</title></head>
<body style="margin:0;font:20px sans-serif"><p id="n">点了 0 次</p><button id="b" style="width:200px;height:80px">点我</button>
<script>var n=0;document.getElementById('b').addEventListener('click',function(){n++;document.getElementById('n').textContent='点了 '+n+' 次';if(n===2)alert('两次了');});
document.addEventListener('keydown',function(e){document.getElementById('n').textContent='按了 '+e.code;});</script></body></html>'''


def test_play():
    print('试玩工具（真的把游戏打开来玩）')
    if not play.status()['ready']:
        print('  跳过  这台电脑上没有找到 Chrome、Edge 或 Chromium')
        return
    d = tempfile.mkdtemp()
    sample = open(os.path.join(ROOT, 'tests', 'sample', 'game.js'), encoding='utf-8').read()

    def make(name, edit=None):
        g = os.path.join(d, name)
        shutil.copytree(os.path.join(ROOT, 'agents', 'scaffold'), g)
        with open(os.path.join(g, 'game.js'), 'w', encoding='utf-8') as f:
            f.write(edit(sample) if edit else sample)
        return g

    def raw(*a):
        with open(os.path.join(d, *a), 'rb') as f:
            return f.read()

    try:
        g1 = make('g1')
        hit = 'wait until Math.abs(s.t - 700) < 9 max 3000; tap #shutter; look; wait 400; tap 195 580; wait 900; tap #shutter; look'
        r = play.play(g1, hit, out=os.path.join(d, 'o1'))
        ev = [e['data'] for st in r['steps'] for e in st.get('events', [])]
        check('等月亮走到圆心再点快门，真的打出 100 分', r['ok'] and len(ev) >= 1 and ev[0]['score'] == 100)
        check('晚 200 毫秒再点，分数照规则变低', len(ev) == 2 and ev[1]['late'] == 200 and ev[1]['score'] == 74)
        check('每次 look 留下一张截图', [st.get('shot') for st in r['steps'] if st['do'] == 'look'] == ['shot-01.png', 'shot-02.png'] and raw('o1', 'shot-01.png')[:4] == b'\x89PNG')
        look = r['steps'][2]
        check('读得到游戏状态和画面上的对象', look['state']['best'] == 100 and any(o['id'] == 'shutter' and o['w'] == 94 for o in look['objects']))
        check('没有把游戏弄出报错', r['errors'] == [] and r['missing'] == [])
        r2 = play.play(g1, hit, out=os.path.join(d, 'o2'))
        check('同样的操作重放一遍，每一步的状态和画面一模一样',
              json.dumps(r['steps'], sort_keys=True) == json.dumps(r2['steps'], sort_keys=True) and raw('o1', 'shot-02.png') == raw('o2', 'shot-02.png'))
        r = play.play(g1, 'wait 700; tap #shutter', out=os.path.join(d, 'o3'), over={'params': {'span': 2200}})
        ev = [e['data'] for st in r['steps'] for e in st.get('events', [])]
        check('作者手调的值在试玩里生效', len(ev) == 1 and ev[0]['late'] < -300)
        r = play.play(g1, 'checks', out=os.path.join(d, 'o5'))
        check('能跑游戏登记的规则检查', len(r['steps'][0]['checks']) == 4 and all(c['ok'] for c in r['steps'][0]['checks']))
        g2 = make('g2', lambda s: s.replace('value: 1400', 'value: 2200'))
        c = play.compare(g1, g2, 'wait 800; tap #shutter; look', out=os.path.join(d, 'c1'))
        check('同一串操作对比两版，说得出从哪一步开始不一样', [x['i'] for x in c['diffs']] == [2, 3] and 'best' in c['diffs'][1]['state'] and 'shot' in c['diffs'][1])
        check('同一版和自己对比，没有差别', play.compare(g1, g1, 'wait 800; tap #shutter; look', out=os.path.join(d, 'c2'))['diffs'] == [])
        g3 = make('g3', lambda s: s.replace('const cap = S.aim', 'const cap = notDefinedYet + S.aim', 1) + "\nnew Image().src = 'assets/cat.png';\n")
        r = play.play(g3, 'wait 300; look', out=os.path.join(d, 'o4'))
        check('游戏运行时出错，说得出是哪个文件哪一行', any('notDefinedYet' in e['message'] and 'game.js' in e['where'] for e in r['errors']))
        check('游戏要的文件不存在，说得出是哪个', 'assets/cat.png' in r['missing'])
        g4 = os.path.join(d, 'g4')
        os.makedirs(g4)
        with open(os.path.join(g4, 'index.html'), 'w', encoding='utf-8') as f:
            f.write(NOBRIDGE)
        r = play.play(g4, 'look; tap 100 110; tap 100 110; state; key ArrowLeft; state', out=os.path.join(d, 'o6'))
        check('没接桥的游戏也能玩：点得到，读得到页面文字', r['ok'] and u'点了 2 次' in r['steps'][3].get('page_text', '') and 'ArrowLeft' in r['steps'][5].get('page_text', ''))
        check('游戏弹出的对话框会被点掉并记下来', r.get('dialogs') == [u'两次了'])
        check('页面没写 viewport 时提醒', any('viewport' in n for n in r['notes']))
        r = play.play(g1, 'jump 3', out=os.path.join(d, 'o7'))
        check('看不懂的操作用人话解释，不崩', (not r['ok']) and u'看不懂' in r.get('failed', ''))
        r = play.play(g1, 'state', out=os.path.join(d, 'o9'), script='const xs = []; for (let t = 0; t <= P.span; t += 50) xs.push(scoreAt(pos(t))); return { best: Math.max(...xs), n: xs.length };')
        check('在游戏页面里跑一段分析代码，直接调用游戏自己的规则函数', r['ok'] and r['steps'][-1].get('result') == {'best': 100, 'n': 29})
        r = play.play(g1, 'state', out=os.path.join(d, 'o10'), script='return nothingHere + 1')
        check('分析代码写错了，说得出错在哪，不崩', r['ok'] and 'nothingHere' in r['steps'][-1].get('run_error', ''))
        r = play.play(g1, 'state', out=os.path.join(d, 'o11'), script="try { await fetch('https://example.com/', {mode: 'no-cors'}); return 'reached'; } catch (e) { return 'blocked'; }")
        check('试玩用的浏览器连不到外面的网络', r['steps'][-1].get('result') == 'blocked')
        text = play.summary(play.play(g1, 'wait 700; tap #shutter; look', out=os.path.join(d, 'o8')))
        check('给模型看的小结里有事件、状态和截图名', u'事件 shot' in text and u'状态 {' in text and 'shot-01.png' in text)
        # 作为 MCP 服务：和 Agent 说同一种话
        msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '0'}}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'play_game', 'arguments': {'steps': 'wait 800; tap #shutter; look', 'compare': True}}}]
        out = subprocess.run([sys.executable, os.path.join(ROOT, 'studio_mcp.py'), '--work', g2, '--game', g1, '--out', os.path.join(d, 'm'), '--guides', 'none'],
                             input=('\n'.join(json.dumps(m) for m in msgs) + '\n').encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120).stdout
        got = dict((m.get('id'), m.get('result') or {}) for m in (json.loads(l) for l in out.decode('utf-8').splitlines() if l.strip()))
        check('MCP：握手，报出 play_game 这个工具', got.get(1, {}).get('serverInfo', {}).get('name') == 'studio-play' and [t['name'] for t in got.get(2, {}).get('tools', [])] == ['play_game'])
        msgs[3] = {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'read_skill', 'arguments': {'name': 'design'}}}
        out2 = subprocess.run([sys.executable, os.path.join(ROOT, 'studio_mcp.py'), '--work', g2, '--out', os.path.join(d, 'm2')],
                              input=('\n'.join(json.dumps(m) for m in msgs) + '\n').encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60).stdout
        got2 = dict((m.get('id'), m.get('result') or {}) for m in (json.loads(l) for l in out2.decode('utf-8').splitlines() if l.strip()))
        check('MCP：同一个服务也给出创作手册', sorted(t['name'] for t in got2.get(2, {}).get('tools', [])) == ['play_game', 'read_skill'] and got2.get(3, {}).get('content', [{}])[0].get('text', '').startswith(u'# 玩法设计'))
        content = got.get(3, {}).get('content', [])
        check('MCP：对比两版，交回文字和两张不一样的截图', [c['type'] for c in content] == ['text', 'image', 'image'] and u'当前版' in content[0]['text'] and not got[3].get('isError'))
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 6 创作手册
def test_guides():
    print('技能库')
    allg, bor, meth = guides.index('all'), guides.index('core'), guides.index('methods')
    check('每份官方技能都有标题、什么时候读、来源和分类', len(allg) >= 40 and all(g['title'] and len(g['when']) > 12 and g['origin'] in (u'借鉴', u'自研', u'综合') and g['cat'] for g in allg))
    check('四档配置：全部、只给通用方法、只给四份核心的、一份都不给', sorted(g['name'] for g in bor) == ['design', 'diagnose', 'playtest', 'takeover'] and len(bor) < len(meth) < len(allg) and all(g['cat'] == u'通用方法' for g in meth) and guides.index('none') == [])
    sec = guides.section(allg, ['feel'])
    check('目录按分类排，每份一行带着什么时候读；作者指定的写在最后', all(('`%s`' % g['name']) in sec and g['when'] in sec for g in allg)
          and u'### 通用方法' in sec and u'指定了这几份' in sec and u'「手感与反馈」' in sec.split(u'指定了这几份')[1] and guides.section([]) == '')
    sizes = [len(guides.read(g['name'], allg)[1]) for g in allg]
    check('每份技能篇幅适中（600 到 4500 字）', min(sizes) >= 600 and max(sizes) <= 4500)
    check('没有的技能读不到', raises(lambda: guides.read('nothing', allg)))
    check('库里有三个分类：通用方法、游戏类型、常用写法', sorted(set(g['cat'] for g in allg)) == sorted([u'通用方法', u'游戏类型', u'常用写法']))
    eng = js_engine()
    if eng:
        import re
        n, bad = 0, []
        tmp = tempfile.mkdtemp()
        for g in allg:
            for k, code in enumerate(re.findall(r'```js\n(.*?)```', guides.read(g['name'], allg)[1], re.S)):
                n += 1
                f = os.path.join(tmp, 'b%d.js' % n)
                with open(f, 'w', encoding='utf-8') as fh:
                    fh.write('function __f(){\n' + code + '\n}')
                if subprocess.run([eng, f], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30).returncode != 0:
                    bad.append('%s 第 %d 段' % (g['name'], k + 1))
        shutil.rmtree(tmp, ignore_errors=True)
        check('技能里的每一段示例代码都没有语法错误（共 %d 段）%s' % (n, '：' + '、'.join(bad) if bad else ''), n > 10 and not bad)
    d = tempfile.mkdtemp()
    try:
        mine = os.path.join(d, u'作品', u'我的技能')
        g = guides.save_user(mine, u'../../恐怖游戏的氛围.md', u'# 恐怖游戏的氛围\n> 什么时候读：作者要做吓人的游戏时。\n\n少给信息，让玩家自己吓自己。声音先于画面。'.encode('utf-8'))
        check('上传自己的技能：存进作品文件夹里的「我的技能」，不会写到别处', g['src'] == 'mine' and g['cat'] == u'我的技能' and os.path.dirname(g['path']) == mine and os.listdir(os.path.join(d, u'作品')) == [u'我的技能'])
        g2 = guides.save_user(mine, 'design.md', u'---\nname: my-design\ndescription: Use when the author wants a rhythm game.\n---\n\n# Rhythm\n\nHit windows matter more than charts. Keep it readable.'.encode('utf-8'))
        check('别处拿来的 skill 也认：description 当作什么时候读；名字和官方的撞了就加前缀', g2['when'].startswith('Use when') and g2['name'] == u'我的-design' and g2['title'] == 'my-design')
        check('太短的、不是文本的不收', raises(lambda: guides.save_user(mine, 'x.md', b'hi')) and raises(lambda: guides.save_user(mine, 'x.md', b'\xff\xfe' * 200)))
        lib = guides.library(mine)
        check('库里官方的在前、我的在后', [x['src'] for x in lib][:len(allg)] == ['official'] * len(allg) and len(lib) == len(allg) + 2)
        guides.set_on(mine, 'perf', False)
        check('关掉一份以后，模型的目录里就没有它；界面里还看得到', 'perf' not in [x['name'] for x in guides.index('all', mine)] and any(x['name'] == 'perf' and not x['on'] for x in guides.library(mine)))
        check('只给核心的那一档，不带作者自己的', all(x['src'] == 'official' for x in guides.index('core', mine)) and len(guides.index('core', mine)) == 4)
        check('官方技能删不掉，自己的删得掉', raises(lambda: guides.delete_user(mine, 'design')) and guides.delete_user(mine, u'我的-design') and len(guides.library(mine)) == len(allg) + 1)
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    test_sandbox()
    test_chat_api()
    test_server()
    test_sdk()
    test_play()
    test_guides()
    bad = [n for n, ok in OK if not ok]
    print('\n%d 项里通过 %d 项' % (len(OK), len(OK) - len(bad)))
    sys.exit(1 if bad else 0)
