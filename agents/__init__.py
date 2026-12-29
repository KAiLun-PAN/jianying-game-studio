# -*- coding: utf-8 -*-
"""代理的登记处。config.json 里的 provider 决定用哪一个：

    claude-code   命令行版的 Claude Code（默认）
    openai        任意兼容 OpenAI Chat Completions 格式的接口
    custom        你自己写的模块：config 里再给一个 "module": "路径/我的代理.py"，
                  模块里要有 make(cfg)，返回一个实现了 status() 和 run(job, emit, ctl) 的对象。
                  接口说明在 base.py 的开头。
    fake          测试用的假代理，不调用任何模型
"""
import importlib.util
import os


def make(cfg):
    provider = (cfg or {}).get('provider') or 'claude-code'
    if provider == 'claude-code':
        from . import claude_code as mod
    elif provider in ('openai', 'chat', 'api'):
        from . import chat_api as mod
    elif provider == 'fake':
        from . import fake as mod
    elif provider == 'custom':
        path = os.path.expanduser(str(cfg.get('module') or ''))
        if not os.path.isabs(path):                                  # 相对路径从工作室的目录算起
            path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path)
        if not os.path.isfile(path):
            raise RuntimeError('config.json 里 provider 是 custom，但 module 指向的文件不存在：' + path)
        spec = importlib.util.spec_from_file_location('studio_custom_agent', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    else:
        raise RuntimeError('不认识的 provider：%s。可选 claude-code、openai、custom。' % provider)
    agent = mod.make(cfg)
    agent.provider = provider
    return agent
