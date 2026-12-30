/* studio-sdk.js — 游戏和工作室之间的小桥。
   游戏单独打开时它照样工作，只是没有人来调参数、点选对象。
   这个文件由工作室放进每个游戏工程，游戏代码不要改它。 */
(function () {
  'use strict';
  var W = 390, H = 700, ZERO = { dx: 0, dy: 0 };
  var host = window.parent && window.parent !== window ? window.parent : null;
  var defs = {}, order = [], objs = {}, objOrder = [], checks = [];
  var over = { params: {}, offsets: {}, texts: {} };
  var paused = false, saver = null, lastCp = null, canvas = null, ctx = null, runner = null, timer = 0;
  var checking = false;                 /* 正在跑自动检查：这段时间里发生的事不是玩家做的 */
  var log = [], seq = 0, errs = [];     /* 最近的玩家事件和报错，留给试玩工具读 */
  var mem = {}, chk = {}, ns = 'studio:' + (typeof location !== 'undefined' ? location.pathname.replace(/[^\/]*$/, '') : '');   /* 存档用 */

  function post(m) { if (host) { m.src = 'studio-game'; try { host.postMessage(m, '*'); } catch (e) { /* 宿主不在 */ } } }
  function num(v, d) { return typeof v === 'number' && isFinite(v) ? v : d; }

  function manifest() {
    return {
      size: { w: W, h: H },
      params: order.map(function (k) {
        var d = defs[k];
        return { key: k, name: d.name || k, value: d.value, min: num(d.min, 0), max: num(d.max, 100), step: num(d.step, 1), unit: d.unit || '', note: d.note || '' };
      }),
      objects: objOrder.map(function (id) {
        var o = objs[id];
        return { id: id, name: o.name || id, kind: o.kind || 'object', movable: !!o.movable, editable: typeof o.text === 'string' };
      }),
      checks: checks.map(function (c) { return c.name; }),
      retry: !!saver
    };
  }
  function announce() { clearTimeout(timer); timer = setTimeout(function () { post({ t: 'manifest', manifest: manifest() }); }, 30); }

  function listObjects() {
    var out = [];
    for (var i = objOrder.length - 1; i >= 0; i--) {            /* 后登记的在上层 */
      var id = objOrder[i], o = objs[id], b = null;
      try { b = typeof o.bounds === 'function' ? o.bounds() : o.bounds; } catch (e) { b = null; }
      if (!b) continue;
      out.push({ id: id, name: o.name || id, kind: o.kind || 'object', movable: !!o.movable,
        text: typeof o.text === 'string' ? Studio.text(id, o.text) : null,
        x: num(b.x, 0), y: num(b.y, 0), w: num(b.w, 0), h: num(b.h, 0) });
    }
    return out;
  }
  /* 自动检查不能留下痕迹：检查里触发的事件和重试点不往外发，
     每一条跑完都把游戏状态装回检查之前的样子（游戏登记了 Studio.state 才装得回去）。 */
  function runChecks() {
    var keep = null, out;
    if (saver && saver.save && saver.load) { try { keep = JSON.stringify(saver.save()); } catch (e) { keep = null; } }
    checking = true;
    try {
      out = checks.map(function (c) {
        var r;
        try { var v = c.fn(); r = { name: c.name, ok: v !== false, err: v === false ? '没有通过' : '' }; }
        catch (e) { r = { name: c.name, ok: false, err: String(e && e.message || e) }; }
        if (keep != null) { try { saver.load(JSON.parse(keep)); } catch (e2) { /* 装不回去就算了 */ } }
        return r;
      });
    } finally { checking = false; chk = {}; }
    return out;
  }

  var Studio = window.Studio = {
    W: W, H: H,

    /* 声明可调的数值。返回的对象随时读到当前值（作者手调过就是手调的值）。 */
    params: function (d) {
      var P = {};
      Object.keys(d).forEach(function (k) {
        defs[k] = d[k]; if (order.indexOf(k) < 0) order.push(k);
        Object.defineProperty(P, k, { enumerable: true, get: function () { var v = over.params[k]; return v != null ? v : defs[k].value; } });
      });
      announce(); return P;
    },

    /* 登记画面上能被点选的对象。o: { name, kind, bounds(): {x,y,w,h}, movable, text } */
    object: function (id, o) { objs[id] = o || {}; if (objOrder.indexOf(id) < 0) objOrder.push(id); announce(); },
    /* 作者拖动过的偏移，画这个对象时加上它 */
    offset: function (id) { return over.offsets[id] || ZERO; },
    /* 作者改过的文字，没改过就是 def */
    text: function (id, def) { var t = over.texts[id]; return t != null ? t : def; },
    /* 作者带来的素材，原样放在 assets/ 里 */
    asset: function (name) { return 'assets/' + name; },

    /* 告诉工作室刚才发生了什么。data.text 写一句人话，比如「按晚了 118 毫秒，得 84 分」 */
    event: function (type, data) {
      if (checking) return;
      var d = data || {}; log.push({ n: ++seq, type: String(type), data: d }); if (log.length > 80) log.shift();
      post({ t: 'event', type: String(type), data: d });
    },
    /* 登记一条规则检查：fn 返回 false 或抛错算没通过。它跑的时候发的事件和重试点都不算数 */
    check: function (name, fn) { checks.push({ name: String(name), fn: fn }); announce(); },
    /* 跨次打开还在的东西（纪录、解锁、进度）用它存取，不要直接碰 localStorage。
       规则检查的时候写进来的不会真的存下去；当前版和试改各存各的。 */
    store: {
      get: function (k, d) {
        if (checking && k in chk) return chk[k];
        try { var v = localStorage.getItem(ns + k); return v == null ? (k in mem ? mem[k] : d) : JSON.parse(v); } catch (e) { return k in mem ? mem[k] : d; }
      },
      set: function (k, v) {
        if (checking) { chk[k] = v; return; }
        try { localStorage.setItem(ns + k, JSON.stringify(v)); } catch (e) { mem[k] = v; }
      }
    },
    /* 让「从这里重试」可用：save() 返回能存成 JSON 的状态，load(s) 把它装回去 */
    state: function (o) { saver = o; announce(); },
    /* 在一张、一关开始的地方调用，记下可以回来的位置 */
    checkpoint: function (label) {
      if (checking || !saver || !saver.save) return;
      try { lastCp = { label: label || '', data: JSON.parse(JSON.stringify(saver.save())) }; post({ t: 'checkpoint', label: lastCp.label, data: lastCp.data }); } catch (e) { /* 存不了就算了 */ }
    },

    /* 标准的一局：SDK 管画布、高清、暂停和输入坐标，游戏只管 update 和 draw。
       o: { update(dt 秒), draw(ctx), tap(x,y), down(x,y), move(x,y), up(x,y) }，坐标都是 390×700 的设计坐标。 */
    run: function (o) {
      runner = o;
      canvas = document.querySelector('canvas');
      if (!canvas) { canvas = document.createElement('canvas'); document.body.appendChild(canvas); }
      document.documentElement.style.cssText = 'height:100%;margin:0;background:#000';
      document.body.style.cssText = 'height:100%;margin:0;background:#000;overflow:hidden;display:flex;align-items:center;justify-content:center;touch-action:none;-webkit-user-select:none;user-select:none';
      ctx = canvas.getContext('2d');
      var prev = 0;
      function fit() {
        var vw = window.innerWidth, vh = window.innerHeight, s = Math.min(vw / W, vh / H), dpr = Math.min(2, window.devicePixelRatio || 1);
        canvas.style.width = Math.floor(W * s) + 'px'; canvas.style.height = Math.floor(H * s) + 'px';
        canvas.width = Math.max(1, Math.round(W * s * dpr)); canvas.height = Math.max(1, Math.round(H * s * dpr));
      }
      function pt(e) { var r = canvas.getBoundingClientRect(); return { x: (e.clientX - r.left) * W / r.width, y: (e.clientY - r.top) * H / r.height }; }
      function frame(now) {
        var dt = Math.min(0.05, (now - (prev || now)) / 1000); prev = now;
        try {
          if (!paused && runner.update) runner.update(dt);
          ctx.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
          if (runner.draw) runner.draw(ctx);
        } catch (e) { report(e); }
        window.requestAnimationFrame(frame);
      }
      window.addEventListener('resize', fit); fit();
      canvas.addEventListener('pointerdown', function (e) {
        if (paused) return; e.preventDefault(); var p = pt(e);
        try { if (runner.down) runner.down(p.x, p.y); if (runner.tap) runner.tap(p.x, p.y); } catch (err) { report(err); }
      });
      canvas.addEventListener('pointermove', function (e) { if (paused || !runner.move) return; var p = pt(e); try { runner.move(p.x, p.y); } catch (err) { report(err); } });
      canvas.addEventListener('pointerup', function (e) { if (paused || !runner.up) return; var p = pt(e); try { runner.up(p.x, p.y); } catch (err) { report(err); } });
      window.addEventListener('keydown', function (e) {
        if (e.code === 'Space' && !paused && runner.tap) { e.preventDefault(); try { runner.tap(W / 2, H / 2); } catch (err) { report(err); } }
      });
      window.requestAnimationFrame(frame);
      announce();
    }
  };
  Object.defineProperty(Studio, 'paused', { get: function () { return paused; } });

  /* 出错时告诉工作室，作者可以一键让 AI 修 */
  var reported = {};
  function report(e, where) {
    var msg = String(e && e.message || e), key = msg + (where || '');
    if (reported[key]) return; reported[key] = 1;
    if (!where && e && e.stack) { var m = /([^\/\s()]+\.js):(\d+)/.exec(String(e.stack).split('\n').slice(1).join(' ')); where = m ? m[1] + ' 第 ' + m[2] + ' 行' : ''; }
    errs.push({ message: msg, where: where || '' }); if (errs.length > 20) errs.shift();
    post({ t: 'error', message: msg, where: where || '' });
  }
  window.addEventListener('error', function (e) { report(e.error || e.message, (e.filename || '').split('/').pop().split('?')[0] + ' 第 ' + e.lineno + ' 行'); });
  window.addEventListener('unhandledrejection', function (e) { report(e.reason); });

  /* 工作室（或试玩工具）对游戏说的话。有结果的直接返回，同时照旧发给宿主。 */
  function handle(m) {
    if (!m) return;
    if (m.t === 'init' || m.t === 'set') {
      var o = m.over || {};
      if (m.t === 'init') over = { params: {}, offsets: {}, texts: {} };
      ['params', 'offsets', 'texts'].forEach(function (g) { if (o[g]) Object.keys(o[g]).forEach(function (k) { if (o[g][k] == null) delete over[g][k]; else over[g][k] = o[g][k]; }); });
      if (m.t === 'init') post({ t: 'manifest', manifest: manifest() });
    } else if (m.t === 'pause') { paused = true; }
    else if (m.t === 'resume') { paused = false; }
    else if (m.t === 'objects') { var l = listObjects(); post({ t: 'objects', list: l }); return l; }
    else if (m.t === 'checks') { var r = runChecks(); post({ t: 'checks', results: r }); return r; }
    else if (m.t === 'restore') { if (saver && saver.load && m.data) { try { saver.load(m.data); lastCp = { label: m.label || '', data: m.data }; } catch (err) { report(err, '回到重试点'); } } }
    else if (m.t === 'retry') { if (saver && saver.load && lastCp) { try { saver.load(JSON.parse(JSON.stringify(lastCp.data))); } catch (err) { report(err, '从这里重试'); } } }
  }
  window.addEventListener('message', function (e) { var m = e.data; if (m && m.src === 'studio-host') handle(m); });

  /* 给试玩工具用：不经过宿主，直接看游戏此刻的样子、直接对它说话。 */
  Studio.control = handle;
  Studio.inspect = function () {
    var st = null, box = null;
    if (saver && saver.save) { try { st = JSON.parse(JSON.stringify(saver.save())); } catch (e) { st = null; } }
    if (canvas && canvas.getBoundingClientRect) { var r = canvas.getBoundingClientRect(); box = { x: r.left, y: r.top, w: r.width, h: r.height }; }
    return { manifest: manifest(), objects: listObjects(), state: st, events: log.slice(), errors: errs.slice(),
      paused: paused, checkpoint: lastCp ? lastCp.label : null, canvas: box };
  };
  post({ t: 'hello' });
})();
