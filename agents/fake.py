# -*- coding: utf-8 -*-
"""测试用的假代理。不调用任何模型。

它只会几种固定的改法，用来在没有模型的时候验证工作室本身：工程、试改副本、版本、界面。
在 config.json 里写 "provider": "fake" 才会用到它。它的产出不代表真实模型的水平。
"""
import json
import os
import re
import shutil
import time

from .base import Agent, step_label

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'sample')


def block(d):
    return '\n\n```studio\n' + json.dumps(d, ensure_ascii=False, indent=1) + '\n```'


class Fake(Agent):
    name = 'fake'

    def status(self, force=False):
        return {'ready': True, 'detail': '测试代理，不调用模型', 'help': ''}

    def say(self, emit, ctl, text):
        emit({'t': 'newtext'})
        for i in range(0, len(text), 6):
            if ctl.stopped:
                return
            emit({'t': 'delta', 'text': text[i:i + 6]})
            time.sleep(0.02)

    def step(self, emit, tool, path):
        emit({'t': 'step', 'label': step_label(tool, path)})
        time.sleep(0.25)

    def run(self, job, emit, ctl):
        t0 = time.time()
        cwd, prompt = job['cwd'], job['prompt']
        m = re.search(u'【作者说】(.*)', prompt)
        said = m.group(1) if m else prompt
        game = os.path.join(cwd, 'game.js')
        with open(game, encoding='utf-8') as f:
            src = f.read()
        empty = len(src) < 80
        text = ''
        if job['mode'] == 'talk':
            self.step(emit, 'read', 'game.js')
            text = u'有两种办法。\n放慢月亮：同一位置的得分不变，只是给新手更多预判时间。\n放宽判定：速度不变，但同一位置的得分会变高。\n你想保留原来的分数的话，我建议第一种。'
        elif empty:
            self.step(emit, 'read', 'GAME.md')
            self.step(emit, 'write', 'game.js')
            shutil.copy2(os.path.join(SAMPLE, 'game.js'), game)
            self.step(emit, 'write', 'GAME.md')
            with open(os.path.join(cwd, 'GAME.md'), 'w', encoding='utf-8') as f:
                f.write(u'# 月亮入镜\n\n玩家等月亮经过取景圈，按下快门。离圆心越近分越高，再点一下重拍。\n\n- game.js：全部玩法\n')
            text = u'第一局可以玩了。月亮左右来回，经过取景圈时按快门，离圆心越近分越高，再点一下重拍。\n画幅我直接用了竖屏。正式的音效和结算动画还没做，等你觉得玩法对了再补。' + block({
                'name': u'月亮入镜', 'title': u'第一局：等月亮入镜',
                'changed': [u'月亮横移经过取景圈，按快门出分', u'再点一下重拍，不设时间限制'],
                'kept': [], 'tune': ['span'], 'ask': None})
        elif re.search(u'难|慢|容易|新手', said):
            self.step(emit, 'read', 'game.js')
            self.step(emit, 'edit', 'game.js')
            src = src.replace('value: 1400', 'value: 2200')
            with open(game, 'w', encoding='utf-8') as f:
                f.write(src)
            text = u'我把月亮放慢了，计分没有动。同一个位置按下去还是原来的分数，只是经过取景圈的时间变长了。' + block({
                'title': u'放慢月亮，计分不动', 'changed': [u'月亮单程时长 1.4 秒 → 2.2 秒'],
                'effect': [u'90 分的时间窗 ±78 毫秒 → ±123 毫秒'], 'linked': [],
                'kept': [u'计分公式：同一位置还是原来的分数', u'摆幅、取景圈和全部文案'],
                'keep': [u'同一位置的得分不变'], 'tune': ['span'], 'ask': None})
        elif re.search(u'尺|时间窗|窗口', said):
            self.step(emit, 'read', 'game.js')
            self.step(emit, 'write', 'tools/ruler.html')
            os.makedirs(os.path.join(cwd, 'tools'), exist_ok=True)
            shutil.copy2(os.path.join(SAMPLE, 'tools', 'ruler.html'), os.path.join(cwd, 'tools', 'ruler.html'))
            text = u'做了一把只属于这款游戏的时机尺。它画出差多少毫秒能拿多少分，标出 90 分的时间窗，还有你最近几次按下的时机。' + block({
                'title': u'加了一把时机尺', 'changed': [u'新增一个只读的小工具，不改游戏本身'], 'kept': [u'玩法、速度和计分'],
                'tools': [{'id': 'ruler', 'name': u'时机尺', 'file': 'tools/ruler.html', 'height': 120}], 'ask': None})
        elif re.search(u'修好|请修', said):
            self.step(emit, 'read', 'game.js')
            self.step(emit, 'edit', 'game.js')
            with open(game, 'w', encoding='utf-8') as f:
                f.write(src.replace("notDefinedYet + ", ""))
            text = u'找到了，是提示文案那一行引用了不存在的东西，已经改回来。' + block({'title': u'修好运行错误', 'changed': [u'去掉了那处多余的引用'], 'kept': [u'其余全部'], 'ask': None})
        elif re.search(u'弄坏', said):
            self.step(emit, 'edit', 'game.js')
            with open(game, 'w', encoding='utf-8') as f:
                f.write(src.replace("const cap = S.aim", "const cap = notDefinedYet + S.aim", 1))
            text = u'改好了。' + block({'title': u'故意弄坏一处', 'changed': [u'提示文案那一行引用了不存在的东西'], 'kept': [], 'ask': None})
        elif re.search(u'手册|技能', said):
            from . import guides
            from play import tool
            if not job.get('guides'):
                text = u'这次没有给我技能。'
            else:
                pick = [g for g in job['guides'] if g['title'] in said] or job['guides'][:1]
                g, body = guides.read(pick[0]['name'], job['guides'])
                emit({'t': 'step', 'label': step_label('skill', g['title'])})
                tool.note_guide(job.get('tools') or {}, g)
                text = u'我读了技能「%s」，一共 %d 个字。' % (g['title'], len(body))
        elif re.search(u'玩一遍|试玩|自己玩', said):
            if not (job.get('tools') or {}).get('play'):
                text = u'这台电脑上没有找到能用的浏览器，我没法自己打开游戏玩。'
            else:
                from play import tool
                emit({'t': 'step', 'label': step_label('play')})
                r = tool.run_tool(job['tools'], {'steps': 'look; wait 700; tap #shutter; look; wait 300; tap #shutter; state; checks'})
                ev = [ln.split(u'事件 shot：')[1].split(u'；')[0] for ln in r['text'].split('\n') if u'事件 shot：' in ln]
                text = u'我自己打开游戏玩了一遍：' + (ev[0] if ev else u'没有打出成绩') + u'。再点一下能回到取景，规则检查也都过了。' if r['ok'] else u'我想自己玩一遍，但没有玩成：' + r['text'][:200]
        elif re.search(u'标题|名字', said):
            self.step(emit, 'edit', 'game.js')
            with open(game, 'w', encoding='utf-8') as f:
                f.write(src.replace(u"const TITLE = '月亮入镜';", u"const TITLE = '等月亮';"))
            text = u'标题改成了「等月亮」，别的没动。' + block({'title': u'改标题', 'changed': [u'标题 月亮入镜 → 等月亮'], 'kept': [u'副标题和其他文案'], 'ask': None})
        else:
            text = u'这是测试代理，只会几种固定的改法：太难了、给我一把尺子、改标题、弄坏、修好。接上真实模型以后，这里会按你的话去改。'
        self.say(emit, ctl, text.split('\n\n```studio')[0])
        return {'text': text, 'session': 'fake', 'error': None, 'login': False, 'model': 'fake', 'ms': int((time.time() - t0) * 1000)}


def make(cfg):
    return Fake(cfg)
