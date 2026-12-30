/* 试玩工具在游戏的任何脚本之前放进页面的一小段。
   它把「时间」换成一只可以拨的钟：requestAnimationFrame、定时器、performance.now、Date、Math.random
   都听它的。钟不拨，游戏就停在那一帧；拨多少，游戏就走多少。
   这样 AI 可以想多久都行，再在准确的那一刻按下去；同样的操作重放一遍，结果一模一样。
   不受它控制的：CSS 动画、视频、声音的时间。 */
(function () {
  'use strict';
  if (window.__play) return;
  var STEP = 1000 / 60, EPOCH = 1767225600000, SEED = __SEED__;
  var RealDate = Date, realTimeout = window.setTimeout.bind(window), realNow = performance.now.bind(performance), costs = [];
  var now = 0, seq = 1, rafs = [], timers = [], frames = 0, nextFrame = STEP, errors = [], busy = false, clicks = 0, asked = 0, hidden = false;

  window.requestAnimationFrame = function (cb) { var id = seq++; asked++; rafs.push({ id: id, cb: cb }); return id; };
  window.cancelAnimationFrame = function (id) { rafs = rafs.filter(function (r) { return r.id !== id; }); };
  window.setTimeout = function (fn, ms) { var id = seq++; timers.push({ id: id, at: now + Math.max(0, +ms || 0), fn: fn, args: [].slice.call(arguments, 2), every: 0 }); return id; };
  window.setInterval = function (fn, ms) { var id = seq++, every = Math.max(1, +ms || 0); timers.push({ id: id, at: now + every, fn: fn, args: [].slice.call(arguments, 2), every: every }); return id; };
  window.clearTimeout = window.clearInterval = function (id) { timers = timers.filter(function (t) { return t.id !== id; }); };
  performance.now = function () { return now; };
  window.Date = new Proxy(RealDate, {
    construct: function (T, a) { return a.length ? new (Function.prototype.bind.apply(T, [null].concat(a)))() : new T(EPOCH + now); },
    apply: function (T) { return new T(EPOCH + now).toString(); },
    get: function (T, k) { return k === 'now' ? function () { return EPOCH + now; } : T[k]; }
  });
  var rs = SEED >>> 0;
  Math.random = function () { rs = (rs + 0x6D2B79F5) | 0; var t = Math.imul(rs ^ (rs >>> 15), 1 | rs); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };

  /* 切到后台再回来：页面不可见时浏览器不再给画面帧，定时器照走。回来时第一帧会看到一大段时间差。 */
  try {
    Object.defineProperty(document, 'hidden', { configurable: true, get: function () { return hidden; } });
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: function () { return hidden ? 'hidden' : 'visible'; } });
  } catch (e) { /* 改不了就算了 */ }
  function setHidden(h) {
    hidden = !!h;
    document.dispatchEvent(new Event('visibilitychange'));
    window.dispatchEvent(new Event(h ? 'blur' : 'focus'));
  }

  function loc(e) { var m = /([^\/\s()]+\.js)(?:\?[^:\s]*)?:(\d+)/.exec(String(e && e.stack || '').split('\n').slice(1).join(' ')); return m ? m[1] + ' 第 ' + m[2] + ' 行' : ''; }
  function note(e, where) {
    var msg = String(e && e.message || e), key = msg + '|' + (where || '');
    for (var i = 0; i < errors.length; i++) if (errors[i].key === key) { errors[i].times++; return; }
    errors.push({ key: key, t: Math.round(now), message: msg, where: where || '', times: 1 }); if (errors.length > 30) errors.shift();
  }
  window.addEventListener('error', function (e) {
    var el = e.target;
    if (el && el !== window && (el.src || el.href)) { note('加载失败：' + String(el.src || el.href).split('/').pop().split('?')[0], '页面里的 ' + String(el.tagName || '').toLowerCase()); return; }
    note(e.error || e.message, (e.filename || '').split('/').pop().split('?')[0] + (e.lineno ? ' 第 ' + e.lineno + ' 行' : ''));
  }, true);
  window.addEventListener('unhandledrejection', function (e) { note(e.reason, loc(e.reason) || '没有接住的 Promise'); });
  window.addEventListener('click', function () { clicks++; }, true);

  function settle() { return new Promise(function (r) { realTimeout(function () { realTimeout(r, 0); }, 0); }); }
  /* 手指抬起后，浏览器会补一个 click。等它到了再往下走，最多等 ms 毫秒（真实时间）。 */
  function afterTap(before, ms) {
    return new Promise(function (r) {
      var t0 = RealDate.now();
      (function poll() { if (clicks > before || RealDate.now() - t0 >= ms) r(clicks - before); else realTimeout(poll, 2); })();
    });
  }
  function due() { var b = null; for (var i = 0; i < timers.length; i++) if (!b || timers[i].at < b.at) b = timers[i]; return b; }

  /* 把钟往前拨 ms 毫秒。until 是每一帧之后问一次的条件，成立就停在那一帧。 */
  async function advance(ms, until) {
    if (busy) throw new Error('上一步还没有走完');
    busy = true;
    var end = now + Math.max(0, +ms || 0), guard = 0, hit = false;
    try {
      for (;;) {
        var tm = due(), timerFirst = !!tm && tm.at <= nextFrame, t = timerFirst ? tm.at : nextFrame;
        if (t > end) break;
        if (t > now) now = t;
        if (timerFirst) {
          if (tm.every) tm.at = now + tm.every; else timers = timers.filter(function (x) { return x !== tm; });
          try { if (typeof tm.fn === 'function') tm.fn.apply(window, tm.args); else (0, eval)(String(tm.fn)); } catch (e) { note(e, loc(e)); }
        } else {
          nextFrame += STEP;
          if (!hidden) {
            frames++;
            var run = rafs, c0 = realNow(); rafs = [];
            for (var i = 0; i < run.length; i++) { try { run[i].cb(now); } catch (e2) { note(e2, loc(e2)); } }
            costs.push(realNow() - c0); if (costs.length > 3000) costs.shift();
          }
          if (until) { var ok = false; try { ok = !!until(); } catch (e3) { ok = false; } if (ok) { hit = true; break; } }
        }
        await null;                                   /* 让 Promise 的后续跟上 */
        if (++guard > 3000000) throw new Error('这一步里游戏做的事多得不正常，像是死循环');
      }
      if (!hit && end > now) now = end;
    } finally { busy = false; }
    await settle();
    return { now: now, hit: hit };
  }

  function snapshot() {
    var sdk = null, text = '';
    try { if (window.Studio && window.Studio.inspect) sdk = window.Studio.inspect(); } catch (e) { note(e, '读游戏状态的时候'); }
    try { text = String(document.body && document.body.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 400); } catch (e) { text = ''; }
    return { t: Math.round(now), frames: frames, view: { w: window.innerWidth, h: window.innerHeight }, sdk: sdk,
      errors: errors.map(function (x) { return { t: x.t, message: x.message, where: x.where, times: x.times }; }),
      text: text, loop: rafs.length, usesLoop: asked > 0, timers: timers.length, clicks: clicks };
  }

  /* 量一张图：多大，看得见的部分在哪、占多少，四个角是不是透明的 */
  function image(url) {
    return new Promise(function (res) {
      var im = new Image();
      im.onload = function () {
        try {
          var c = document.createElement('canvas'), w = c.width = im.naturalWidth, h = c.height = im.naturalHeight, x = c.getContext('2d');
          x.drawImage(im, 0, 0);
          var d = x.getImageData(0, 0, w, h).data, x0 = w, y0 = h, x1 = -1, y1 = -1, n = 0;
          for (var yy = 0; yy < h; yy++) for (var xx = 0; xx < w; xx++) if (d[(yy * w + xx) * 4 + 3] > 16) { n++; if (xx < x0) x0 = xx; if (xx > x1) x1 = xx; if (yy < y0) y0 = yy; if (yy > y1) y1 = yy; }
          var a = function (px, py) { return d[(py * w + px) * 4 + 3]; };
          res({ ok: true, w: w, h: h, box: n ? { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 } : null, filled: Math.round(n / (w * h) * 1000) / 10,
            corners: [a(0, 0), a(w - 1, 0), a(0, h - 1), a(w - 1, h - 1)] });
        } catch (e) { res({ ok: false, why: String(e && e.message || e) }); }
      };
      im.onerror = function () { res({ ok: false, why: '打不开这张图' }); };
      im.src = url;
    });
  }
  /* 把登记过的对象的范围画在画面上（只为了截图，截完就拿掉） */
  var layer = null;
  function boxes(on) {
    if (layer) { layer.remove(); layer = null; }
    if (!on || !window.Studio || !window.Studio.inspect) return 0;
    var I = window.Studio.inspect(), b = I.canvas, sz = I.manifest.size;
    if (!b) return 0;
    layer = document.createElement('canvas'); layer.width = window.innerWidth; layer.height = window.innerHeight;
    layer.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none';
    document.body.appendChild(layer);
    var g = layer.getContext('2d'), kx = b.w / sz.w, ky = b.h / sz.h, cols = ['#ff5a5a', '#3ddc97', '#ffd23f', '#4ea8ff', '#ff8ad8', '#b28dff'];
    I.objects.slice().reverse().forEach(function (o, i) {
      if (o.w >= sz.w && o.h >= sz.h) return;                       /* 整屏的背景不画 */
      var x = b.x + o.x * kx, y = b.y + o.y * ky, w = o.w * kx, h = o.h * ky, col = cols[i % cols.length];
      g.strokeStyle = col; g.lineWidth = 1.5; g.strokeRect(x + 0.75, y + 0.75, w - 1.5, h - 1.5);
      g.font = '10px sans-serif'; var tw = g.measureText(o.id).width + 6;
      g.fillStyle = col; g.fillRect(x, Math.max(0, y - 12), tw, 12); g.fillStyle = '#000'; g.fillText(o.id, x + 3, Math.max(0, y - 12) + 9);
    });
    return I.objects.length;
  }
  /* 分析代码里用的两个小帮手：画面上某一点的颜色，两种颜色的对比度 */
  function px(x, y) {
    var c = document.querySelector('canvas'); if (!c) return null;
    var r = c.getBoundingClientRect(), cx = Math.floor((x - r.left) * c.width / r.width), cy = Math.floor((y - r.top) * c.height / r.height);
    try { var d = c.getContext('2d').getImageData(cx, cy, 1, 1).data; return [d[0], d[1], d[2], d[3]]; } catch (e) { return null; }
  }
  function contrast(a, b) {
    function L(c) { var v = c.slice(0, 3).map(function (u) { u /= 255; return u <= 0.03928 ? u / 12.92 : Math.pow((u + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; }
    var la = L(a), lb = L(b); return Math.round((Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05) * 100) / 100;
  }

  /* 从上次问到现在，每一帧里游戏自己的更新和绘制花了多少真实时间（毫秒）。问完清零。 */
  function cost() {
    var a = costs.slice().sort(function (x, y) { return x - y; }), n = a.length; costs = [];
    if (!n) return { frames: 0 };
    var sum = 0; for (var i = 0; i < n; i++) sum += a[i];
    var r = function (v) { return Math.round(v * 100) / 100; };
    return { frames: n, avg: r(sum / n), p95: r(a[Math.min(n - 1, Math.floor(n * 0.95))]), max: r(a[n - 1]) };
  }

  /* 走到下一帧为止：操作之后叫一次，画面才跟得上刚才那一下 */
  function frame() { return advance(Math.max(0, nextFrame - now)); }

  window.__play = { advance: advance, frame: frame, cost: cost, setHidden: setHidden, image: image, boxes: boxes, px: px, contrast: contrast, snapshot: snapshot, settle: settle, afterTap: afterTap, now: function () { return now; }, clicks: function () { return clicks; } };
})();
