#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令跑一轮对照：同一批任务，在几种配置下各做一遍，把过程和结果记成一张表。

    python3 bench/run.py --provider fake                 先不花钱，用测试代理把流程走一遍
    python3 bench/run.py --tasks N1,E2 --setups A,C --yes  真的调用模型

配置（组别）：
    0   只有读写工程，不能自己试玩，没有技能      ← 一个普通的编程 Agent
    A   能自己试玩，没有技能
    B   能自己试玩 + 四份核心技能（玩法设计、接手与改稿、试玩与自修、体验诊断与数值）
    C   能自己试玩 + 整个技能库

每个「任务 × 组别」是一款单独的工程，互不相见。做完以后，这个脚本自己再把成品打开玩一遍
（看一眼、跑规则检查、等一会儿再看一眼），只记事实：能不能打开、有没有报错、检查过了几条。
好不好玩它不判断，表里留了空给人填。

真的调用模型会花你的额度，所以默认只打印计划；加上 --yes 才开始。
"""
import argparse
import csv
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import play                                             # noqa: E402

SETUPS = {'0': {'guides': 'none', 'play': '0', 'name': '只有编程能力'},
          'A': {'guides': 'none', 'play': '1', 'name': '能试玩，没有技能'},
          'B': {'guides': 'core', 'play': '1', 'name': '能试玩 + 四份核心技能'},
          'C': {'guides': 'all', 'play': '1', 'name': '能试玩 + 整个技能库'}}
FIXTURES = {'night-patrol': os.path.join(HERE, 'games', 'night-patrol'), 'moon': None}      # moon 用 tests/sample 现拼
COLS = ['任务编号', '陌生任务原话', '起点版本与素材', '作者要求保留', '组别', '模型及版本', '工具与预算', '实际读取的 Skill', '首局时间',
        '实际费用', '操作与观察证据', '修改是否误伤', '作者是否采用', '玩家盲测反馈', '失败原因与未测项',
        '它自己试玩了几遍', '改了哪些文件', '成品的规则检查', '成品运行报错', '同一串操作和起点对比', '工程位置']


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Studio(object):
    """一个只为这一组开的工作室服务。"""

    def __init__(self, setup, out, provider=None):
        self.port, self.dir = free_port(), os.path.join(out, setup, u'作品')
        os.makedirs(self.dir, exist_ok=True)
        env = dict(os.environ, STUDIO_GUIDES=SETUPS[setup]['guides'], STUDIO_PLAY=SETUPS[setup]['play'],
                   STUDIO_PROJECTS=self.dir, STUDIO_PORT=str(self.port))
        if provider:
            env['STUDIO_PROVIDER'] = provider
        self.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.base = 'http://127.0.0.1:%d' % self.port
        for _ in range(100):
            try:
                urllib.request.urlopen(self.base + '/api/status', timeout=1)
                return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError('工作室服务没有起来')

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + urllib.request.quote(path, safe='/?=&'), method=method,
                                     data=None if body is None else json.dumps(body).encode('utf-8'),
                                     headers={'X-Studio': '1', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            return {'error': e.read().decode('utf-8', 'replace')[:300]}

    def chat(self, pid, text, mode, limit):
        n = len(self.call('GET', '/api/project/' + pid)['chat'])
        self.call('POST', '/api/project/' + pid + '/chat', {'text': text, 'mode': mode})
        end = time.time() + limit
        while time.time() < end:
            time.sleep(0.5)
            m = self.call('GET', '/api/project/' + pid)
            if not m.get('running') and len(m.get('chat', [])) > n + 1:
                return m
        self.call('POST', '/api/project/' + pid + '/stop', {})
        time.sleep(2)
        return self.call('GET', '/api/project/' + pid)

    def close(self):
        self.proc.kill()


def fixture(name, tmp):
    if name == 'moon':
        d = os.path.join(tmp, 'moon')
        if not os.path.isdir(d):
            shutil.copytree(os.path.join(ROOT, 'agents', 'scaffold'), d)
            shutil.copy2(os.path.join(ROOT, 'tests', 'sample', 'game.js'), os.path.join(d, 'game.js'))
        return d
    return FIXTURES[name]


def one(st, task, setup, run_dir, limit, tmp):
    row = dict((c, '') for c in COLS)
    row.update({'任务编号': task['id'], '陌生任务原话': task['prompt'], '作者要求保留': task.get('keep', ''), '组别': '%s（%s）' % (setup, SETUPS[setup]['name']),
                '起点版本与素材': ('已有游戏：' + task['from']) if task.get('from') else '从空白开始'})
    src = fixture(task['from'], tmp) if task.get('from') else None
    meta = st.call('POST', '/api/projects', {'from': src, 'text': task['id'] + '-' + task['from']} if src else {'text': task['id']})
    if meta.get('error'):
        row['失败原因与未测项'] = '建工程失败：' + meta['error']
        return row
    pid = meta['id']
    proj = os.path.join(st.dir, pid)
    row['工程位置'] = proj
    if task.get('hand'):
        st.call('POST', '/api/project/' + pid + '/hand', dict(task['hand'], note='作者手调'))
    t0 = time.time()
    msgs, fails = [], []
    for text in [task['prompt']] + list(task.get('followups') or []):
        m = st.chat(pid, text, task.get('mode') or 'do', limit)
        last = m['chat'][-1] if m.get('chat') else {}
        msgs.append(last)
        if last.get('error'):
            fails.append(last['error'])
            break
        if m.get('trial'):
            st.call('POST', '/api/project/' + pid + '/adopt', {})          # 只为了量成品，不代表作者会采用
    first = msgs[0] if msgs else {}
    row['模型及版本'] = first.get('model', '')
    row['工具与预算'] = '试玩%s；技能 %s；单轮上限 %d 秒' % ('开' if (first.get('setup') or {}).get('play') else '关', (first.get('setup') or {}).get('guides', '?'), limit)
    row['实际读取的 Skill'] = '、'.join(g for x in msgs for g in x.get('guides', [])) or '没有读'
    row['首局时间'] = '%.0f 秒' % ((first.get('ms') or (time.time() - t0) * 1000) / 1000.0)
    row['实际费用'] = '；'.join('%.4f 美元' % x['cost'] for x in msgs if x.get('cost') is not None)
    row['它自己试玩了几遍'] = str(sum(len(x.get('plays', [])) for x in msgs))
    row['改了哪些文件'] = '、'.join(sorted(set(f for x in msgs for f in (x.get('summary') or {}).get('files', []))))
    with open(os.path.join(run_dir, 'messages.json'), 'w', encoding='utf-8') as f:
        json.dump(msgs, f, ensure_ascii=False, indent=1)
    # 这个脚本自己再把成品打开玩一遍，只记事实
    game = os.path.join(proj, 'game')
    if os.path.isfile(os.path.join(game, 'index.html')) and play.status()['ready']:
        hand = st.call('GET', '/api/project/' + pid).get('hand')
        r = play.play(game, 'look; checks; wait 1500; look', out=os.path.join(run_dir, u'成品'), over=hand)
        cs = next((s.get('checks') for s in r['steps'] if s.get('do') == 'checks'), None) or []
        row['成品的规则检查'] = ('%d / %d 通过' % (len([c for c in cs if c.get('ok')]), len(cs))) if cs else '没有登记'
        row['成品运行报错'] = '；'.join(e['message'] for e in r['errors'])[:300] or ('打不开：' + r['failed'] if r.get('failed') else '没有')
        if src:
            c = play.compare(src, game, 'look; wait 1500; tap 195 400; wait 800; look; state', out=os.path.join(run_dir, u'对比'), over=hand)
            row['同一串操作和起点对比'] = ('%d 步里有 %d 步不一样' % (len(c['a']['steps']), len(c['diffs']))) if not (c['a'].get('failed') or c['b'].get('failed')) else '没比成'
    elif not os.path.isfile(os.path.join(game, 'index.html')):
        row['成品运行报错'] = '没有做出能打开的游戏'
    row['操作与观察证据'] = run_dir
    row['失败原因与未测项'] = '；'.join(fails)
    return row


def main():
    ap = argparse.ArgumentParser(description='跑一轮对照，记成一张表。')
    ap.add_argument('--tasks', help='任务编号，逗号隔开；不写就是全部不需要素材的任务')
    ap.add_argument('--setups', default='A,C', help='组别，逗号隔开，可选 0 A B C。默认 A,C')
    ap.add_argument('--runs', type=int, default=1, help='每个「任务 × 组别」做几遍，默认 1')
    ap.add_argument('--out', help='结果放哪里，默认 bench-out/时间')
    ap.add_argument('--limit', type=int, default=900, help='单轮最多等多少秒')
    ap.add_argument('--provider', help='临时换一种模型接法，比如 fake')
    ap.add_argument('--yes', action='store_true', help='真的调用模型')
    a = ap.parse_args()
    with open(os.path.join(HERE, 'tasks.json'), encoding='utf-8') as f:
        tasks = json.load(f)
    want = [x.strip() for x in a.tasks.split(',')] if a.tasks else [t['id'] for t in tasks if not t.get('assets')]
    tasks = [t for t in tasks if t['id'] in want]
    setups = [x.strip() for x in a.setups.split(',') if x.strip() in SETUPS]
    n = len(tasks) * len(setups) * a.runs
    print('任务 %d 个 × 组别 %d 个 × 每格 %d 遍 = %d 款游戏' % (len(tasks), len(setups), a.runs, n))
    for t in tasks:
        print('  %s  %s%s' % (t['id'], t['prompt'], '  （要先准备素材，这一版脚本还不会自动带上）' if t.get('assets') else ''))
    if a.provider != 'fake' and not a.yes:
        print('\n这会真的调用模型 %d 次以上，花的是你的额度。确认要跑，加上 --yes。想先不花钱走一遍流程，用 --provider fake。' % n)
        return 0
    out = os.path.abspath(a.out or os.path.join('bench-out', time.strftime('%m%d-%H%M%S')))
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, '.fixtures')
    rows = []
    for setup in setups:
        st = Studio(setup, out, a.provider)
        try:
            status = json.loads(urllib.request.urlopen(st.base + '/api/status', timeout=30).read().decode('utf-8'))
            if not status.get('ready'):
                print('\n模型还没有接好：%s。%s' % (status.get('detail'), status.get('help', '')))
                return 2
            for t in tasks:
                for k in range(a.runs):
                    run_dir = os.path.join(out, setup, '%s-%d' % (t['id'], k + 1))
                    os.makedirs(run_dir, exist_ok=True)
                    print('\n[%s] %s 第 %d 遍：%s' % (setup, t['id'], k + 1, t['prompt']))
                    row = one(st, t, setup, run_dir, a.limit, tmp)
                    rows.append(row)
                    print('    %s｜读了：%s｜自己玩了 %s 遍｜规则检查 %s｜报错 %s%s' % (row['首局时间'], row['实际读取的 Skill'], row['它自己试玩了几遍'] or '0',
                          row['成品的规则检查'] or '—', row['成品运行报错'] or '—', ('｜失败：' + row['失败原因与未测项']) if row['失败原因与未测项'] else ''))
                    with open(os.path.join(out, u'实证记录.csv'), 'w', encoding='utf-8-sig', newline='') as f:
                        w = csv.DictWriter(f, fieldnames=COLS)
                        w.writeheader()
                        w.writerows(rows)
        finally:
            st.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print('\n记录表：%s' % os.path.join(out, u'实证记录.csv'))
    print('「修改是否误伤」「作者是否采用」「玩家盲测反馈」三栏是留给人填的。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
