#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把游戏专属的工具作为 MCP 服务提供（走标准输入输出），给 Claude Code、Codex 这类 Agent 用。

单独用（在任何一个游戏文件夹里）：
    python3 studio_mcp.py --work <正在改的游戏文件夹> [--game <用来对比的另一份>] [--out <放截图和报告的目录>] [--guides all|methods|core|none]

工作室自己启动它时用 --ctx 传一个 JSON 文件，里面是同样的几项。
它提供两个工具：
  play_game    真的把游戏打开来玩（说明见 play/tool.py）。本机没有浏览器时不提供
  read_skill   读技能库里的一份技能（说明见 agents/guides.py）
"""
import argparse
import base64
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from play import tool, status as play_status   # noqa: E402
from agents import guides                      # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ctx')
    ap.add_argument('--work')
    ap.add_argument('--game')
    ap.add_argument('--out')
    ap.add_argument('--chrome')
    ap.add_argument('--guides', default='all')
    a = ap.parse_args()
    if a.ctx:
        with open(a.ctx, encoding='utf-8') as f:
            ctx = json.load(f)
    else:
        work = os.path.abspath(a.work or os.getcwd())
        ctx = {'work': work, 'game': os.path.abspath(a.game) if a.game else None,
               'out': os.path.abspath(a.out) if a.out else os.path.join(work, 'play-out'), 'over': None, 'chrome': a.chrome,
               'guides': a.guides, 'play': play_status(a.chrome)['ready']}
    idx = ctx['skills'] if isinstance(ctx.get('skills'), list) else guides.index(ctx.get('guides', 'all'))
    can_play = ctx.get('play', True)
    out = sys.stdout.buffer

    def send(obj):
        out.write(json.dumps(obj, ensure_ascii=False).encode('utf-8') + b'\n')
        out.flush()

    for raw in sys.stdin.buffer:
        raw = raw.strip()
        if not raw:
            continue
        try:
            m = json.loads(raw.decode('utf-8'))
        except ValueError:
            send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}})
            continue
        mid, method, params = m.get('id'), m.get('method'), m.get('params') or {}
        if mid is None:                                   # 通知不用回
            continue
        if method == 'initialize':
            res = {'protocolVersion': params.get('protocolVersion') or '2025-06-18', 'capabilities': {'tools': {}},
                   'serverInfo': {'name': 'studio-play', 'version': '1'}}
        elif method == 'ping':
            res = {}
        elif method == 'tools/list':
            res = {'tools': ([{'name': tool.NAME, 'description': tool.DESC, 'inputSchema': tool.SCHEMA}] if can_play else []) +
                            ([{'name': guides.NAME, 'description': guides.DESC, 'inputSchema': guides.SCHEMA}] if idx else [])}
        elif method == 'tools/call' and params.get('name') == guides.NAME and idx:
            try:
                g, text = guides.read((params.get('arguments') or {}).get('name'), idx)
                tool.note_guide(ctx, g)
                res = {'content': [{'type': 'text', 'text': text}], 'isError': False}
            except ValueError as e:
                res = {'content': [{'type': 'text', 'text': str(e)}], 'isError': True}
        elif method == 'tools/call':
            if params.get('name') != tool.NAME or not can_play:
                send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32602, 'message': 'Unknown tool'}})
                continue
            try:
                r = tool.run_tool(ctx, params.get('arguments') or {})
                content = [{'type': 'text', 'text': r['text']}]
                for p in r['images']:
                    with open(p, 'rb') as f:
                        content.append({'type': 'image', 'data': base64.b64encode(f.read()).decode('ascii'), 'mimeType': 'image/png'})
                res = {'content': content, 'isError': not r['ok']}
            except Exception as e:
                res = {'content': [{'type': 'text', 'text': u'试玩工具出了问题：%s: %s' % (type(e).__name__, e)}], 'isError': True}
        else:
            send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'Method not found'}})
            continue
        send({'jsonrpc': '2.0', 'id': mid, 'result': res})


if __name__ == '__main__':
    main()
