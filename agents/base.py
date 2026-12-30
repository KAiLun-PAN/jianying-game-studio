# -*- coding: utf-8 -*-
"""代理的公共部分。

工作室不关心模型是谁，只认这一个接口：

    class Agent:
        def status(self) -> dict            # {'ready': bool, 'detail': str, 'help': str}
        def run(self, job, emit, ctl) -> dict

job 是这一轮要做的事：
    prompt   作者的话，连同指着的对象、素材、要保留的东西，已经拼好
    mode     'do' 动手改，'talk' 只聊思路（不许改文件）
    cwd      试改副本的目录，代理只能在这里读写
    skill    给模型的工作说明（agents/skill.md 的全文）
    session  上一轮返回的 session，原样交回来；第一轮是 None
    state    这款游戏的 .studio 目录，代理可以在里面存自己的对话历史

emit(event) 把过程送回界面：
    {'t': 'newtext'}                 模型开始说一段新的话
    {'t': 'delta', 'text': '...'}    这段话的增量
    {'t': 'step', 'label': '改游戏'}  做了一步

ctl.stopped 为真时尽快停下；ctl.kill 可以设成一个函数，作者点「停止」时会被调用。

run 返回：
    {'text': 最终回复全文, 'session': 任意可存成 JSON 的东西, 'error': None 或出错原因,
     'login': 是否因为没登录, 'model': 用的模型名, 'ms': 耗时毫秒}
"""
import json
import os

IMAGE = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
MEDIA = IMAGE + ('.mp4', '.mov', '.webm', '.mp3', '.wav', '.m4a', '.ogg')


class Agent(object):
    name = 'base'

    def __init__(self, cfg):
        self.cfg = cfg or {}

    def status(self):
        return {'ready': True, 'detail': '', 'help': ''}

    def run(self, job, emit, ctl):
        raise NotImplementedError


def step_label(tool, path=''):
    """把一次工具调用说成作者听得懂的一步。"""
    path = str(path or '')
    base = os.path.basename(path)
    if tool == 'read':
        if '.ref' in path:
            return '看参考素材 ' + base
        if path.startswith('assets') or '/assets/' in path:
            return '看素材 ' + base
        if base == 'GAME.md':
            return '读游戏说明'
        return '看了一遍现在的游戏'
    if tool in ('write', 'edit'):
        if base == 'GAME.md':
            return '更新游戏说明'
        if path.startswith('tools') or '/tools/' in path:
            return '做这款游戏专用的小工具'
        return '写游戏' if tool == 'write' else '改游戏'
    if tool == 'find':
        return '在工程里找相关的地方'
    if tool == 'play':
        return '自己打开游戏玩了一遍'
    if tool == 'skill':
        return '读了技能' + (('「%s」' % path) if path else '')
    return str(tool)


class FileTools(object):
    """给接 API 的代理用的文件工具。所有路径都关在试改副本里。"""

    def __init__(self, root, readonly=False):
        self.root = os.path.realpath(root)
        self.readonly = readonly

    def _path(self, rel, write=False):
        rel = str(rel or '').strip().lstrip('/')
        if not rel or '\x00' in rel:
            raise ValueError('路径是空的')
        p = os.path.realpath(os.path.join(self.root, rel))
        if p != self.root and not p.startswith(self.root + os.sep):
            raise ValueError('不能访问工程以外的文件：' + rel)
        parts = os.path.relpath(p, self.root).split(os.sep)
        if write:
            if any(x.startswith('.') for x in parts):
                raise ValueError('以点开头的文件不属于游戏，不能写：' + rel)
            if parts == ['studio-sdk.js']:
                raise ValueError('studio-sdk.js 是工作室的桥，不能改')
            if parts[0] == 'assets':
                raise ValueError('assets/ 里是作者的原件，不能改写')
        elif any(x.startswith('.') and x != '.ref' for x in parts):
            raise ValueError('不能读：' + rel)
        return p

    def list_files(self):
        out = []
        for base, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') or d == '.ref')
            for fn in sorted(files):
                if fn.startswith('.'):
                    continue
                p = os.path.join(base, fn)
                out.append('%s  (%d 字节)' % (os.path.relpath(p, self.root), os.path.getsize(p)))
        return '\n'.join(out) or '（工程是空的）'

    def read_file(self, path):
        p = self._path(path)
        if not os.path.isfile(p):
            raise ValueError('没有这个文件：' + str(path))
        if p.lower().endswith(MEDIA):
            return '这是素材文件（%d 字节），看不了内容，按文件名使用。' % os.path.getsize(p)
        if os.path.getsize(p) > 400 * 1024:
            raise ValueError('文件太大，读不了')
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()

    def write_file(self, path, content):
        if self.readonly:
            raise ValueError('现在是聊思路，不能改文件')
        p = self._path(path, write=True)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(str(content))
        return '已写入 %s，%d 个字符' % (path, len(str(content)))

    def edit_file(self, path, old, new):
        if self.readonly:
            raise ValueError('现在是聊思路，不能改文件')
        p = self._path(path, write=True)
        if not os.path.isfile(p):
            raise ValueError('没有这个文件：' + str(path))
        with open(p, encoding='utf-8') as f:
            text = f.read()
        n = text.count(str(old))
        if n == 0:
            raise ValueError('没有找到要替换的那段文字。先 read_file 看一下现在的内容，照原样抄。')
        if n > 1:
            raise ValueError('要替换的那段文字出现了 %d 次，多带一点上下文，让它只出现一次。' % n)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text.replace(str(old), str(new), 1))
        return '已修改 ' + str(path)

    def image(self, path):
        """返回 (mime, 原始字节)，给支持看图的模型用。"""
        p = self._path(path)
        ext = os.path.splitext(p)[1].lower()
        if ext not in IMAGE or not os.path.isfile(p):
            raise ValueError('不是能看的图片：' + str(path))
        if os.path.getsize(p) > 5 * 1024 * 1024:
            raise ValueError('图片超过 5 MB，看不了')
        mime = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp', '.gif': 'image/gif'}[ext]
        with open(p, 'rb') as f:
            return mime, f.read()


def load_history(state_dir, limit=24):
    p = os.path.join(state_dir, 'history.json')
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)[-limit:]
    except Exception:
        return []


def save_history(state_dir, history, limit=24):
    p = os.path.join(state_dir, 'history.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(history[-limit:], f, ensure_ascii=False, indent=1)
