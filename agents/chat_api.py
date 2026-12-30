# -*- coding: utf-8 -*-
"""用任意兼容 OpenAI Chat Completions 格式的接口当代理。

很多模型服务都提供这种格式的接口，换一个环境只要改 config.json：

    {
      "provider": "openai",
      "base_url": "https://你的服务地址/v1",     接口地址，写到 /chat/completions 之前
      "model": "模型名",
      "api_key": "由你自己填",                    也可以不写在文件里，改用环境变量 STUDIO_API_KEY
      "vision": false,                           模型能看图就设 true，作者的参考图才会给它看
      "headers": {},                             网关需要的额外请求头
      "extra_body": {}                           要一并发给接口的其他参数
    }

这里没有现成的读写文件能力，所以工作室自己给模型四个工具，并自己跑「模型要工具、执行、把结果还给它」这个循环。
所有文件操作都关在试改副本里。只用标准库，没有第三方依赖。
"""
import base64
import json
import os
import time
import urllib.error
import urllib.request

from .base import Agent, FileTools, load_history, save_history, step_label

ADDENDUM = u"""

## 你手里的工具

你通过工具读写当前工程，路径都相对于工程根目录：

- `list_files`：列出工程里的文件
- `read_file`：读一个文本文件
- `write_file`：新建或整体覆盖一个文件
- `edit_file`：把文件里恰好出现一次的一段文字换成另一段。改动小的时候用它，不要整文件重写
%s
开始前先 `list_files`，再读 `GAME.md` 和 `game.js`。对话历史里只留了你和作者说过的话，文件内容以现在读到的为准。
做完以后直接给出最终回复，不要再调用工具。
"""

VISION_ON = u'- `view_image`：看一张图片素材（`.ref/` 或 `assets/` 里的）\n'
PLAY_ON = u'- `play_game`：真的把游戏打开来玩一遍，交回每一步的状态、事件和报错%s。写完、改完都要用它自己验一遍\n'
GUIDE_ON = u'- `read_skill`：读一份技能的全文，目录在上面的「技能库」里\n'
VISION_OFF = u'\n图片和视频素材你看不到内容，只能按文件名使用。作者没说清画面时，问他一句。\n'


def fn(name, desc, props, required):
    return {'type': 'function', 'function': {'name': name, 'description': desc,
            'parameters': {'type': 'object', 'properties': props, 'required': required, 'additionalProperties': False}}}


S = {'type': 'string'}
TOOLS = {
    'list_files': fn('list_files', u'列出工程里的全部文件和大小', {}, []),
    'read_file': fn('read_file', u'读一个文本文件的全部内容', {'path': S}, ['path']),
    'write_file': fn('write_file', u'新建或整体覆盖一个文件', {'path': S, 'content': S}, ['path', 'content']),
    'edit_file': fn('edit_file', u'把文件里恰好出现一次的 old 换成 new', {'path': S, 'old': S, 'new': S}, ['path', 'old', 'new']),
    'view_image': fn('view_image', u'看一张图片素材', {'path': S}, ['path']),
}


def play_def():
    from play import tool
    return fn(tool.NAME, tool.DESC, tool.SCHEMA['properties'], tool.SCHEMA['required'])


def guide_def():
    from . import guides
    return fn(guides.NAME, guides.DESC, guides.SCHEMA['properties'], guides.SCHEMA['required'])


class ChatAPI(Agent):
    name = 'openai'

    def key(self):
        return str(self.cfg.get('api_key') or os.environ.get(self.cfg.get('api_key_env') or 'STUDIO_API_KEY') or '')

    def status(self, force=False):
        miss = []
        if not self.cfg.get('base_url'):
            miss.append('base_url（接口地址）')
        if not self.cfg.get('model'):
            miss.append('model（模型名）')
        if not self.key():
            miss.append('api_key（密钥）')
        if miss:
            return {'ready': False, 'detail': '还缺：' + '、'.join(miss),
                    'help': '把 config.example.json 复制成 config.json，填好这几项，然后重新启动工作室。密钥也可以不写进文件，改用环境变量 STUDIO_API_KEY。'}
        return {'ready': True, 'detail': '%s · %s' % (self.cfg['model'], self.cfg['base_url']), 'help': ''}

    def call(self, messages, tools, emit, ctl):
        """发一次请求。返回 (文字, 工具调用列表, 出错原因)。"""
        cfg = self.cfg
        stream = cfg.get('stream', True) is not False
        body = {'model': cfg['model'], 'messages': messages, 'stream': stream}
        if tools:
            body['tools'] = tools
        body.update(cfg.get('extra_body') or {})
        headers = {'Content-Type': 'application/json',
                   cfg.get('auth_header') or 'Authorization': (cfg.get('auth_prefix', 'Bearer ') or '') + self.key()}
        headers.update(cfg.get('headers') or {})
        url = str(cfg['base_url']).rstrip('/') + (cfg.get('path') or '/chat/completions')
        req = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'), headers=headers, method='POST')
        try:
            resp = urllib.request.urlopen(req, timeout=float(cfg.get('timeout') or 180))
        except urllib.error.HTTPError as e:
            detail = e.read()[:500].decode('utf-8', 'replace')
            return '', [], '接口返回 %d：%s' % (e.code, detail)
        except Exception as e:
            return '', [], '连不上接口：%s' % e
        ctl.kill = resp.close
        text, calls = '', {}
        try:
            if not stream:
                d = json.loads(resp.read().decode('utf-8', 'replace'))
                if d.get('error'):
                    return '', [], '接口报错：%s' % json.dumps(d['error'], ensure_ascii=False)[:400]
                msg = ((d.get('choices') or [{}])[0].get('message')) or {}
                text = msg.get('content') or ''
                if text:
                    emit({'t': 'delta', 'text': text})
                for i, tc in enumerate(msg.get('tool_calls') or []):
                    f = tc.get('function') or {}
                    calls[i] = {'id': tc.get('id') or 'call_%d' % i, 'name': f.get('name') or '', 'args': f.get('arguments') or ''}
            else:
                for raw in resp:
                    if ctl.stopped:
                        break
                    line = raw.decode('utf-8', 'replace').strip()
                    if not line.startswith('data:'):
                        continue
                    data = line[5:].strip()
                    if data == '[DONE]':
                        break
                    try:
                        d = json.loads(data)
                    except Exception:
                        continue
                    if d.get('error'):
                        return '', [], '接口报错：%s' % json.dumps(d['error'], ensure_ascii=False)[:400]
                    delta = ((d.get('choices') or [{}])[0].get('delta')) or {}
                    c = delta.get('content')
                    if isinstance(c, str) and c:
                        text += c
                        emit({'t': 'delta', 'text': c})
                    for tc in delta.get('tool_calls') or []:
                        slot = calls.setdefault(tc.get('index') or 0, {'id': '', 'name': '', 'args': ''})
                        if tc.get('id'):
                            slot['id'] = tc['id']
                        f = tc.get('function') or {}
                        if f.get('name'):
                            slot['name'] = f['name']
                        if f.get('arguments'):
                            slot['args'] += f['arguments']
        except Exception as e:
            if not ctl.stopped:
                return text, [], '接口中断了：%s' % e
        finally:
            try:
                resp.close()
            except Exception:
                pass
        out = []
        for i in sorted(calls):
            c = calls[i]
            c['id'] = c['id'] or 'call_%d' % i
            out.append(c)
        return text, out, None

    def use_tool(self, ft, call, emit, images, job=None):
        try:
            a = json.loads(call['args'] or '{}')
        except Exception:
            return '参数不是合法的 JSON，请重新调用。'
        name, path = call['name'], str(a.get('path') or '')
        try:
            if name == 'list_files':
                emit({'t': 'step', 'label': step_label('find')})
                return ft.list_files()
            if name == 'read_file':
                emit({'t': 'step', 'label': step_label('read', path)})
                return ft.read_file(path)
            if name == 'write_file':
                emit({'t': 'step', 'label': step_label('write', path)})
                return ft.write_file(path, a.get('content', ''))
            if name == 'edit_file':
                emit({'t': 'step', 'label': step_label('edit', path)})
                return ft.edit_file(path, a.get('old', ''), a.get('new', ''))
            if name == 'view_image' and self.cfg.get('vision'):
                emit({'t': 'step', 'label': step_label('read', path)})
                mime, raw = ft.image(path)
                images.append({'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mime, base64.b64encode(raw).decode('ascii'))}})
                return '图片在下一条消息里。'
            if name == 'read_skill' and job and job.get('guides'):
                from . import guides
                from play import tool
                g, text = guides.read(a.get('name'), job['guides'])
                emit({'t': 'step', 'label': step_label('skill', g['title'])})
                tool.note_guide(job.get('tools') or {}, g)
                return text
            if name == 'play_game' and job and (job.get('tools') or {}).get('play'):
                from play import tool
                emit({'t': 'step', 'label': step_label('play')})
                r = tool.run_tool(job['tools'], a)
                if self.cfg.get('vision'):
                    for p in r['images']:
                        with open(p, 'rb') as f:
                            images.append({'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')}})
                return r['text'] + (u'\n截图在下一条消息里，顺序和上面一致。' if self.cfg.get('vision') and r['images'] else '')
            return '没有这个工具：' + name
        except ValueError as e:
            return '没有成功：%s' % e
        except Exception as e:
            return '出错了：%s' % e

    def run(self, job, emit, ctl):
        t0 = time.time()
        res = {'text': '', 'session': None, 'error': None, 'login': False, 'model': str(self.cfg.get('model') or ''), 'ms': 0}
        st = self.status()
        if not st['ready']:
            res['error'], res['login'] = st['detail'], True
            return res
        talk = job['mode'] == 'talk'
        ft = FileTools(job['cwd'], readonly=talk)
        names = ['list_files', 'read_file'] + ([] if talk else ['write_file', 'edit_file']) + (['view_image'] if self.cfg.get('vision') else [])
        defs = [TOOLS[n] for n in names]
        can_play = bool((job.get('tools') or {}).get('play'))
        if can_play:
            defs.append(play_def())
        if job.get('guides'):
            defs.append(guide_def())
        history = load_history(job['state'])
        vision = bool(self.cfg.get('vision'))
        extra = (VISION_ON if vision else '') + (PLAY_ON % (u'和截图' if vision else u'（截图你看不到，按状态、事件和报错判断）') if can_play else '') + (GUIDE_ON if job.get('guides') else '') + ('' if vision else VISION_OFF)
        system = job['skill'] + ADDENDUM % extra
        messages = [{'role': 'system', 'content': system}] + history + [{'role': 'user', 'content': job['prompt']}]
        final, done = '', False
        deadline = t0 + (job.get('limit') or 900)
        for turn in range(int(self.cfg.get('max_turns') or 40)):
            if ctl.stopped:
                break
            if time.time() > deadline:
                res['error'] = '做得太久了，已经停下'
                break
            emit({'t': 'newtext'})
            text, calls, err = self.call(messages, defs, emit, ctl)
            if err:
                res['error'] = err
                break
            final = text or final
            msg = {'role': 'assistant', 'content': text or ''}
            if calls:
                msg['tool_calls'] = [{'id': c['id'], 'type': 'function', 'function': {'name': c['name'], 'arguments': c['args'] or '{}'}} for c in calls]
            messages.append(msg)
            if not calls:
                final, done = text, True
                break
            images = []
            for c in calls:
                messages.append({'role': 'tool', 'tool_call_id': c['id'], 'content': self.use_tool(ft, c, emit, images, job)})
            if images:
                messages.append({'role': 'user', 'content': [{'type': 'text', 'text': '这是你要看的图片。'}] + images})
        else:
            res['error'] = '来回了太多轮还没做完，先停下'
        res['text'] = final
        res['ms'] = int((time.time() - t0) * 1000)
        if done and not ctl.stopped:
            save_history(job['state'], history + [{'role': 'user', 'content': job['prompt']}, {'role': 'assistant', 'content': final}])
        return res


def make(cfg):
    return ChatAPI(cfg)
