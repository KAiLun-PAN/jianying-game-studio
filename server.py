#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""游戏工作室的本地服务。只用 Python 标准库。

它管三件事：
1. 工程：每款游戏一个文件夹，里面有当前版（game/）、试改副本（.studio/work/）和历史版本。
2. 代理：把作者的话交给 Claude Code，让它在试改副本里读写游戏文件，把过程流式送回界面。
3. 手改：作者亲手调的数值、位置和文字存在代码外面，AI 改代码时碰不到它们。
"""
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import agents  # noqa: E402
import play as playtool  # noqa: E402
from agents import guides  # noqa: E402

WEB = os.path.join(ROOT, 'web')
SDK = os.path.join(ROOT, 'sdk', 'studio-sdk.js')
SCAFFOLD = os.path.join(ROOT, 'agents', 'scaffold')
SKILL = os.path.join(ROOT, 'agents', 'skill.md')
SKILL_PLAY = os.path.join(ROOT, 'agents', 'skill-play.md')


def load_config():
    """config.json 可以没有。环境变量优先于文件，方便在别的环境里接入。"""
    cfg = {}
    path = os.environ.get('STUDIO_CONFIG') or os.path.join(ROOT, 'config.json')
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
    for env, key in (('STUDIO_PROVIDER', 'provider'), ('STUDIO_MODEL', 'model'), ('STUDIO_BASE_URL', 'base_url'),
                     ('STUDIO_PROJECTS', 'projects'), ('STUDIO_PORT', 'port'), ('STUDIO_GUIDES', 'guides'),
                     ('STUDIO_PLAY', 'play'), ('STUDIO_CHROME', 'chrome')):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    return cfg


CONFIG = load_config()
PROJECTS = os.path.abspath(os.path.expanduser(str(CONFIG.get('projects') or '~/Desktop/游戏工作室作品')))
PORT = int(CONFIG.get('port') or 8830)
RUN_LIMIT = int(CONFIG.get('run_limit') or 900)
MAX_UPLOAD = 80 * 1024 * 1024
AGENT = agents.make(CONFIG)
GUIDES = CONFIG.get('guides') if CONFIG.get('guides') not in (None, '') else 'all'      # all / methods / core / none：给模型哪些技能
MY_SKILLS = os.path.join(PROJECTS, '我的技能')                                         # 作者自己的技能放在作品文件夹里


def skill_index():
    return guides.index(GUIDES, MY_SKILLS)


def skill_card(g):
    return dict((k, g[k]) for k in ('name', 'title', 'when', 'origin', 'cat', 'src', 'size', 'on'))
PLAY_ON = str(CONFIG.get('play', True)).lower() not in ('0', 'false', 'no', 'off')    # 关掉后模型不能自己试玩（做对照时用）


def play_state():
    st = playtool.status(CONFIG.get('chrome'))
    if not PLAY_ON:
        st = {'ready': False, 'detail': '在配置里关掉了（play: false）'}
    return st

LOCKS, RUNS = {}, {}
GUARD = threading.Lock()


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def lock_of(pid):
    with GUARD:
        if pid not in LOCKS:
            LOCKS[pid] = threading.RLock()
        return LOCKS[pid]


def agent_status(force=False):
    try:
        st = dict(AGENT.status(force) if force else AGENT.status())
    except TypeError:
        st = dict(AGENT.status())
    except Exception as e:
        st = {'ready': False, 'detail': str(e), 'help': ''}
    st['provider'] = getattr(AGENT, 'provider', '')
    st['play'] = play_state()                                    # AI 能不能自己打开游戏试玩
    st['guides'] = [g['title'] for g in skill_index()]           # 这次给模型的技能
    st['guides_mode'] = GUIDES if isinstance(GUIDES, str) else 'some'
    st['projects'] = PROJECTS
    return st


# ---------------------------------------------------------------- 工程文件夹

def safe_pid(pid):
    if not pid or pid.startswith('.') or '/' in pid or '\\' in pid or '\x00' in pid:
        raise ValueError('bad project id')
    p = os.path.realpath(os.path.join(PROJECTS, pid))
    if os.path.dirname(p) != os.path.realpath(PROJECTS):
        raise ValueError('bad project id')
    return p


def P(pid, *parts):
    return os.path.join(safe_pid(pid), *parts)


def meta_path(pid):
    return P(pid, '.studio', 'meta.json')


def load_meta(pid):
    with open(meta_path(pid), encoding='utf-8') as f:
        return json.load(f)


def save_meta(pid, meta):
    meta['updated'] = now()
    tmp = meta_path(pid) + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, meta_path(pid))


def visible(name):
    return not name.startswith('.')


def mirror(src, dst, keep=()):
    """让 dst 变成 src 的样子。以点开头的文件不算游戏的一部分，不复制；keep 里的名字在 dst 里原样留着。"""
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(dst):
        if name in keep:
            continue
        p = os.path.join(dst, name)
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
        else:
            os.remove(p)
    for name in os.listdir(src):
        if not visible(name):
            continue
        s, d = os.path.join(src, name), os.path.join(dst, name)
        if os.path.isdir(s):
            shutil.copytree(s, d, ignore=shutil.ignore_patterns('.*'))
        else:
            shutil.copy2(s, d)


def file_map(root):
    out = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if visible(d)]
        for fn in files:
            if not visible(fn):
                continue
            p = os.path.join(base, fn)
            h = hashlib.sha1()
            with open(p, 'rb') as f:
                for chunk in iter(lambda: f.read(1 << 16), b''):
                    h.update(chunk)
            out[os.path.relpath(p, root)] = h.hexdigest()
    return out


def changed_files(a, b):
    ma, mb = file_map(a), file_map(b)
    return sorted(k for k in set(ma) | set(mb) if ma.get(k) != mb.get(k))


def create_project(text):
    os.makedirs(PROJECTS, exist_ok=True)
    slug = re.sub(r'[^\w\u4e00-\u9fff]+', '', text or '')[:10] or '新游戏'
    pid = time.strftime('%m%d-%H%M%S') + '-' + slug
    root = safe_pid(pid)
    work = os.path.join(root, '.studio', 'work')
    os.makedirs(os.path.join(root, 'game'))
    os.makedirs(os.path.join(root, '.studio', 'versions'))
    os.makedirs(os.path.join(root, '素材'))
    shutil.copytree(SCAFFOLD, work)
    shutil.copy2(SDK, os.path.join(work, 'studio-sdk.js'))
    meta = {'id': pid, 'name': '新游戏', 'created': now(), 'session': None, 'versions': [], 'trial': None,
            'hand': {'params': {}, 'offsets': {}, 'texts': {}}, 'rules': [], 'pins': [], 'tools': [],
            'assets': [], 'chat': [], 'notes': [], 'stamp': 0}
    save_meta(pid, meta)
    return meta


def import_project(src, name=''):
    """接手一款已有的游戏：把一个放着 index.html 的文件夹原样收进来，作为这份草稿的 v1。"""
    src = os.path.abspath(os.path.expanduser(str(src or '')))
    if not os.path.isfile(os.path.join(src, 'index.html')):
        raise ValueError('这个文件夹里没有 index.html：%s' % src)
    total = 0
    for base, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', 'play-out')]
        total += sum(os.path.getsize(os.path.join(base, f)) for f in files if not f.startswith('.'))
    if total > 200 * 1024 * 1024:
        raise ValueError('这个文件夹超过 200 MB，先把用不到的大文件拿走')
    meta = create_project(name or os.path.basename(src.rstrip(os.sep)))
    pid = meta['id']
    with lock_of(pid):
        work, game = P(pid, '.studio', 'work'), P(pid, 'game')
        shutil.rmtree(work)
        shutil.copytree(src, work, ignore=shutil.ignore_patterns('.*', 'node_modules', 'play-out'))
        if not os.path.exists(os.path.join(work, 'studio-sdk.js')):
            shutil.copy2(SDK, os.path.join(work, 'studio-sdk.js'))          # 放一份在旁边，游戏以后想接就能接
        mirror(work, game)
        meta = load_meta(pid)
        meta['name'] = (name or os.path.basename(src.rstrip(os.sep)))[:40] or '导入的游戏'
        add_version(pid, meta, 'import', '接手时的样子', copy_from=game, key='first')
        meta['chat'].append({'who': 'sys', 'text': '接手了一款已有的游戏，原样存为 v1。可以先让 AI 看看它是怎么玩的。', 'at': now()})
        save_meta(pid, meta)
    return meta


def list_projects():
    out = []
    if not os.path.isdir(PROJECTS):
        return out
    for name in os.listdir(PROJECTS):
        try:
            m = load_meta(name)
        except Exception:
            continue
        last = m['versions'][-1] if m['versions'] else None
        out.append({'id': m['id'], 'name': m['name'], 'updated': m.get('updated', ''), 'versions': len(m['versions']),
                    'note': last['note'] if last else '还没有做出第一局', 'trial': bool(m.get('trial'))})
    out.sort(key=lambda x: x['updated'], reverse=True)
    return out


def cur_dir(meta):
    return str(meta['versions'][-1]['dir']) if meta['versions'] else None


def add_version(pid, meta, by, note, copy_from=None, same_files=False, key=None):
    """记一个版本。AI 的版本存一份文件快照；手改、撤回、恢复只指向已有的快照。"""
    n = len(meta['versions']) + 1
    d = cur_dir(meta) if same_files else str(n)
    if copy_from:
        dst = P(pid, '.studio', 'versions', str(n))
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.copytree(copy_from, dst, ignore=shutil.ignore_patterns('.*'))
        d = str(n)
    v = {'n': n, 'by': by, 'note': note, 'at': now(), 'dir': d, 'hand': json.loads(json.dumps(meta['hand']))}
    if key:
        v['key'] = key
    meta['versions'].append(v)
    meta['stamp'] = meta.get('stamp', 0) + 1
    return v


# ---------------------------------------------------------------- 试改、采用、放弃、撤回、恢复

def do_adopt(pid):
    with lock_of(pid):
        meta = load_meta(pid)
        t = meta.get('trial')
        if not t:
            return meta
        mirror(P(pid, '.studio', 'work'), P(pid, 'game'))
        title = (t.get('summary') or {}).get('title') or '采用了一次修改'
        v = add_version(pid, meta, 'ai', title, copy_from=P(pid, 'game'))
        for m in meta['chat']:
            if m.get('state') == 'open':
                m['state'], m['ver'] = 'adopted', v['n']
        meta['trial'] = None
        save_meta(pid, meta)
        return meta


def do_drop(pid, silent=False):
    with lock_of(pid):
        meta = load_meta(pid)
        if not meta.get('trial'):
            return meta
        mirror(P(pid, 'game'), P(pid, '.studio', 'work'), keep=('.ref',))
        for m in meta['chat']:
            if m.get('state') == 'open':
                m['state'] = 'dropped'
        meta['trial'] = None
        meta['stamp'] = meta.get('stamp', 0) + 1
        meta['notes'].append('上一份试改被作者放弃了，文件已经回到 v%d 的内容。以文件为准。' % len(meta['versions']))
        if not silent:
            meta['chat'].append({'who': 'sys', 'text': '已放弃这份试改，草稿没有变化', 'at': now()})
        save_meta(pid, meta)
        return meta


def restore_files(pid, d):
    src = P(pid, '.studio', 'versions', str(d))
    mirror(src, P(pid, 'game'))
    mirror(src, P(pid, '.studio', 'work'), keep=('.ref',))


def do_undo(pid):
    with lock_of(pid):
        meta = load_meta(pid)
        if meta.get('trial'):
            do_drop(pid, silent=True)
            meta = load_meta(pid)
        vs = meta['versions']
        target = None
        for v in reversed(vs):
            if v['by'] == 'ai' and not v.get('undone') and v['n'] > 1:
                target = v
                break
        if not target:
            return meta
        prev = None
        for v in reversed(vs[:target['n'] - 1]):
            if not v.get('undone') or v['by'] != 'ai':
                prev = v
                break
        prev = prev or vs[0]
        restore_files(pid, prev['dir'])
        target['undone'] = True
        nv = add_version(pid, meta, 'undo', '撤回「%s」，手改保留' % target['note'], same_files=True)
        nv['dir'] = prev['dir']
        meta['notes'].append('作者撤回了「%s」这一轮修改，文件已经回到 v%d 的内容。以文件为准。' % (target['note'], prev['n']))
        meta['chat'].append({'who': 'sys', 'text': '已撤回 AI 的「%s」，你的手改都还在' % target['note'], 'at': now()})
        save_meta(pid, meta)
        return meta


def do_restore(pid, n):
    with lock_of(pid):
        meta = load_meta(pid)
        if meta.get('trial'):
            do_drop(pid, silent=True)
            meta = load_meta(pid)
        v = meta['versions'][n - 1]
        restore_files(pid, v['dir'])
        meta['hand'] = json.loads(json.dumps(v.get('hand') or {'params': {}, 'offsets': {}, 'texts': {}}))
        nv = add_version(pid, meta, 'restore', '恢复整版到 v%d' % n, same_files=True)
        nv['dir'] = v['dir']
        meta['notes'].append('作者把草稿整体恢复到了 v%d，文件已经换回那一版。以文件为准。' % n)
        meta['chat'].append({'who': 'sys', 'text': '已整体恢复到 v%d' % n, 'at': now()})
        save_meta(pid, meta)
        return meta


def do_hand(pid, body):
    """作者亲手改的数值、位置和文字。值为 null 表示拿掉这条手改。"""
    with lock_of(pid):
        meta = load_meta(pid)
        hand = meta['hand']
        for g in ('params', 'offsets', 'texts'):
            for k, v in (body.get(g) or {}).items():
                if v is None:
                    hand[g].pop(k, None)
                else:
                    hand[g][k] = v
        note = str(body.get('note') or '手改')[:60]
        if meta['versions']:
            last = meta['versions'][-1]
            if last['by'] == 'me' and last['note'] == note:
                last['hand'], last['at'] = json.loads(json.dumps(hand)), now()
            else:
                add_version(pid, meta, 'me', note, same_files=True)
        save_meta(pid, meta)
        return meta


def do_state(pid, body):
    with lock_of(pid):
        meta = load_meta(pid)
        for k in ('pins', 'rules', 'skills'):                       # skills：作者给这款游戏指定必读的技能
            if isinstance(body.get(k), list):
                meta[k] = [str(x)[:120] for x in body[k]][:40]
        if isinstance(body.get('name'), str) and body['name'].strip():
            meta['name'] = body['name'].strip()[:40]
        save_meta(pid, meta)
        return meta


def safe_name(name):
    name = os.path.basename(name or '').strip().replace('\x00', '')
    name = re.sub(r'[\\/:*?"<>|]+', '_', name)
    if not name or name.startswith('.'):
        name = '素材_' + name.lstrip('.')
    return name[:80]


def place_asset(pid, name, use):
    src = P(pid, '素材', name)
    work = P(pid, '.studio', 'work')
    for sub in ('assets', '.ref'):
        p = os.path.join(work, sub, name)
        if os.path.exists(p):
            os.remove(p)
    g = P(pid, 'game', 'assets', name)
    if use == 'direct':
        for dst in (os.path.join(work, 'assets'), P(pid, 'game', 'assets')):
            os.makedirs(dst, exist_ok=True)
            shutil.copy2(src, os.path.join(dst, name))
    else:
        os.makedirs(os.path.join(work, '.ref'), exist_ok=True)
        shutil.copy2(src, os.path.join(work, '.ref', name))
        if os.path.exists(g):
            os.remove(g)


def do_asset(pid, name, use, data):
    name = safe_name(name)
    use = 'ref' if use == 'ref' else 'direct'
    with lock_of(pid):
        meta = load_meta(pid)
        with open(P(pid, '素材', name), 'wb') as f:
            f.write(data)
        place_asset(pid, name, use)
        kind = (mimetypes.guess_type(name)[0] or '').split('/')[0] or 'file'
        meta['assets'] = [a for a in meta['assets'] if a['name'] != name] + [{'name': name, 'use': use, 'size': len(data), 'kind': kind}]
        save_meta(pid, meta)
        return meta


def do_asset_use(pid, name, use):
    with lock_of(pid):
        meta = load_meta(pid)
        for a in meta['assets']:
            if a['name'] == name:
                a['use'] = 'ref' if use == 'ref' else 'direct'
                place_asset(pid, name, a['use'])
        save_meta(pid, meta)
        return meta


# ---------------------------------------------------------------- 把作者的话交给代理

class Run(object):
    def __init__(self):
        self.events, self.cond, self.done, self.kill, self.stopped = [], threading.Condition(), False, None, False

    def emit(self, ev):
        with self.cond:
            self.events.append(ev)
            self.cond.notify_all()

    def finish(self):
        with self.cond:
            self.done = True
            self.cond.notify_all()


def describe_hand(hand):
    bits = []
    for k, v in (hand.get('params') or {}).items():
        bits.append('参数 %s = %s' % (k, v))
    for k, v in (hand.get('offsets') or {}).items():
        bits.append('对象 %s 被拖动了（横 %s，纵 %s）' % (k, v.get('dx', 0), v.get('dy', 0)))
    for k, v in (hand.get('texts') or {}).items():
        bits.append('对象 %s 的文字改成「%s」' % (k, v))
    return '；'.join(bits)


def build_prompt(meta, text, mode, ctx, refs):
    parts = []
    if mode == 'talk':
        parts.append('【聊思路】这一条只聊做法，不要改任何文件。')
    if not meta['versions']:
        parts.append('【状态】这是这款游戏的第一局，工程里还只有空壳。')
    for n in meta.get('notes') or []:
        parts.append('【状态】' + n)
    if meta.get('trial'):
        parts.append('【状态】现在有一份还没采用的试改，作者正在玩它。这次接着在它上面改。')
    parts.append('【作者说】' + text)
    if ctx:
        s = '【作者指着】' + str(ctx.get('label') or '')
        if ctx.get('id'):
            s += '（对象 id：%s）' % ctx['id']
        parts.append(s)
    direct = [r['name'] for r in refs if r.get('use') != 'ref']
    ref = [r['name'] for r in refs if r.get('use') == 'ref']
    if direct:
        parts.append('【直接用原件】已放在 assets/：' + '、'.join(direct))
    if ref:
        parts.append('【仅供参考】已放在 .ref/：' + '、'.join(ref) + '。可以看，不要放进游戏。')
    if meta.get('rules'):
        parts.append('【作者说过要保留的】' + '；'.join(meta['rules']))
    h = describe_hand(meta.get('hand') or {})
    if h:
        parts.append('【作者手调的值】' + h + '。它们存在代码外面，会盖过默认值。')
    return '\n'.join(parts)


BLOCK = re.compile(r'```studio\s*\n(.*?)\n```', re.S)


def split_reply(text):
    """把回复最后的 studio 代码块取出来，剩下的是给作者看的话。"""
    summary = None
    m = None
    for m in BLOCK.finditer(text or ''):
        pass
    if m:
        try:
            summary = json.loads(m.group(1))
        except Exception:
            summary = None
        text = (text[:m.start()] + text[m.end():]).strip()
    if summary is not None and not isinstance(summary, dict):
        summary = None
    return summary, (text or '').strip()


def run_agent(pid, run, text, mode, ctx, refs):
    work = P(pid, '.studio', 'work')
    steps = []
    state = {'text': '', 'final': None, 'session': None, 'error': None, 'model': '', 'ms': 0, 'login': False, 'cost': None}

    def emit(ev):
        if ev.get('t') == 'step':
            if steps and steps[-1] == ev.get('label'):
                return
            steps.append(ev.get('label'))
        run.emit(ev)

    try:
        with lock_of(pid):
            meta = load_meta(pid)
            if mode != 'talk' and not meta.get('trial') and meta['versions']:
                mirror(P(pid, 'game'), work, keep=('.ref',))        # 每次试改都从当前版的一份新副本开始
            if not os.path.exists(os.path.join(work, 'studio-sdk.js')):
                shutil.copy2(SDK, os.path.join(work, 'studio-sdk.js'))
            prompt = build_prompt(meta, text, mode, ctx, refs)
            session = meta.get('session')
            state['before'] = file_map(work)
            has_game, hand, pinned = bool(meta['versions']), meta.get('hand'), list(meta.get('skills') or [])
        with open(SKILL, encoding='utf-8') as f:
            skill = f.read()
        run.emit({'t': 'start'})
        job = {'prompt': prompt, 'mode': mode, 'cwd': work, 'skill': skill, 'session': session,
               'state': P(pid, '.studio'), 'limit': RUN_LIMIT}
        can_play = play_state()['ready']                             # 让 AI 能真的把游戏打开来玩
        idx = skill_index()                                          # 这次给它哪些技能（官方的 + 作者自己的，去掉关掉的）
        state['plays'] = P(pid, '.studio', 'plays', time.strftime('%m%d-%H%M%S') + '-%03d' % (int(time.time() * 1000) % 1000))   # 每一轮一个自己的文件夹
        state['setup'] = {'play': can_play, 'guides': GUIDES if isinstance(GUIDES, str) else 'some'}
        job['tools'] = {'work': work, 'game': P(pid, 'game') if has_game else None, 'out': state['plays'],
                        'over': hand, 'chrome': CONFIG.get('chrome'), 'play': can_play, 'skills': idx}
        job['guides'] = idx
        if can_play:
            with open(SKILL_PLAY, encoding='utf-8') as f:
                job['skill'] += '\n\n' + f.read()
        if idx:
            job['skill'] += '\n\n' + guides.section(idx, pinned)
        res = AGENT.run(job, emit, run) or {}
        state.update({'text': res.get('text') or '', 'final': res.get('text'), 'session': res.get('session'),
                      'error': res.get('error'), 'model': res.get('model') or '', 'ms': res.get('ms') or 0,
                      'login': bool(res.get('login')), 'cost': res.get('cost')})
    except Exception as e:
        state['error'] = str(e)
    finish_run(pid, run, mode, steps, state)


def collect_plays(pid, d):
    """这一轮里 AI 自己玩过的每一遍：做了什么、看到了什么、截图在哪。"""
    out = []
    if not d or not os.path.isdir(d):
        return out
    for n in sorted(os.listdir(d)):
        f = os.path.join(d, n, 'call.json')
        if not os.path.isfile(f):
            continue
        try:
            with open(f, encoding='utf-8') as fh:
                c = json.load(fh)
        except (OSError, ValueError):
            continue
        out.append({'dir': os.path.basename(d) + '/' + n, 'steps': str(c.get('steps', ''))[:400], 'shots': list(c.get('shots') or [])[:8],
                    'ok': bool(c.get('ok')), 'errors': int(c.get('errors') or 0), 'compare': bool(c.get('compare')),
                    'head': str(c.get('head', ''))[:200], 'text': str(c.get('text', ''))[:4000]})
    root = os.path.dirname(d)
    old = sorted(x for x in os.listdir(root) if os.path.isdir(os.path.join(root, x)))[:-40]      # 只留最近四十轮的截图
    for x in old:
        shutil.rmtree(os.path.join(root, x), ignore_errors=True)
    return out


def finish_run(pid, run, mode, steps, state):
    with lock_of(pid):
        meta = load_meta(pid)
        work, game = P(pid, '.studio', 'work'), P(pid, 'game')
        summary, text = split_reply(state['final'] if state['final'] is not None else state['text'])
        msg = {'who': 'ai', 'text': text, 'steps': steps, 'at': now(), 'model': state['model'], 'ms': state['ms']}
        read = []
        gf = os.path.join(state.get('plays') or '', 'guides.txt')
        if state.get('plays') and os.path.isfile(gf):
            with open(gf, encoding='utf-8') as fh:
                for ln in fh.read().split('\n'):
                    t = ln.split('\t')[-1].strip()
                    if t and t not in read:
                        read.append(t)
        plays = collect_plays(pid, state.get('plays'))
        if plays:
            msg['plays'] = plays
        if read:
            msg['guides'] = read                                    # 这一轮里它读了哪几份创作手册
        if state.get('cost') is not None:
            msg['cost'] = state['cost']                             # 这一轮花了多少（模型服务报了才有）
        if state.get('setup'):
            msg['setup'] = state['setup']                           # 这一轮是在什么配置下做的（对照实验要用）
        if run.stopped:
            msg['text'] = (text + '\n' if text else '') + '（已停止）'
        if state['error'] and not run.stopped:
            msg['error'] = state['error']
            msg['login'] = state['login']
            if state['login']:
                msg['text'] = ''
        if state['session'] is not None:
            meta['session'] = state['session']
        meta['notes'] = []
        changed = [] if mode == 'talk' else changed_files(game, work)
        if state.get('before') is not None and state['before'] != file_map(work):
            meta['stamp'] = meta.get('stamp', 0) + 1                    # 文件动过，界面要重新载入作品
        if run.stopped and changed:
            if not meta.get('trial') and meta['versions']:
                mirror(game, work, keep=('.ref',))                      # 中途停下：不留半截修改
                meta['stamp'] = meta.get('stamp', 0) + 1
            changed = []
        if mode != 'talk' and not changed and meta.get('trial') and not state['error'] and not run.stopped:
            for m in meta['chat']:                                      # 试改被改回了当前版的样子，没有东西可采用了
                if m.get('state') == 'open':
                    m['state'] = 'reverted'
            meta['trial'] = None
        playable = os.path.getsize(os.path.join(work, 'game.js')) > 80 if os.path.exists(os.path.join(work, 'game.js')) else False
        if changed and not state['error'] and playable:
            summary = summary or {}
            summary.setdefault('title', '第一局' if not meta['versions'] else '修改了游戏')
            summary['files'] = changed
            for r in summary.get('keep') or []:
                r = str(r)[:120]
                if r and r not in meta['rules']:
                    meta['rules'].append(r)
            for k in summary.get('tune') or []:
                if k not in meta['tools']:
                    meta['tools'].append(k)
            if summary.get('name') and (not meta['versions'] or meta['name'] == '新游戏'):
                meta['name'] = str(summary['name'])[:40]
            msg['summary'] = summary
            for m in meta['chat']:
                if m.get('state') == 'open':
                    m['state'] = 'merged'                              # 同一份试改接着改，旧卡片并进新的
            if not meta['versions']:
                mirror(work, game)
                v = add_version(pid, meta, 'ai', summary['title'], copy_from=game, key='first')
                msg['state'], msg['ver'] = 'adopted', v['n']
            else:
                meta['trial'] = {'at': now(), 'summary': summary}
                meta['stamp'] = meta.get('stamp', 0) + 1
                msg['state'] = 'open'
        elif summary and summary.get('ask'):
            msg['summary'] = {'ask': summary['ask']}
        elif state['error'] and not meta.get('trial') and meta['versions'] and not run.stopped:
            mirror(game, work, keep=('.ref',))                          # 出错时不留半截修改
        meta['chat'].append(msg)
        save_meta(pid, meta)
    run.emit({'t': 'done', 'ok': not state['error'], 'login': state['login']})
    run.finish()


def start_chat(pid, body):
    text = str(body.get('text') or '').strip()
    if not text:
        raise ValueError('空消息')
    mode = 'talk' if body.get('mode') == 'talk' else 'do'
    with GUARD:
        r = RUNS.get(pid)
        if r and not r.done:
            raise RuntimeError('上一条还在做')
        run = Run()
        RUNS[pid] = run
    ctx = body.get('ctx') if isinstance(body.get('ctx'), dict) else None
    refs = [r for r in (body.get('refs') or []) if isinstance(r, dict) and r.get('name')]
    with lock_of(pid):
        meta = load_meta(pid)
        labels = ([ctx['label']] if ctx and ctx.get('label') else []) + \
                 ['%s · %s' % (r['name'], '仅供参考' if r.get('use') == 'ref' else '直接用原件') for r in refs]
        meta['chat'].append({'who': 'me', 'text': text, 'refs': labels, 'mode': mode, 'at': now()})
        save_meta(pid, meta)
    threading.Thread(target=run_agent, args=(pid, run, text, mode, ctx, refs), daemon=True).start()
    return {'ok': True}


def stop_chat(pid):
    r = RUNS.get(pid)
    if r and not r.done:
        r.stopped = True
        try:
            if r.kill:
                r.kill()
        except Exception:
            pass
    return {'ok': True}


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = 'GameStudio/1'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path):
        if not os.path.isfile(path):
            return self.send_json({'error': 'not found'}, 404)
        ctype = mimetypes.guess_type(path)[0] or 'application/octet-stream'
        if ctype.startswith('text/') or ctype in ('application/javascript', 'application/json'):
            ctype += '; charset=utf-8'
        size = os.path.getsize(path)
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(size))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        with open(path, 'rb') as f:
            shutil.copyfileobj(f, self.wfile)

    def under(self, root, rel):
        p = os.path.realpath(os.path.join(root, rel))
        r = os.path.realpath(root)
        if p != r and not p.startswith(r + os.sep):
            raise ValueError('bad path')
        return p

    def body_json(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 4 * 1024 * 1024:
            raise ValueError('too large')
        raw = self.rfile.read(n) if n else b'{}'
        return json.loads(raw.decode('utf-8') or '{}')

    def trusted(self):
        """只接受工作室自己的页面发来的修改请求。"""
        if self.headers.get('X-Studio') != '1':
            return False
        origin = self.headers.get('Origin')
        if origin:
            host = urllib.parse.urlparse(origin).netloc
            if host != self.headers.get('Host'):
                return False
        return True

    def do_GET(self):
        try:
            u = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(u.path)
            q = urllib.parse.parse_qs(u.query)
            if path == '/api/status':
                return self.send_json(agent_status(force='force' in q))
            if path == '/api/projects':
                return self.send_json({'projects': list_projects()})
            if path == '/api/skills':                               # 整个技能库：官方的和我的
                return self.send_json({'skills': [skill_card(g) for g in guides.library(MY_SKILLS)], 'dir': MY_SKILLS,
                                       'mode': GUIDES if isinstance(GUIDES, str) else 'some'})
            m = re.match(r'^/api/skills/(.+)$', path)
            if m:
                g, text = guides.read(m.group(1), guides.library(MY_SKILLS))
                return self.send_json(dict(skill_card(g), text=text))
            m = re.match(r'^/api/project/([^/]+)$', path)
            if m:
                return self.send_json(self.project(m.group(1)))
            m = re.match(r'^/api/project/([^/]+)/events$', path)
            if m:
                return self.sse(m.group(1), int((q.get('from') or ['0'])[0]))
            m = re.match(r'^/p/([^/]+)/plays/(.+)$', path)
            if m:
                return self.send_file(self.under(P(m.group(1), '.studio', 'plays'), m.group(2)))
            m = re.match(r'^/p/([^/]+)/(game|work|素材)/(.*)$', path)
            if m:
                root = P(m.group(1), '.studio', 'work') if m.group(2) == 'work' else P(m.group(1), m.group(2))
                if m.group(3) == 'studio-sdk.js':
                    return self.send_file(SDK)                    # 在工作室里玩时，总是用工作室现在这一版的桥
                return self.send_file(self.under(root, m.group(3) or 'index.html'))
            if path == '/':
                path = '/index.html'
            return self.send_file(self.under(WEB, path.lstrip('/')))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send_json({'error': str(e)}, 400)
            except Exception:
                pass

    def project(self, pid):
        meta = load_meta(pid)
        r = RUNS.get(pid)
        meta['running'] = bool(r and not r.done)
        return meta

    def sse(self, pid, start):
        run = RUNS.get(pid)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        if not run:
            self.wfile.write(b'data: {"t":"done","ok":true}\n\n')
            return
        i = start
        while True:
            with run.cond:
                if i >= len(run.events) and not run.done:
                    run.cond.wait(15)
                batch, done = run.events[i:], run.done
            for ev in batch:
                self.wfile.write(('data: ' + json.dumps(ev, ensure_ascii=False) + '\n\n').encode('utf-8'))
            if not batch:
                self.wfile.write(b': ping\n\n')
            self.wfile.flush()
            i += len(batch)
            if done and i >= len(run.events):
                break

    def do_POST(self):
        try:
            if not self.trusted():
                return self.send_json({'error': 'forbidden'}, 403)
            u = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(u.path)
            q = urllib.parse.parse_qs(u.query)
            if path == '/api/projects':
                b = self.body_json()
                if b.get('from'):
                    return self.send_json(import_project(b['from'], str(b.get('text') or '')))
                return self.send_json(create_project(str(b.get('text') or '')))
            if path == '/api/skills':                               # 上传一份自己的技能
                n = int(self.headers.get('Content-Length') or 0)
                if n > guides.MAX_BYTES:
                    return self.send_json({'error': '这份技能太大了，单份不超过 200 KB'}, 413)
                return self.send_json(skill_card(guides.save_user(MY_SKILLS, (q.get('name') or ['我的技能.md'])[0], self.rfile.read(n))))
            m = re.match(r'^/api/skills/(.+)/(toggle|delete)$', path)
            if m:
                if m.group(2) == 'delete':
                    guides.delete_user(MY_SKILLS, m.group(1))
                else:
                    os.makedirs(PROJECTS, exist_ok=True)
                    guides.set_on(MY_SKILLS, m.group(1), bool(self.body_json().get('on')))
                return self.send_json({'skills': [skill_card(g) for g in guides.library(MY_SKILLS)]})
            m = re.match(r'^/api/project/([^/]+)/([a-z-]+)$', path)
            if not m:
                return self.send_json({'error': 'not found'}, 404)
            pid, act = m.group(1), m.group(2)
            safe_pid(pid)
            if act == 'assets':
                n = int(self.headers.get('Content-Length') or 0)
                if n > MAX_UPLOAD:
                    return self.send_json({'error': '文件太大，单个素材不超过 80 MB'}, 413)
                data = self.rfile.read(n)
                return self.send_json(do_asset(pid, (q.get('name') or ['素材'])[0], (q.get('use') or ['direct'])[0], data))
            body = self.body_json()
            if act == 'chat':
                return self.send_json(start_chat(pid, body))
            if act == 'stop':
                return self.send_json(stop_chat(pid))
            r = RUNS.get(pid)
            if r and not r.done and act in ('adopt', 'drop', 'undo', 'restore'):
                return self.send_json({'error': 'AI 还在做，等它停下再操作'}, 409)
            if act == 'adopt':
                return self.send_json(do_adopt(pid))
            if act == 'drop':
                return self.send_json(do_drop(pid))
            if act == 'undo':
                return self.send_json(do_undo(pid))
            if act == 'restore':
                return self.send_json(do_restore(pid, int(body.get('n') or 0)))
            if act == 'hand':
                return self.send_json(do_hand(pid, body))
            if act == 'state':
                return self.send_json(do_state(pid, body))
            if act == 'asset-use':
                return self.send_json(do_asset_use(pid, str(body.get('name') or ''), str(body.get('use') or '')))
            return self.send_json({'error': 'not found'}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send_json({'error': str(e)}, 400)
            except Exception:
                pass


def main():
    os.makedirs(PROJECTS, exist_ok=True)
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    srv.daemon_threads = True
    st = agent_status()
    print('游戏工作室已启动： http://127.0.0.1:%d' % PORT)
    print('工程存放在： ' + PROJECTS)
    print('模型接法： %s%s' % (st.get('provider'), '' if st.get('ready') else '（还不能用：%s）' % st.get('detail')))
    if not st.get('ready'):
        if st.get('help'):
            print(st['help'])
        if st.get('command'):
            print('  ' + st['command'])
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
