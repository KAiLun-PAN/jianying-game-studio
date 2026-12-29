# -*- coding: utf-8 -*-
"""自己接一个模型的模板。

在 config.json 里写：
    { "provider": "custom", "module": "examples/my_agent.py" }

要做的事只有两件：status() 说自己能不能用，run() 把这一轮做完。
读写文件请用 FileTools，它把所有路径关在试改副本里。接口的完整说明在 agents/base.py 的开头。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.base import Agent, FileTools, step_label  # noqa: E402


class MyAgent(Agent):
    name = 'my-agent'

    def status(self, force=False):
        # 在这里检查密钥、网络、登录状态。ready 为 False 时，detail 和 help 会显示在工作室首页。
        return {'ready': True, 'detail': '我的模型', 'help': ''}

    def run(self, job, emit, ctl):
        t0 = time.time()
        files = FileTools(job['cwd'], readonly=job['mode'] == 'talk')

        # 1. 读工程。job['prompt'] 是作者的话，job['skill'] 是给模型的工作说明。
        emit({'t': 'step', 'label': step_label('read', 'game.js')})
        source = files.read_file('game.js')

        # 2. 在这里调用你的模型。把 job['skill'] 当系统提示，job['prompt'] 和 source 当输入。
        #    模型要改文件时，调用 files.write_file(path, content) 或 files.edit_file(path, old, new)。
        #    ctl.stopped 变成 True 时尽快停下。
        reply = '这是模板，还没有接模型。现在的 game.js 有 %d 个字符。' % len(source)

        # 3. 把回复流式送回界面，再返回全文。改了文件的话，全文最后要带 studio 代码块（格式见 agents/skill.md）。
        emit({'t': 'newtext'})
        emit({'t': 'delta', 'text': reply})
        return {'text': reply, 'session': None, 'error': None, 'login': False, 'model': 'my-model', 'ms': int((time.time() - t0) * 1000)}


def make(cfg):
    return MyAgent(cfg)
