#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""不需要任何模型就能跑的检查。

    python3 tests/run_tests.py

它验证四件事：
1. 文件工具的沙箱：出不了工程目录，改不了作者的原件和工作室的桥。
2. 通用 API 这条路：起一个本地的模拟接口，按 OpenAI Chat Completions 的流式格式
   让「模型」依次调用工具写出一款游戏，检查工作室这边的循环、工具执行和对话历史。
3. 测试代理 + 服务端：建工程、做第一局、试改、采用、撤回、恢复、手改，全部走真实的 HTTP 接口。
4. 游戏和工作室之间的桥（studio-sdk.js）：自动检查不留痕迹。这一项需要 node 或 jsc，没有就跳过。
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
    check('桥的检查脚本完整跑完（7 条）', len(lines) == 7)
    if len(lines) != 7:
        print(out[-600:])


if __name__ == '__main__':
    test_sandbox()
    test_chat_api()
    test_server()
    test_sdk()
    bad = [n for n, ok in OK if not ok]
    print('\n%d 项里通过 %d 项' % (len(OK), len(OK) - len(bad)))
    sys.exit(1 if bad else 0)
