# -*- coding: utf-8 -*-
"""找到本机的 Chrome（或 Edge、Chromium），不开窗口地启动它，用 DevTools 协议驱动。

只用标准库：自己说 WebSocket，不需要装任何驱动。
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request


class PlayError(Exception):
    """试玩做不下去时抛出，消息是给作者和模型看的人话。"""


def find_chrome(hint=None):
    cands = [hint, os.environ.get('STUDIO_CHROME')]
    if sys.platform == 'darwin':
        for name in ('Google Chrome', 'Chromium', 'Microsoft Edge', 'Brave Browser', 'Google Chrome Canary'):
            for base in ('/Applications', os.path.expanduser('~/Applications')):
                cands.append('%s/%s.app/Contents/MacOS/%s' % (base, name, name))
    elif os.name == 'nt':
        for env in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            b = os.environ.get(env)
            if b:
                cands += [os.path.join(b, 'Google', 'Chrome', 'Application', 'chrome.exe'),
                          os.path.join(b, 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
                          os.path.join(b, 'Chromium', 'Application', 'chrome.exe')]
    else:
        for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge', 'chrome'):
            cands.append(shutil.which(n))
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


NO_CHROME = ('这台电脑上没有找到 Chrome、Edge 或 Chromium，AI 没法自己打开游戏试玩。'
             '装一个，或者在 config.json 里用 "chrome" 写出它的路径（也可以用环境变量 STUDIO_CHROME）。')


class WS(object):
    """够用的 WebSocket 客户端：文本帧、分片、ping。"""

    def __init__(self, url, timeout=60):
        if not url.startswith('ws://'):
            raise PlayError('只支持本机的 ws:// 地址')
        hostport, _, path = url[5:].partition('/')
        host, _, port = hostport.partition(':')
        self.s = socket.create_connection((host, int(port or 80)), timeout=timeout)
        self.buf = b''
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        # 不带 Origin：新版 Chrome 对带 Origin 的调试连接默认拒绝
        self.s.sendall(('GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, hostport, key)).encode('ascii'))
        while b'\r\n\r\n' not in self.buf:
            self._more()
        head, _, self.buf = self.buf.partition(b'\r\n\r\n')
        if b' 101' not in head.split(b'\r\n', 1)[0]:
            raise PlayError('浏览器没有接受调试连接：' + head.split(b'\r\n', 1)[0].decode('ascii', 'replace'))

    def _more(self):
        chunk = self.s.recv(1 << 16)
        if not chunk:
            raise PlayError('浏览器断开了连接')
        self.buf += chunk

    def _take(self, n):
        while len(self.buf) < n:
            self._more()
        d, self.buf = self.buf[:n], self.buf[n:]
        return d

    @staticmethod
    def _mask(data, mask):
        n = len(data)
        if not n:
            return b''
        pad = (mask * (n // 4 + 1))[:n]
        return (int.from_bytes(data, 'big') ^ int.from_bytes(pad, 'big')).to_bytes(n, 'big')

    def _frame(self, op, data):
        n, mask = len(data), os.urandom(4)
        head = bytearray([0x80 | op])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack('>H', n)
        else:
            head.append(0x80 | 127)
            head += struct.pack('>Q', n)
        self.s.sendall(bytes(head) + mask + self._mask(data, mask))

    def send(self, text):
        self._frame(1, text.encode('utf-8'))

    def recv(self):
        parts = []
        while True:
            b0, b1 = self._take(2)
            fin, op, n = b0 & 0x80, b0 & 0x0f, b1 & 0x7f
            if n == 126:
                n = struct.unpack('>H', self._take(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._take(8))[0]
            mask = self._take(4) if b1 & 0x80 else None
            data = self._take(n)
            if mask:
                data = self._mask(data, mask)
            if op == 8:
                raise PlayError('浏览器关闭了连接')
            if op == 9:
                self._frame(10, data)
                continue
            if op == 10:
                continue
            parts.append(data)
            if fin:
                return b''.join(parts).decode('utf-8')

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


class Chrome(object):
    """一个不开窗口的浏览器，里面一个页面。用完一定 close()。"""

    def __init__(self, chrome=None, size=(390, 700), show=False):
        self.exe = find_chrome(chrome)
        if not self.exe:
            raise PlayError(NO_CHROME)
        self.dir = tempfile.mkdtemp(prefix='studio-play-')
        self.ws, self.proc, self.n, self.events, self.log = None, None, 0, [], open(os.path.join(self.dir, 'chrome.log'), 'wb')
        self.on_event = None                      # 每收到一条浏览器的通知就叫它一次
        args = [self.exe, '--remote-debugging-port=0', '--user-data-dir=' + self.dir,
                '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync',
                '--disable-background-networking', '--disable-component-update', '--disable-default-apps',
                '--disable-features=Translate,MediaRouter,OptimizationHints', '--mute-audio', '--hide-scrollbars',
                '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost',     # 试玩不联网
                '--autoplay-policy=no-user-gesture-required', '--window-size=%d,%d' % (size[0], size[1]), 'about:blank']
        if not show:
            args.insert(1, '--headless=new')
        try:
            self.proc = subprocess.Popen(args, stdout=self.log, stderr=self.log, stdin=subprocess.DEVNULL)
            port = self._port()
            self.ws = WS(self._page(port))
        except Exception:
            self.close()
            raise

    def _port(self):
        f, end = os.path.join(self.dir, 'DevToolsActivePort'), time.time() + 20
        while time.time() < end:
            if os.path.exists(f):
                txt = open(f).read().split('\n')
                if txt and txt[0].strip().isdigit():
                    return int(txt[0])
            if self.proc.poll() is not None:
                break
            time.sleep(0.05)
        self.log.flush()
        tail = open(os.path.join(self.dir, 'chrome.log'), 'rb').read()[-400:].decode('utf-8', 'replace').strip()
        raise PlayError('浏览器没有启动起来。' + (('它说：' + tail) if tail else ''))

    def _page(self, port):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # 本机地址不走系统代理
        end = time.time() + 10
        while True:
            try:
                for t in json.loads(opener.open('http://127.0.0.1:%d/json/list' % port, timeout=5).read().decode('utf-8')):
                    if t.get('type') == 'page' and t.get('webSocketDebuggerUrl'):
                        return t['webSocketDebuggerUrl']
            except (OSError, ValueError):
                pass
            if time.time() > end:
                raise PlayError('浏览器启动了，但没有给出可以操作的页面')
            time.sleep(0.05)

    def call(self, method, **params):
        self.n += 1
        mine = self.n
        self.ws.send(json.dumps({'id': mine, 'method': method, 'params': params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get('id') == mine:
                if 'error' in m:
                    raise PlayError('%s 失败：%s' % (method, m['error'].get('message', '')))
                return m.get('result', {})
            if 'method' in m:
                self._got(m)

    def _got(self, m):
        self.events.append(m)
        if len(self.events) > 400:
            del self.events[:200]
        if self.on_event:
            self.on_event(m)

    def send_only(self, method, **params):
        """发一条命令，不等回音（在处理通知的时候用）。"""
        self.n += 1
        self.ws.send(json.dumps({'id': self.n, 'method': method, 'params': params}))

    def take_events(self):
        ev, self.events = self.events, []
        return ev

    def wait_event(self, name, timeout=20):
        end = time.time() + timeout
        self.ws.s.settimeout(1)
        try:
            while time.time() < end:
                for m in self.events:
                    if m.get('method') == name:
                        return m
                try:
                    m = json.loads(self.ws.recv())
                except socket.timeout:
                    continue
                if 'method' in m:
                    self._got(m)
        finally:
            self.ws.s.settimeout(60)
        return None

    def close(self):
        if self.ws:
            try:
                self.n += 1
                self.ws.send(json.dumps({'id': self.n, 'method': 'Browser.close'}))
            except Exception:
                pass
            self.ws.close()
            self.ws = None
        if self.proc:
            try:
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                    self.proc.wait(timeout=3)
                except Exception:
                    pass
            self.proc = None
        try:
            self.log.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)
