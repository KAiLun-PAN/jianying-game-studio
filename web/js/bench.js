/* 创作工作台：默认只有对话和作品。
   工具从 AI 的回复里出来，当场能用；想留的才固定到右边。
   右栏只在三种时候出现：有固定下来的工具、正在暂停点选、打开了素材或版本。 */
(function () {
  'use strict';
  var App = window.App, $ = App.$, $$ = App.$$, esc = App.esc, icon = App.icon;
  var W = 390, H = 700;
  var B = App.B = {};                       // 工作台这一屏的临时状态，换工程时清空

  function reset() {
    B.which = 'game'; B.stage = 'play'; B.sel = null; B.selHits = []; B.selAt = 0; B.objects = [];
    B.man = { game: null, work: null }; B.checks = null; B.err = null; B.events = []; B.cp = null;
    B.drawer = null; B.ctx = null; B.refs = []; B.talk = false; B.input = ''; B.live = null; B.src = ''; B.hover = null;
    B.histSig = ''; B.es = null; B.bump = 0; B.probe = null; endChk();
  }
  function P() { return App.S.P; }
  function pid() { return App.S.pid; }
  function man() { return B.man[B.which] || B.man.game || B.man.work; }
  function playable() { return P().versions.length > 0; }
  function busy() { return !!B.live; }

  /* ---------- 挂载 ---------- */
  App.VIEWS.bench = {
    mount: function (v) {
      reset();
      B.which = P().trial ? 'work' : 'game';
      v.innerHTML =
        '<div class="bench" id="bench">' +
        '<aside class="chat"><div class="msgs" id="msgs"><div id="hist"></div><div id="live"></div></div><div class="composer"><div class="sugg" id="sugg"></div><div class="keeps" id="keeps"></div>' +
        '<div class="cbox"><div class="refs" id="refs"></div>' +
        '<textarea id="ask" rows="2" placeholder="说想法，或者指着画面说哪里要改" data-in="ask" data-enter="send"></textarea>' +
        '<div class="crow" id="crow"></div></div><input type="file" id="bfile" multiple hidden data-ch="benchFiles"></div></aside>' +
        '<section class="stage"><div class="sbar" id="sbar"></div><div class="tbar" id="tbar"></div>' +
        '<div class="phonewrap"><div class="phone" id="phone"><iframe id="game" title="游戏"></iframe><div class="pick" id="pick"></div></div></div>' +
        '<div class="gerr" id="gerr"></div><div class="shint" id="shint"></div></section>' +
        '<aside class="dock" id="dock"></aside></div>';
      bindPick();
      if (window.ResizeObserver) new ResizeObserver(function () { fitPhone(); rPick(); }).observe($('.phonewrap'));
      if (P().running) follow();
      if (App.loadSkills && !App.K.loaded) App.loadSkills().then(function () { App.renderLayer(); });
    },
    update: function () { layout(); loadGame(); probe(); rHist(); rLive(); rComposer(); rStage(); rDock(); },
    leave: function () { if (B.es) { B.es.close(); B.es = null; } endProbe(); endChk(); }
  };
  App.escape = function () { if (App.S.view === 'bench' && B.stage === 'pick') setStage('play'); };
  App.themeChanged = function () { if (App.S.view === 'bench') pushState(); };

  function dockOn() { return playable() && (!!B.drawer || B.stage === 'pick' || P().pins.length > 0); }
  function layout() {
    var b = $('#bench');
    b.classList.toggle('solo', !playable() && !P().trial);
    b.classList.toggle('docked', dockOn());
  }
  function fitPhone() { /* 作品的大小交给样式表：在可用空间里按 390:700 取最大 */ }
  window.addEventListener('resize', function () { if (App.S.view === 'bench') { fitPhone(); rPick(); } });

  /* ---------- 作品：一个 iframe，里面是真的游戏 ---------- */
  function post(m) { var f = $('#game'); if (f && f.contentWindow) { m.src = 'studio-host'; f.contentWindow.postMessage(m, '*'); } }
  function loadGame() {
    if (!playable() && !P().trial) return;
    if (B.which === 'work' && !P().trial) B.which = 'game';
    var src = '/p/' + encodeURIComponent(pid()) + '/' + B.which + '/index.html?s=' + (P().stamp || 0) + '.' + B.bump;
    if (src === B.src) return;
    B.src = src; B.err = null; B.checks = null; B.objects = []; B.man[B.which] = null; endChk();
    $('#game').src = src;
  }
  function hand() { return P().hand || { params: {}, offsets: {}, texts: {} }; }
  function valueOf(k) {
    var h = hand().params[k], m = man(), d = m && m.params.filter(function (x) { return x.key === k; })[0];
    return h != null ? h : d ? d.value : null;
  }
  function pushState() {
    var m = man(), params = {}, cs = getComputedStyle(document.documentElement);
    if (m) m.params.forEach(function (d) { params[d.key] = valueOf(d.key); });
    var msg = { src: 'studio-host', t: 'state', params: params, events: B.events.slice(-14),
      theme: { fg: cs.getPropertyValue('--tx').trim(), dim: cs.getPropertyValue('--tx3').trim(), accent: cs.getPropertyValue('--ac').trim(), bg: cs.getPropertyValue('--panel').trim() } };
    $$('iframe.ptool').forEach(function (f) { if (f.contentWindow) f.contentWindow.postMessage(msg, '*'); });
  }
  /* 试改时要对照两版的默认值。没在看的那一版，悄悄开一个看不见的窗口读它的声明。 */
  function probe() {
    var other = B.which === 'work' ? 'game' : 'work';
    if (!P().trial || B.man[other] || B.probe || !playable()) return;
    B.probe = { frame: hidden('/p/' + encodeURIComponent(pid()) + '/' + other + '/index.html?probe=' + (P().stamp || 0)), which: other };
    setTimeout(endProbe, 4000);
  }
  function endProbe() { if (B.probe) { B.probe.frame.remove(); B.probe = null; } }
  /* 自动检查不在作者正在玩的这一局里跑：另开一份看不见的同一版游戏，在那一份里跑，
     那一份发出来的事件、重试点、报错一概不收，只收检查结果。 */
  function hidden(src) {
    var f = document.createElement('iframe');
    f.style.cssText = 'position:absolute;width:10px;height:18px;left:-99px;top:0;visibility:hidden;border:0';
    f.setAttribute('aria-hidden', 'true'); f.src = src; document.body.appendChild(f);
    return f;
  }
  function runChecksApart() {
    if (B.checks || (B.chk && B.chk.src === B.src)) return;        /* 这一版已经跑过，或者正在跑 */
    endChk();
    B.chk = { src: B.src, timer: 0, frame: hidden(B.src.replace('?s=', '?checks=')) };
    B.chk.timer = setTimeout(endChk, 6000);
  }
  function endChk() { if (B.chk) { clearTimeout(B.chk.timer); B.chk.frame.remove(); B.chk = null; } }
  function toFrame(f, m) { if (f.contentWindow) { m.src = 'studio-host'; f.contentWindow.postMessage(m, '*'); } }
  window.addEventListener('message', function (e) {
    var m = e.data, f = $('#game');
    if (m && m.src === 'studio-game' && B.probe && e.source === B.probe.frame.contentWindow) {
      if (m.t === 'manifest') { B.man[B.probe.which] = m.manifest; endProbe(); if (App.S.view === 'bench') rStage(); }
      return;
    }
    if (m && m.src === 'studio-game' && B.chk && e.source === B.chk.frame.contentWindow) {
      var k = B.chk;
      if (m.t === 'hello') toFrame(k.frame, { t: 'init', over: hand() });
      else if (m.t === 'manifest') toFrame(k.frame, { t: 'checks' });      /* 声明可能分几次到，每次都重跑，以最后一次为准 */
      else if (m.t === 'checks' && k.src === B.src) {
        B.checks = m.results || [];
        clearTimeout(k.timer); k.timer = setTimeout(function () { if (B.chk === k) { k.frame.remove(); B.chk = null; } }, 1200);
        if (App.S.view === 'bench') rStage();
      }
      return;
    }
    if (!m || m.src !== 'studio-game' || !f || e.source !== f.contentWindow || App.S.view !== 'bench') return;
    if (m.t === 'hello') { post({ t: 'init', over: hand() }); }
    else if (m.t === 'manifest') {
      B.man[B.which] = m.manifest;
      runChecksApart();
      if (B.stage === 'pick') { post({ t: 'pause' }); post({ t: 'objects' }); }
      B.histSig = ''; rHist(); rStage(); rDock(); pushState();
    }
    else if (m.t === 'objects') { B.objects = m.list || []; rPick(); rDock(); }
    else if (m.t === 'event') { B.events.push({ type: m.type, data: m.data || {} }); if (B.events.length > 30) B.events.shift(); pushState(); }
    else if (m.t === 'checkpoint') { B.cp = { label: m.label, data: m.data }; }
    else if (m.t === 'error') { B.err = { message: m.message, where: m.where }; rStage(); }
  });
  document.addEventListener('load', function (e) {
    var f = e.target;
    if (!f || !f.classList || !f.classList.contains('ptool')) return;
    var doc = null; try { doc = f.contentDocument; } catch (err) { doc = null; }
    if (doc && doc.contentType === 'application/json') {                /* 这一版的工程里没有这个文件 */
      var box = f.closest('.itool'); f.remove();
      if (box && !box.querySelector('.tgone')) box.insertAdjacentHTML('beforeend', '<div class="sld tgone">现在看的这一版里还没有这个小工具。</div>');
      return;
    }
    setTimeout(pushState, 60);
  }, true);

  /* ---------- 工具：同一个控件，可以在回复里，也可以在右边 ---------- */
  function pinned(id) { return P().pins.indexOf(id) >= 0; }
  function pinFoot(id, where) {
    return where === 'dock' ? '<button class="lk" data-act="pin" data-id="' + esc(id) + '" title="从右边拿掉，对话里还找得到">取消固定</button>'
      : pinned(id) ? '<span class="pinned">' + icon('check') + '已留在右边</span>'
        : '<button class="lk" data-act="pin" data-id="' + esc(id) + '">' + icon('pin') + '留在右边</button>';
  }
  function paramBlock(k, where) {
    var m = man(), d = m && m.params.filter(function (x) { return x.key === k; })[0];
    if (!m) return '<div class="itool off"><span>' + esc(k) + ' · 游戏还在加载</span></div>';
    if (!d) {
      return '<div class="itool off">' + icon('layers') + '<span>' + esc(k) + ' · 玩法已经改了，这个控件不再适用</span>' +
        (where === 'dock' ? '<button class="lk" data-act="pin" data-id="p:' + esc(k) + '">移除</button>' : '') + '</div>';
    }
    var v = valueOf(k), mine = hand().params[k] != null;
    return '<div class="itool"><div class="ith"><b>' + esc(d.name) + '</b>' + (mine ? '<span class="tag">手改</span>' : '') + '<i data-sv="' + esc(k) + '">' + esc(v + (d.unit ? ' ' + d.unit : '')) + '</i><span class="grow"></span>' + pinFoot('p:' + k, where) + '</div>' +
      '<input type="range" min="' + d.min + '" max="' + d.max + '" step="' + d.step + '" value="' + v + '" data-in="slide" data-ch="slideEnd" data-k="' + esc(k) + '" data-unit="' + esc(d.unit) + '" data-name="' + esc(d.name) + '">' +
      '<div class="sld">' + esc(d.note || '') + (mine ? ' <button class="lk" data-act="paramReset" data-k="' + esc(k) + '">回到默认 ' + esc(d.value) + '</button>' : '') + '</div></div>';
  }
  function toolBlock(t, where) {
    var src = '/p/' + encodeURIComponent(pid()) + '/' + B.which + '/' + String(t.file || '').replace(/^\/+/, '') + '?s=' + (P().stamp || 0);
    return '<div class="itool"><div class="ith"><b>' + esc(t.name || t.id) + '</b><em>这款游戏专用</em><span class="grow"></span>' + pinFoot('t:' + t.id, where) + '</div>' +
      '<iframe class="ptool" scrolling="no" src="' + esc(src) + '" style="height:' + Math.max(60, Math.min(420, +t.height || 130)) + 'px" title="' + esc(t.name || t.id) + '"></iframe></div>';
  }
  function knownTools() {                      // 这份工程里 AI 做过的专用小工具
    var out = {};
    P().chat.forEach(function (m) { ((m.summary || {}).tools || []).forEach(function (t) { if (t && t.id) out[t.id] = t; }); });
    return out;
  }
  App.IN.slide = function (el) {
    var k = el.dataset.k, v = +el.value, o = {}; o[k] = v;
    post({ t: 'set', over: { params: o } });
    $$('[data-sv="' + k + '"]').forEach(function (e) { e.textContent = v + (el.dataset.unit ? ' ' + el.dataset.unit : ''); });
    $$('input[data-k="' + k + '"]').forEach(function (i) { if (i !== el) i.value = v; });
    hand().params[k] = v; pushState();
  };
  App.CH.slideEnd = function (el) {
    var o = {}; o[el.dataset.k] = +el.value;
    saveHand({ params: o, note: '手调' + (el.dataset.name || el.dataset.k) });
  };
  App.ACT.paramReset = function (el) {
    var o = {}; o[el.dataset.k] = null;
    saveHand({ params: o, note: '把' + el.dataset.k + '恢复成默认值' }).then(function () { post({ t: 'init', over: hand() }); });
  };
  function saveHand(body) {
    return App.api('POST', App.pp(pid()) + '/hand', body).then(function (meta) { setP(meta); App.render(); });
  }
  function setP(meta) { meta.running = P().running; App.S.P = meta; }
  App.ACT.pin = function (el) {
    var id = el.dataset.id, pins = P().pins.slice(), i = pins.indexOf(id);
    if (i >= 0) pins.splice(i, 1); else pins.push(id);
    App.api('POST', App.pp(pid()) + '/state', { pins: pins }).then(function (meta) { setP(meta); App.render(); });
  };

  /* ---------- 对话 ---------- */
  function li(a) { return (a || []).filter(Boolean).map(function (s) { return '<li>' + esc(s) + '</li>'; }).join(''); }
  function sec(title, a, cls) { return a && a.length ? '<div class="cg ' + (cls || '') + '"><h5>' + title + '</h5><ul>' + li(a) + '</ul></div>' : ''; }
  function card(m) {
    var s = m.summary || {}, first = m.ver === 1 && m.state === 'adopted', h;
    h = '<div class="m ai card ' + (m.state || '') + '"><div class="chead"><span class="tag ' + (m.state === 'open' ? 'amber' : '') + '">' + (first ? '第一局' : '试改副本') + '</span><b>' + esc(s.title || '') + '</b></div>' +
      sec(first ? '做了' : '改了', s.changed) + sec('带来的变化', s.effect) + sec('联动', s.linked) + sec('保留', s.kept, 'keep');
    if (m.state === 'open') {
      var c = B.checks, okN = c ? c.filter(function (x) { return x.ok; }).length : 0;
      if (c && c.length && B.which === 'work') h += '<details class="cchk"><summary class="' + (okN === c.length ? '' : 'bad') + '">' + icon(okN === c.length ? 'check' : 'warn') + '规则检查 ' + okN + ' / ' + c.length + ' 通过</summary><ul>' +
        c.map(function (x) { return '<li class="' + (x.ok ? 'ok' : 'bad') + '">' + esc(x.name) + (x.ok ? '' : '：' + esc(x.err)) + '</li>'; }).join('') + '</ul></details>';
      h += '<div class="cbtns"><button class="btn primary sm" data-act="adopt">采用这一版</button><button class="btn sm" data-act="drop">放弃</button><span>先在旁边玩一下再决定</span></div>';
    } else if (m.state === 'adopted' && !first) h += '<div class="cdone ok">' + icon('check') + '已采用，存为 v' + m.ver + '</div>';
    else if (m.state === 'dropped') h += '<div class="cdone">已放弃，草稿没有变化</div>';
    else if (m.state === 'merged') h += '<div class="cdone">后面接着改了，并进了下面那一份</div>';
    else if (m.state === 'reverted') h += '<div class="cdone">后来又改回去了，和当前版一样，已经收起</div>';
    return h + '</div>';
  }
  /* AI 自己玩过的每一遍：截图看得见，点开是它做了什么、看到了什么 */
  function playsHTML(plays) {
    return '<div class="m ai plays"><div class="phead">' + icon('play') + 'AI 自己打开游戏玩了 ' + plays.length + ' 遍</div>' + plays.map(function (p) {
      var bad = !p.ok || p.errors > 0;
      var shots = (p.shots || []).map(function (f) {
        var u = '/p/' + encodeURIComponent(pid()) + '/plays/' + p.dir + '/' + f, tag = p.compare ? (f.indexOf('a/') === 0 ? '当前版' : '试改') : '';
        return '<button class="pshot" data-act="shot" data-u="' + esc(u) + '" title="点开看大图"><img src="' + esc(u) + '" alt="AI 试玩时的画面" loading="lazy">' + (tag ? '<i>' + tag + '</i>' : '') + '</button>';
      }).join('');
      return '<div class="prun' + (bad ? ' bad' : '') + '">' + (shots ? '<div class="pshots">' + shots + '</div>' : '') +
        '<details><summary>' + icon(bad ? 'warn' : 'check') + '<span>' + esc(p.compare ? '同一串操作，对比当前版和试改' : (p.head || '玩了一遍')) + '</span></summary><pre>' + esc(p.text || p.steps || '') + '</pre></details></div>';
    }).join('') + '</div>';
  }
  App.ACT.shot = function (el) {
    var box = document.createElement('div');
    box.className = 'lightbox'; box.innerHTML = '<img src="' + esc(el.dataset.u) + '" alt="AI 试玩时的画面">';
    box.addEventListener('click', function () { box.remove(); });
    document.body.appendChild(box);
  };
  function msgHTML(m) {
    if (m.who === 'me') {
      var refs = m.refs && m.refs.length ? '<div class="mrefs">' + m.refs.map(function (r) { return '<span class="ref">' + esc(r) + '</span>'; }).join('') + '</div>' : '';
      return '<div class="m me">' + refs + '<p>' + esc(m.text) + '</p>' + (m.mode === 'talk' ? '<i class="mmode">聊思路</i>' : '') + '</div>';
    }
    if (m.who === 'sys') return '<div class="m sys">' + esc(m.text) + '</div>';
    var s = m.summary || {}, h = '';
    if (m.steps && m.steps.length) h += '<div class="m ai work">' + m.steps.map(function (x) { return '<div class="ws">' + icon('check') + '<span>' + esc(x) + '</span></div>'; }).join('') + '</div>';
    if (m.plays && m.plays.length) h += playsHTML(m.plays);
    if (m.text) h += '<div class="m ai"><p>' + esc(m.text).replace(/\n/g, '<br>') + '</p></div>';
    if (m.error) {
      var st = App.S.status || {};
      h += '<div class="m ai errm">' + icon('warn') + '<div><b>' + esc(m.login ? (st.detail || '模型还没有接好') : '这一轮没有做成') + '</b><span>' + esc(m.login ? (st.help || '') : m.error) + '</span>' +
        (m.login && st.command ? '<div class="cmd"><code>' + esc(st.command) + '</code><button class="btn sm" data-act="copy" data-text="' + esc(st.command) + '">复制</button></div>' : '') +
        (m.login ? '<button class="btn sm" data-act="recheck">我弄好了，再检查一次</button>' : '') + '</div></div>';
    }
    if (s.title) h += card(m);
    var tune = (s.tune || []).filter(function (k) { return typeof k === 'string'; }), tools = (s.tools || []).filter(function (t) { return t && t.id && t.file; });
    if ((tune.length || tools.length) && m.state !== 'dropped') {
      h += '<div class="m ai"><div class="itools">' + tune.map(function (k) { return paramBlock(k, 'chat'); }).join('') + tools.map(function (t) { return toolBlock(t, 'chat'); }).join('') + '</div></div>';
    }
    if (s.ask) h += '<div class="m ai askm">' + icon('spark') + '<p>' + esc(s.ask) + '</p></div>';
    return h;
  }
  function rHist() {
    var p = P(), el = $('#hist'), box = $('#msgs');
    var sig = [p.id, p.chat.length, p.chat.map(function (m) { return m.state || ''; }).join(''), JSON.stringify(p.hand.params), p.pins.join(), B.which,
      man() ? man().params.map(function (d) { return d.key + d.value; }).join() : '-', B.checks ? B.checks.length + '' + B.checks.filter(function (x) { return x.ok; }).length : '', (App.S.status || {}).ready].join('|');
    if (sig === B.histSig) return;
    var more = B.histN !== p.chat.length, top = box.scrollTop;
    B.histSig = sig; B.histN = p.chat.length;
    el.innerHTML = '<div class="mlabel">这份草稿里的对话。隔天再来，工程和定过的事都还在。</div>' + p.chat.map(msgHTML).join('');
    box.scrollTop = more ? box.scrollHeight : top;
    setTimeout(pushState, 80);
  }
  function rLive() {
    var el = $('#live'), L = B.live, box = $('#msgs');
    if (!L) { el.innerHTML = ''; return; }
    var near = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    el.innerHTML = (L.steps.length ? '<div class="m ai work">' + L.steps.map(function (x) { return '<div class="ws">' + icon('check') + '<span>' + esc(x) + '</span></div>'; }).join('') + '</div>' : '') +
      (L.text ? '<div class="m ai"><p>' + esc(L.text.replace(/```studio[\s\S]*$/, '')).replace(/\n/g, '<br>') + '</p></div>' : '') +
      '<div class="m ai busy"><i></i><i></i><i></i><span>' + (playable() ? (B.talk ? '在想' : '在副本里试改，草稿没有动') : '正在做第一局，做出来就放在旁边') + '</span></div>';
    if (near) box.scrollTop = box.scrollHeight;
  }

  function rComposer() {
    var p = P(), ta = $('#ask'), refs = '', lock = busy(), s = [];
    if (!lock && playable() && p.chat.length < 5) s = ['太难了，让新手容易点', '给我一把尺子，帮我看清判定'];
    $('#sugg').innerHTML = s.length ? '<span>可以这样说</span>' + s.map(function (x) { return '<button class="chip" data-act="fill" data-arg="' + esc(x) + '">' + esc(x) + '</button>'; }).join('') : '';
    $('#keeps').innerHTML = p.rules.map(function (r, i) {
      return '<span class="kline">' + icon('lock') + '一直生效：' + esc(r) + '<button data-act="ruleDrop" data-i="' + i + '" title="取消这条">' + icon('x') + '</button></span>';
    }).join('');
    if (B.ctx) refs += '<span class="ref ctx">' + icon('pick') + esc(B.ctx.label) + '<button data-act="ctxDrop" title="去掉引用">' + icon('x') + '</button></span>';
    B.refs.forEach(function (r, i) {
      refs += '<span class="ref">' + icon('file') + esc(r.name) + '<button class="use" data-act="refUse" data-i="' + i + '">' + (r.use === 'direct' ? '直接用原件' : '仅供参考') + '</button><button data-act="refDrop" data-i="' + i + '">' + icon('x') + '</button></span>';
    });
    $('#refs').innerHTML = refs;
    if (ta.value !== B.input) ta.value = B.input;
    ta.disabled = lock;
    var pinN = (P().skills || []).length;
    $('#crow').innerHTML = '<button class="ghost sm" data-act="benchPick" title="带上自己的照片或视频">' + icon('plus') + '素材</button>' +
      '<button class="ghost sm' + (pinN ? ' has' : '') + '" data-act="menu" data-menu="skills" data-w="300" data-up="1" data-align="left" title="给这款游戏指定必读的技能。不指定，AI 会自己挑">' + icon('layers') + '技能' + (pinN ? ' ' + pinN : '') + '</button>' +
      '<div class="seg sm" title="聊思路：只出方案，不改工程。动手：在隔离副本里试改"><button class="' + (B.talk ? 'on' : '') + '" data-act="talk" data-v="1">聊思路</button><button class="' + (B.talk ? '' : 'on') + '" data-act="talk" data-v="0">动手</button></div>' +
      '<span class="grow"></span>' + (lock ? '<button class="send stopb" data-act="stop" title="停下">' + icon('stop') + '</button>' : '<button class="send" data-act="send" title="发送">' + icon('send') + '</button>');
  }
  App.IN.ask = function (el) { B.input = el.value; };
  App.ACT.fill = function (el) { B.input = el.dataset.arg; rComposer(); $('#ask').focus(); };
  App.ACT.talk = function (el) { B.talk = el.dataset.v === '1'; rComposer(); };
  App.ACT.ctxDrop = function () { B.ctx = null; rComposer(); };
  App.ACT.refUse = function (el) {
    var r = B.refs[+el.dataset.i]; r.use = r.use === 'direct' ? 'ref' : 'direct';
    App.api('POST', App.pp(pid()) + '/asset-use', { name: r.name, use: r.use }).then(function (meta) { setP(meta); App.render(); });
  };
  App.ACT.refDrop = function (el) { B.refs.splice(+el.dataset.i, 1); rComposer(); };
  App.ACT.ruleDrop = function (el) {
    var rules = P().rules.slice(); rules.splice(+el.dataset.i, 1);
    App.api('POST', App.pp(pid()) + '/state', { rules: rules }).then(function (meta) { setP(meta); App.render(); });
  };
  App.ACT.benchPick = function () { $('#bfile').click(); };
  App.CH.benchFiles = function (el) {
    var files = Array.prototype.slice.call(el.files), chain = Promise.resolve(); el.value = '';
    files.forEach(function (f) {
      chain = chain.then(function () { return App.upload(pid(), f, 'direct'); }).then(function (meta) {
        setP(meta); B.refs.push({ name: meta.assets[meta.assets.length - 1].name, use: 'direct' });
      });
    });
    chain.then(function () { App.render(); });
  };
  App.ACT.send = function () { App.sendChat(B.input); };
  App.ACT.say = function (el) { App.sendChat(el.dataset.arg); };

  App.sendChat = function (text, refs) {
    text = (text || '').trim();
    if (!text || busy()) return;
    var body = { text: text, mode: B.talk ? 'talk' : 'do', ctx: B.ctx, refs: refs || B.refs };
    B.live = { steps: [], text: '' };
    P().chat.push({ who: 'me', text: text, mode: body.mode, refs: (B.ctx ? [B.ctx.label] : []).concat(body.refs.map(function (r) { return r.name + ' · ' + (r.use === 'ref' ? '仅供参考' : '直接用原件'); })) });
    B.ctx = null; B.refs = []; B.input = '';
    App.render();
    App.api('POST', App.pp(pid()) + '/chat', body).then(follow, function () { B.live = null; reload(); });
  };
  function follow() {
    if (B.es) B.es.close();
    if (!B.live) B.live = { steps: [], text: '' };
    var es = B.es = new EventSource(App.pp(pid()) + '/events?from=0');
    es.onmessage = function (e) {
      var ev = JSON.parse(e.data), L = B.live; if (!L) return;
      if (ev.t === 'newtext') L.text = '';
      else if (ev.t === 'delta') L.text += ev.text;
      else if (ev.t === 'step') L.steps.push(ev.label);
      else if (ev.t === 'done') { es.close(); B.es = null; B.live = null; if (ev.login) App.refreshStatus(true); reload(true); return; }
      rLive();
    };
    es.onerror = function () { es.close(); B.es = null; if (B.live) { B.live = null; reload(); } };
    App.render();
  }
  function reload(after) {
    return App.api('GET', App.pp(pid())).then(function (meta) {
      App.S.P = meta;
      if (after) B.which = meta.trial ? 'work' : 'game';
      App.render();
    });
  }
  App.ACT.stop = function () { App.api('POST', App.pp(pid()) + '/stop', {}); };
  function act(name, body) {
    return App.api('POST', App.pp(pid()) + '/' + name, body || {}).then(function (meta) {
      App.S.P = meta; B.which = meta.trial ? 'work' : 'game'; B.man.work = null; App.render();
    });
  }
  App.ACT.adopt = function () { if (!busy()) act('adopt'); };
  App.ACT.drop = function () { if (!busy()) act('drop'); };
  App.ACT.viewTrial = function (el) { B.which = el.dataset.v === '1' ? 'work' : 'game'; App.render(); };

  /* ---------- 画布：试玩、暂停点选、从这里重试 ---------- */
  function setStage(m) {
    B.stage = m;
    if (m === 'play') { B.sel = null; B.hover = null; post({ t: 'resume' }); }
    else { B.drawer = null; post({ t: 'pause' }); post({ t: 'objects' }); }
    App.render();
  }
  App.ACT.stage = function (el) { setStage(el.dataset.m); };
  App.ACT.retry = function () {
    if (!B.cp) { App.toast('还没有可以回去的地方，先玩一下'); return; }
    post({ t: 'restore', data: B.cp.data, label: B.cp.label });
    App.toast('回到「' + (B.cp.label || '刚才') + '」开始的地方');
  };
  App.ACT.drawer = function (el) { var d = el.dataset.d || null; B.drawer = B.drawer === d ? null : d; if (B.drawer && B.stage === 'pick') setStage('play'); else App.render(); };
  App.ACT.fixErr = function () { App.sendChat('游戏运行时报错了，请修好。报错内容：' + B.err.message + (B.err.where ? '（' + B.err.where + '）' : '')); };
  App.ACT.errClose = function () { B.err = null; rStage(); };
  App.ACT.useAI = function (el) { var o = {}; o[el.dataset.k] = null; saveHand({ params: o, note: '改用 AI 给的值' }).then(function () { post({ t: 'init', over: hand() }); }); };

  function conflict() {                        /* AI 在试改里换了默认值，而作者手调过同一个参数 */
    var g = B.man.game, w = B.man.work, out = null;
    if (!P().trial || !g || !w) return null;
    w.params.forEach(function (d) {
      var old = g.params.filter(function (x) { return x.key === d.key; })[0], mine = hand().params[d.key];
      if (!out && old && mine != null && old.value !== d.value && mine !== d.value) out = { k: d.key, name: d.name, from: old.value, to: d.value, mine: mine, unit: d.unit };
    });
    return out;
  }
  function rStage() {
    var p = P(), c = B.checks, okN = c ? c.filter(function (x) { return x.ok; }).length : 0, m = man();
    $('#sbar').innerHTML =
      '<div class="seg"><button class="' + (B.stage === 'play' ? 'on' : '') + '" data-act="stage" data-m="play">' + icon('play') + '试玩</button>' +
      '<button class="' + (B.stage === 'pick' ? 'on' : '') + '" data-act="stage" data-m="pick" title="画面停住，点击变成选对象">' + icon('pick') + '暂停点选</button></div>' +
      (m && m.retry ? '<button class="ghost sm" data-act="retry" title="回到这一张、这一关开始的地方，不必从头再玩">' + icon('retry') + '<span class="lbl">从这里重试</span></button>' : '') + '<span class="grow"></span>' +
      (c && c.length ? '<button class="chk' + (okN === c.length ? '' : ' bad') + '" data-act="menu" data-menu="checks" data-w="320" title="规则检查：模型按规则写的检查，不是真的玩">' + icon(okN === c.length ? 'check' : 'warn') + '<span class="lbl">规则检查 </span>' + okN + ' / ' + c.length + '</button>' : '');
    var tb = $('#tbar'), cf = conflict();
    if (p.trial) {
      tb.className = 'tbar on';
      tb.innerHTML = '<span class="tag amber">试改副本</span><span class="tnote">还没有写入草稿</span>' +
        '<div class="seg sm"><button class="' + (B.which === 'game' ? 'on' : '') + '" data-act="viewTrial" data-v="0">当前版 v' + p.versions.length + '</button><button class="' + (B.which === 'work' ? 'on' : '') + '" data-act="viewTrial" data-v="1">试改版</button></div>' +
        '<span class="grow"></span><button class="btn primary sm" data-act="adopt"' + (busy() ? ' disabled' : '') + '>采用这一版</button><button class="btn sm" data-act="drop"' + (busy() ? ' disabled' : '') + '>放弃</button>' +
        (cf ? '<div class="tconf">' + icon('warn') + '<span>AI 想把「' + esc(cf.name) + '」从 ' + cf.from + ' 改成 ' + cf.to + (cf.unit ? ' ' + esc(cf.unit) : '') + '，而你亲手调到了 ' + cf.mine + '。现在游戏里用的是你的值。</span>' +
          '<button class="btn sm" data-act="useAI" data-k="' + esc(cf.k) + '">改用 AI 的 ' + cf.to + '</button></div>' : '');
    } else { tb.className = 'tbar'; tb.innerHTML = ''; }
    var ge = $('#gerr');
    if (B.err) {
      ge.className = 'gerr on';
      ge.innerHTML = icon('warn') + '<div><b>游戏运行时出错了</b><span>' + esc(B.err.message) + '</span></div><button class="btn primary sm" data-act="fixErr"' + (busy() ? ' disabled' : '') + '>让 AI 修</button><button class="ghost sq" data-act="errClose">' + icon('x') + '</button>';
    } else { ge.className = 'gerr'; ge.innerHTML = ''; }
    $('#shint').innerHTML = B.stage === 'pick'
      ? '<b>暂停点选</b>　点一下选对象，同一处再点一下切换重叠的对象，能动的可以直接拖。Esc 回到试玩'
      : '<b>试玩</b>　直接在画面上玩' + (p.trial ? (B.which === 'work' ? '　·　现在玩的是试改版' : '　·　现在玩的是当前版') : '');
    fitPhone(); rPick();
  }
  App.MENUS.checks = function () {
    return '<div class="mhead">规则检查 · 在这一版另开的一份里跑的，不动你正在玩的这一局</div><ul class="chklist">' + (B.checks || []).map(function (c) {
      return '<li class="' + (c.ok ? 'ok' : 'bad') + '">' + icon(c.ok ? 'check' : 'x') + '<span>' + esc(c.name) + (c.ok ? '' : '：' + esc(c.err)) + '</span></li>';
    }).join('') + '</ul><div class="mfoot">这些检查是 AI 按这款游戏的规则写的，只证明行为正确。好不好玩，要你亲手玩了才知道。</div>';
  };

  /* 点选层 */
  function rPick() {
    var el = $('#pick'); if (!el) return;
    el.className = 'pick' + (B.stage === 'pick' ? ' on' : '');
    if (B.stage !== 'pick') { el.innerHTML = ''; return; }
    var h = '', sel = null, hov = null;
    B.objects.forEach(function (o) { if (o.id === B.sel) sel = o; if (o.id === B.hover) hov = o; });
    function box(o, cls, tag) {
      return '<div class="obox ' + cls + (o.y < 18 ? ' in' : '') + '" style="left:' + (o.x / W * 100) + '%;top:' + (o.y / H * 100) + '%;width:' + (o.w / W * 100) + '%;height:' + (o.h / H * 100) + '%"><span class="otag">' + tag + '</span></div>';
    }
    if (hov && (!sel || hov.id !== sel.id)) h += box(hov, 'hov', esc(hov.name));
    if (sel) {
      var big = sel.w > 300 && sel.h > 500;
      h += box(sel, 'sel' + (sel.movable ? ' mov' : ''), esc(sel.name) + (touched(sel.id) ? ' · 手改' : ''));
      var below = !big && sel.y + sel.h < 560, ty = big ? 86 : below ? (sel.y + sel.h) / H * 100 : sel.y / H * 100;
      h += '<div class="otool' + (below || big ? '' : ' up') + '" style="top:' + ty + '%">' +
        (B.selHits.length > 1 ? '<button data-act="cycle" title="同一处再点一下也可以切换">重叠 ' + (B.selAt + 1) + ' / ' + B.selHits.length + icon('chev') + '</button>' : '') +
        '<button class="tell" data-act="tellAI">' + icon('spark') + '告诉 AI 改这里</button></div>';
    }
    el.innerHTML = h;
  }
  function touched(id) { var h = hand(); return !!(h.offsets[id] || h.texts[id] != null); }
  function hits(pt) { return B.objects.filter(function (o) { return pt.x >= o.x && pt.x <= o.x + o.w && pt.y >= o.y && pt.y <= o.y + o.h; }).map(function (o) { return o.id; }); }
  function selectAt(pt) {
    var hs = hits(pt);
    if (!hs.length) { B.sel = null; B.selHits = []; }
    else {
      var same = B.sel && JSON.stringify(hs) === JSON.stringify(B.selHits);
      B.selAt = same ? (B.selAt + 1) % hs.length : 0; B.selHits = hs; B.sel = hs[B.selAt];
    }
    rPick(); rDock();
  }
  App.ACT.cycle = function () { B.selAt = (B.selAt + 1) % B.selHits.length; B.sel = B.selHits[B.selAt]; rPick(); rDock(); };
  function lastEvent() { var e = B.events[B.events.length - 1]; return e && e.data && e.data.text ? String(e.data.text) : ''; }
  App.ACT.tellAI = function () {
    var o = B.objects.filter(function (x) { return x.id === B.sel; })[0], t = lastEvent();
    B.ctx = { id: o.id, label: '「' + o.name + '」' + (t ? ' · 刚才：' + t : '') };
    rComposer(); $('#ask').focus();
  };
  function toDesign(e) { var r = $('#phone').getBoundingClientRect(); return { x: (e.clientX - r.left) * W / r.width, y: (e.clientY - r.top) * H / r.height }; }
  function bindPick() {
    var el = $('#pick'), drag = null;
    el.addEventListener('pointerdown', function (e) {
      if (e.target.closest('.otool')) return;
      var pt = toDesign(e), sel = B.objects.filter(function (o) { return o.id === B.sel; })[0];
      drag = { pt: pt, moved: false, obj: null };
      if (sel && sel.movable && pt.x >= sel.x && pt.x <= sel.x + sel.w && pt.y >= sel.y && pt.y <= sel.y + sel.h) {
        var l = hand().offsets[sel.id] || { dx: 0, dy: 0 };
        drag.obj = sel; drag.base = { dx: l.dx || 0, dy: l.dy || 0 }; drag.box = { x: sel.x, y: sel.y };
      }
      try { el.setPointerCapture(e.pointerId); } catch (err) { /* 合成事件没有指针可捕获 */ }
    });
    el.addEventListener('pointermove', function (e) {
      var pt = toDesign(e);
      if (drag) {
        var dx = pt.x - drag.pt.x, dy = pt.y - drag.pt.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
        if (drag.obj && drag.moved) {
          var o = {}; o[drag.obj.id] = { dx: Math.round(drag.base.dx + dx), dy: Math.round(drag.base.dy + dy) };
          post({ t: 'set', over: { offsets: o } });
          drag.obj.x = drag.box.x + dx; drag.obj.y = drag.box.y + dy; drag.cur = o[drag.obj.id]; rPick();
        }
        return;
      }
      if (e.target.closest('.otool')) return;
      var id = hits(pt)[0] || null;
      if (id !== B.hover) { B.hover = id; rPick(); }
    });
    el.addEventListener('pointerup', function () {
      if (!drag) return;
      var d = drag; drag = null;
      if (d.obj && d.moved && d.cur) {
        var o = {}; o[d.obj.id] = d.cur;
        saveHand({ offsets: o, note: '手调「' + d.obj.name + '」的位置' }).then(function () { post({ t: 'objects' }); });
      } else selectAt(d.pt);
    });
    el.addEventListener('pointerleave', function () { if (!drag && B.hover) { B.hover = null; rPick(); } });
  }

  /* ---------- 右栏：只在用到的时候出现 ---------- */
  function rDock() {
    var p = P(), el = $('#dock'), h = '';
    if (!dockOn()) { el.innerHTML = ''; return; }
    if (B.drawer) {
      h = '<div class="dhead"><b>' + (B.drawer === 'assets' ? '素材' : '版本') + '</b><span class="grow"></span><button class="ghost sq" data-act="drawer" data-d="" title="收起">' + icon('x') + '</button></div>' +
        '<div class="dscroll">' + (B.drawer === 'assets' ? assetsPane(p) : verPane(p)) + '</div>';
    } else {
      h = '<div class="dscroll">';
      if (B.stage === 'pick') h += B.sel ? selCard() : '<section class="blk"><h4>选中对象<em>暂停点选时才出现</em></h4><div class="empty">在画面上点一个对象。' + (B.objects.length ? '' : '这款游戏还没有登记可以点选的对象，可以让 AI 补上。') + '</div></section>';
      if (p.pins.length) {
        var kt = knownTools();
        h += '<section class="blk"><h4>留下的工具<em>从对话里固定过来的</em></h4><div class="itools">' + p.pins.map(function (id) {
          if (id.indexOf('p:') === 0) return paramBlock(id.slice(2), 'dock');
          var t = kt[id.slice(2)];
          return t ? toolBlock(t, 'dock') : '<div class="itool off"><span>' + esc(id.slice(2)) + ' · 找不到了</span><button class="lk" data-act="pin" data-id="' + esc(id) + '">移除</button></div>';
        }).join('') + '</div></section>';
      }
      h += '</div>';
    }
    el.innerHTML = h;
    setTimeout(pushState, 80);
  }
  function selCard() {
    var o = B.objects.filter(function (x) { return x.id === B.sel; })[0]; if (!o) return '';
    var h = hand(), l = h.offsets[o.id] || { dx: 0, dy: 0 }, body = '';
    if (o.text != null) body += '<label class="fld"><span>文字</span><input type="text" value="' + esc(h.texts[o.id] != null ? h.texts[o.id] : o.text) + '" maxlength="40" data-ch="objText"></label>';
    if (o.movable) body += '<div class="fld two"><span>位置</span><label>横 <input type="number" value="' + Math.round(l.dx || 0) + '" data-ch="objNum" data-ax="dx"></label><label>纵 <input type="number" value="' + Math.round(l.dy || 0) + '" data-ch="objNum" data-ax="dy"></label></div>' +
      '<div class="fnote">在画面上直接拖也可以。' + (touched(o.id) ? '这是你的手改，存在代码外面，AI 改别的地方时碰不到它。<button class="lk" data-act="objReset">回到原样</button>' : '') + '</div>';
    else body += '<div class="fnote">这个对象不能直接拖。它多半属于玩法规则，要改请点「告诉 AI 改这里」，要调的数值会在回复里给出。</div>';
    return '<section class="blk"><h4>选中对象<em>暂停点选时才出现</em></h4><div class="selname">' + esc(o.name) + (touched(o.id) ? '<span class="tag">手改</span>' : '') +
      (B.selHits.length > 1 ? '<i>这一处叠着 ' + B.selHits.length + ' 个对象</i>' : '') + '</div>' + body + '</section>';
  }
  function selObj() { return B.objects.filter(function (x) { return x.id === B.sel; })[0]; }
  App.CH.objText = function (el) {
    var o = selObj(), t = {}; t[o.id] = el.value;
    saveHand({ texts: t, note: '改「' + o.name + '」的文字' }).then(function () { post({ t: 'init', over: hand() }); post({ t: 'pause' }); post({ t: 'objects' }); });
  };
  App.CH.objNum = function (el) {
    var o = selObj(), l = Object.assign({ dx: 0, dy: 0 }, hand().offsets[o.id] || {}), m = {}; l[el.dataset.ax] = +el.value || 0; m[o.id] = l;
    saveHand({ offsets: m, note: '手调「' + o.name + '」的位置' }).then(function () { post({ t: 'init', over: hand() }); post({ t: 'pause' }); post({ t: 'objects' }); });
  };
  App.ACT.objReset = function () {
    var o = selObj(), a = {}, b = {}; a[o.id] = null; b[o.id] = null;
    saveHand({ offsets: a, texts: b, note: '「' + o.name + '」回到原样' }).then(function () { post({ t: 'init', over: hand() }); post({ t: 'pause' }); post({ t: 'objects' }); });
  };

  function assetsPane(p) {
    var h = '<section class="blk"><h4>这款游戏的素材<em>原件留在工程里</em></h4>';
    if (!p.assets.length) h += '<div class="empty">还没有素材。可以把自己的照片或视频交给 AI，标清是直接用还是只作参考。</div>';
    p.assets.forEach(function (a) {
      var url = '/p/' + encodeURIComponent(pid()) + '/素材/' + encodeURIComponent(a.name);
      h += '<div class="arow">' + (a.kind === 'image' ? '<img src="' + esc(url) + '" alt="">' : '<span class="aico">' + icon('file') + '</span>') +
        '<div class="ainfo"><b>' + esc(a.name) + '</b><span>' + App.fmtSize(a.size) + '</span>' +
        '<span class="seg xs"><button class="' + (a.use === 'direct' ? 'on' : '') + '" data-act="assetUse" data-n="' + esc(a.name) + '" data-v="direct">直接用原件</button><button class="' + (a.use === 'ref' ? 'on' : '') + '" data-act="assetUse" data-n="' + esc(a.name) + '" data-v="ref">仅供参考</button></span></div>' +
        '<button class="btn sm" data-act="assetRef" data-n="' + esc(a.name) + '">交给 AI</button></div>';
    });
    return h + '<button class="btn wide" data-act="benchPick">' + icon('plus') + '添加素材</button>' +
      '<div class="fnote">直接用原件：原样放进游戏，不重绘。仅供参考：AI 可以看，不会放进成品。</div></section>';
  }
  App.ACT.assetUse = function (el) { App.api('POST', App.pp(pid()) + '/asset-use', { name: el.dataset.n, use: el.dataset.v }).then(function (meta) { setP(meta); App.render(); }); };
  App.ACT.assetRef = function (el) {
    var a = P().assets.filter(function (x) { return x.name === el.dataset.n; })[0];
    if (!B.refs.some(function (r) { return r.name === a.name; })) B.refs.push({ name: a.name, use: a.use });
    rComposer(); $('#ask').focus();
  };
  function verPane(p) {
    var canUndo = p.versions.some(function (v) { return v.by === 'ai' && !v.undone && v.n > 1; });
    var h = '<section class="blk"><h4>全部版本<em>每次采用和手改都留着</em></h4>' +
      '<button class="btn wide" data-act="undoAI"' + (canUndo && !busy() ? '' : ' disabled') + '>' + icon('undo') + (canUndo ? '撤回 AI 最近一轮' : '没有可撤回的 AI 修改') + '</button>' +
      '<div class="fnote">只撤 AI 改的文件，你的手改留着。想整体回到某一版，用下面的「恢复整版」。</div><div class="vlist">';
    p.versions.slice().reverse().forEach(function (v, i) {
      var by = v.by === 'ai' ? 'AI' : v.by === 'me' ? '手改' : v.by === 'undo' ? '撤回' : v.by === 'import' ? '接手' : '恢复';
      h += '<div class="vrow' + (i === 0 ? ' cur' : '') + (v.undone ? ' undone' : '') + '"><div class="vh"><b>v' + v.n + '</b><span class="tag ' + v.by + '">' + by + '</span>' +
        (i === 0 ? '<i>当前</i>' : '<button class="lk" data-act="restore" data-n="' + v.n + '">恢复整版</button>') + '</div><div class="vn">' + esc(v.note) + (v.undone ? '（已撤回）' : '') + '</div><div class="vt">' + esc((v.at || '').slice(5, 16)) + '</div></div>';
    });
    return h + '</div></section>';
  }
  App.ACT.undoAI = function () { if (!busy()) act('undo'); };
  App.ACT.restore = function (el) {
    var n = +el.dataset.n;
    App.dialog({
      title: '整体恢复到 v' + n, body: '<p>草稿会整体回到 v' + n + ' 的样子，包括当时的手改。这一步本身也会存成新版本，随时可以再恢复回来。</p>',
      buttons: [{ label: '取消' }, { label: '恢复整版', primary: true, run: function () { act('restore', { n: n }); } }]
    });
  };
})();
