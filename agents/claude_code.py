# -*- coding: utf-8 -*-
"""用 Claude Code 当代理。

工作室把作者的话交给命令行版的 Claude Code，让它在试改副本里读写文件。
它自带读、写、改、找文件的工具和对话记忆，工作室只负责把过程翻译给界面。

登录有两种办法，任选一种：
1. 在终端里运行一次  claude auth login  （用 Claude 订阅）
2. 启动工作室前设置环境变量 ANTHROPIC_API_KEY（按用量计费）
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import threading
import time

from .base import Agent, step_label


def find_bin(cfg=None):
    c = (cfg or {}).get('bin') or os.environ.get('STUDIO_CLAUDE_BIN')
    if c and os.path.exists(os.path.expanduser(c)):
        return os.path.expanduser(c)
    w = shutil.which('claude')
    if w:
        return w
    base = os.path.expanduser('~/Library/Application Support/Claude')
    tail = os.path.join('claude.app', 'Contents', 'MacOS', 'claude')
    cands = []
    for pat in ('claude-code-fixed/*', 'claude-code/*', 'claude-code/*/*', 'claude-code/*/*/*'):
        cands += glob.glob(os.path.join(base, pat, tail))
    cands += [os.path.expanduser('~/.claude/local/claude'), os.path.expanduser('~/.local/bin/claude')]
    cands = [p for p in cands if os.path.isfile(p) and os.access(p, os.X_OK)]
    cands.sort(key=os.path.getmtime, reverse=True)
    return cands[0] if cands else None


def clean_env():
    env = {'HOME': os.path.expanduser('~'), 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin', 'LANG': 'zh_CN.UTF-8', 'LC_ALL': 'zh_CN.UTF-8'}
    for k in ('USER', 'LOGNAME', 'TMPDIR', 'ANTHROPIC_API_KEY', 'SystemRoot', 'APPDATA', 'LOCALAPPDATA', 'USERPROFILE'):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


TOOLMAP = {'Read': 'read', 'Write': 'write', 'Edit': 'edit', 'MultiEdit': 'edit', 'Glob': 'find', 'Grep': 'find',
           'mcp__studio__play_game': 'play', 'mcp__studio__read_skill': 'skill'}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ClaudeCode(Agent):
    name = 'claude-code'

    def __init__(self, cfg):
        Agent.__init__(self, cfg)
        self._st = {'at': 0, 'value': None}

    @staticmethod
    def guide_title(job, name):
        for g in (job.get('guides') or []):
            if g['name'] == name:
                return g['title']
        return str(name or '')

    def login_command(self):
        b = find_bin(self.cfg)
        return '"%s" auth login' % b if b else ''

    def status(self, force=False):
        if not force and self._st['value'] and time.time() - self._st['at'] < 20:
            return self._st['value']
        b = find_bin(self.cfg)
        out = {'ready': False, 'detail': '', 'help': ''}
        if not b:
            out['detail'] = '没有找到 Claude Code'
            out['help'] = '安装 Claude 桌面端或命令行版的 Claude Code，或者在 config.json 里换一种 provider。'
        else:
            ok = bool(os.environ.get('ANTHROPIC_API_KEY'))
            if not ok:
                try:
                    r = subprocess.run([b, 'auth', 'status'], capture_output=True, text=True, timeout=20, env=clean_env())
                    ok = bool(json.loads(r.stdout or '{}').get('loggedIn'))
                except Exception as e:
                    out['detail'] = '查不到登录状态：%s' % e
            out['ready'] = ok
            if not ok:
                out['detail'] = out['detail'] or 'Claude Code 还没有登录'
                out['help'] = '在终端里运行一次下面这条命令，按提示在浏览器里登录。只需要做一次。'
                out['command'] = self.login_command()
        self._st = {'at': time.time(), 'value': out}
        return out

    def run(self, job, emit, ctl):
        b = find_bin(self.cfg)
        res = {'text': '', 'session': job.get('session'), 'error': None, 'login': False, 'model': '', 'ms': 0}
        if not b:
            res['error'] = '没有找到 Claude Code'
            return res
        tools = 'Read,Glob,Grep' if job['mode'] == 'talk' else 'Read,Write,Edit,Glob,Grep'
        cmd = [b, '-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
               '--permission-mode', 'acceptEdits', '--tools', tools, '--strict-mcp-config',
               '--setting-sources', 'project']
        tctx = job.get('tools')                  # 游戏专属的工具：一个只在这次运行里存在的 MCP 服务
        if tctx and (tctx.get('play') or tctx.get('skills')):
            ctxf = os.path.join(job['state'], 'tools-ctx.json')
            with open(ctxf, 'w', encoding='utf-8') as f:
                json.dump(tctx, f, ensure_ascii=False)
            mcp = {'mcpServers': {'studio': {'command': sys.executable, 'args': [os.path.join(ROOT, 'studio_mcp.py'), '--ctx', ctxf]}}}
            cmd += ['--mcp-config', json.dumps(mcp), '--allowedTools', 'mcp__studio__play_game', 'mcp__studio__read_skill']
        cmd += ['--append-system-prompt', job['skill']]
        if self.cfg.get('model'):
            cmd += ['--model', str(self.cfg['model'])]
        if isinstance(job.get('session'), str) and job['session']:
            cmd += ['--resume', job['session']]
        proc = subprocess.Popen(cmd, cwd=job['cwd'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=clean_env(), text=True, encoding='utf-8', errors='replace')
        ctl.kill = proc.kill
        proc.stdin.write(job['prompt'])
        proc.stdin.close()
        err_buf = []
        threading.Thread(target=lambda: err_buf.extend(proc.stderr.readlines()), daemon=True).start()
        timer = threading.Timer(job.get('limit') or 900, lambda: (res.__setitem__('error', '做得太久了，已经停下'), proc.kill()))
        timer.start()
        last, final = '', None
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            typ = ev.get('type')
            if typ == 'system' and ev.get('subtype') == 'init':
                res['session'] = ev.get('session_id') or res['session']
                res['model'] = ev.get('model') or ''
            elif typ == 'stream_event':
                e = ev.get('event') or {}
                if e.get('type') == 'message_start':
                    last = ''
                    emit({'t': 'newtext'})
                elif e.get('type') == 'content_block_delta' and (e.get('delta') or {}).get('type') == 'text_delta':
                    d = e['delta'].get('text') or ''
                    last += d
                    emit({'t': 'delta', 'text': d})
            elif typ == 'assistant':
                for blk in ((ev.get('message') or {}).get('content') or []):
                    if blk.get('type') == 'tool_use':
                        inp = blk.get('input') or {}
                        emit({'t': 'step', 'label': step_label(TOOLMAP.get(blk.get('name'), blk.get('name')), inp.get('file_path') or inp.get('path') or self.guide_title(job, inp.get('name')))})
                    elif blk.get('type') == 'text' and blk.get('text'):
                        last = blk['text']
            elif typ == 'result':
                final = ev.get('result')
                res['session'] = ev.get('session_id') or res['session']
                res['ms'] = ev.get('duration_ms') or 0
                if ev.get('total_cost_usd') is not None:
                    res['cost'] = ev.get('total_cost_usd')
                if ev.get('is_error'):
                    res['error'] = str(ev.get('result') or '出错了')
                mu = ev.get('modelUsage') or {}
                if mu:
                    res['model'] = sorted(mu.keys(), key=lambda k: -(mu[k].get('outputTokens') or 0))[0]
        proc.wait()
        timer.cancel()
        res['text'] = final if final is not None else last
        if proc.returncode not in (0, None) and not res['error'] and final is None and not ctl.stopped:
            res['error'] = (''.join(err_buf).strip() or '代理异常退出')[-400:]
        if res['error'] and ('Not logged in' in res['error'] or '/login' in res['error']):
            res['login'] = True
            self._st = {'at': 0, 'value': None}
        return res


def make(cfg):
    return ClaudeCode(cfg)
