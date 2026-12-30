# -*- coding: utf-8 -*-
"""试玩工具：真的把游戏打开来玩，交回画面、状态、事件和报错。

不属于任何一个模型或 Agent。三种用法：
  - 命令行：python3 play.py <游戏文件夹> "wait 500; tap 195 580; look"
  - MCP：python3 studio_mcp.py（给 Claude Code、Codex 这类 Agent 用）
  - 代码里：from play import play, summary
"""
from .cdp import PlayError, find_chrome                       # noqa: F401
from .runner import play, compare, summary, compare_summary, parse, status   # noqa: F401
