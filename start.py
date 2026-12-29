#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动游戏工作室：检查模型接好了没有，需要时带你登录一次，然后打开浏览器。

    python3 start.py
"""
import os
import subprocess
import sys
import threading
import time
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

if sys.version_info < (3, 8):
    print('需要 Python 3.8 或更新的版本，现在是 %s' % sys.version.split()[0])
    sys.exit(1)

import server  # noqa: E402


def main():
    st = server.agent_status(force=True)
    if not st.get('ready') and st.get('command') and sys.stdin.isatty():
        print('\n' + st.get('detail', ''))
        print('需要登录一次，之后就不用了。会打开浏览器，按提示完成即可。')
        ans = input('现在登录吗？直接回车开始，输入 n 跳过：').strip().lower()
        if ans != 'n':
            from agents import claude_code
            subprocess.call([claude_code.find_bin(server.CONFIG), 'auth', 'login'], env=claude_code.clean_env())
            st = server.agent_status(force=True)
            print('登录好了。' if st.get('ready') else '还没有登录成功，可以稍后在工作室首页再检查。')
    url = 'http://127.0.0.1:%d' % server.PORT
    threading.Thread(target=lambda: (time.sleep(0.8), webbrowser.open(url)), daemon=True).start()
    print('\n关掉这个窗口，或者按 Ctrl+C，工作室就停了。\n')
    server.main()


if __name__ == '__main__':
    main()
