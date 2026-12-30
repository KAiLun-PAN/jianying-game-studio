/* 游戏工作室 · 界面的公共部分：状态、接口、顶栏、浮层、事件分发。 */
(function () {
  'use strict';
  var App = window.App = { ACT: {}, IN: {}, CH: {}, VIEWS: {}, MENUS: {} };
  App.S = { view: 'home', pid: null, P: null, status: null, projects: [], home: { text: '', files: [] } };
  App.ui = { theme: localStorage.getItem('studio-theme') || 'dark', menu: null, dialog: null, toast: null };

  var $ = App.$ = function (s, r) { return (r || document).querySelector(s); };
  App.$$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = App.esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  };

  App.icon = function (n) {
    var P = {
      back: 'M15 5l-7 7 7 7', play: 'M8 5v14l11-7z', pick: 'M5 3l5 16 2.5-6.5L19 10z', retry: 'M4 12a8 8 0 1 0 2.6-5.9M4 4v5h5',
      send: 'M12 19V5M5 12l7-7 7 7', plus: 'M12 5v14M5 12h14', check: 'M5 12.5l4.5 4.5L19 7.5', x: 'M6 6l12 12M18 6L6 18',
      warn: 'M12 4l9 16H3zM12 10v5M12 17.6v.4', chev: 'M9 6l6 6-6 6', down: 'M6 9l6 6 6-6', stop: 'M7 7h10v10H7z',
      sun: 'M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6L4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z',
      lock: 'M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z', layers: 'M12 4l9 5-9 5-9-5zM3 14l9 5 9-5', undo: 'M9 7L4 12l5 5M4 12h10a6 6 0 0 1 0 12',
      spark: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z', pin: 'M9 4h6l-1 6 3 3v2H7v-2l3-3zM12 15v5',
      image: 'M4 5h16v14H4zM4 15l4-4 4 4 3-3 5 5M9 9.5h.01', file: 'M7 3h7l4 4v14H7zM14 3v4h4'
    };
    var fill = n === 'play' || n === 'spark' || n === 'pick' || n === 'stop';
    return '<svg class="ic" viewBox="0 0 24 24" fill="' + (fill ? 'currentColor' : 'none') + '" stroke="' + (fill ? 'none' : 'currentColor') +
      '" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' + P[n] + '"/></svg>';
  };
  var icon = App.icon;

  /* ---------- 接口 ---------- */
  App.api = function (method, path, body, raw) {
    var opt = { method: method, headers: { 'X-Studio': '1' } };
    if (raw) opt.body = raw;
    else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
    return fetch(path, opt).then(function (r) {
      return r.json().then(function (d) {
        if (!r.ok || (d && d.error && Object.keys(d).length === 1)) throw new Error((d && d.error) || ('HTTP ' + r.status));
        return d;
      });
    }).catch(function (e) { App.toast(String(e.message || e)); throw e; });
  };
  App.pp = function (pid) { return '/api/project/' + encodeURIComponent(pid); };
  App.refreshStatus = function (force) {
    return App.api('GET', '/api/status' + (force ? '?force=1' : '')).then(function (st) { App.S.status = st; return st; });
  };
  App.fmtSize = function (n) { return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; };

  /* ---------- 顶栏 ---------- */
  var PROVIDER = { 'claude-code': 'Claude Code', openai: '通用 API', custom: '自定义接入', fake: '测试代理' };
  function renderBar() {
    var S = App.S, P = S.P, st = S.status || {}, h;
    var theme = '<button class="ghost sq" title="深色 / 浅色" data-act="theme">' + icon('sun') + '</button>';
    var prov = '<span class="pill ' + (st.ready ? 'origin' : 'amber') + '" title="' + esc(st.detail || '') + '">' + esc(PROVIDER[st.provider] || st.provider || '') + (st.ready ? '' : ' · 还不能用') + '</span>';
    var lib = '<button class="btn sm" data-act="go" data-to="skills" title="游戏创作的专业方法，AI 按需读取">技能库' + (st.guides ? ' ' + st.guides.length : '') + '</button>';
    if (S.view === 'skills') {
      h = '<button class="ghost sq" title="回去" data-act="skillsBack">' + icon('back') + '</button><div class="pname">技能库</div><span class="grow"></span>' + prov + theme;
    } else if (S.view === 'bench' && P) {
      var building = !P.versions.length;
      h = '<button class="ghost sq" title="回到首页" data-act="go" data-to="home">' + icon('back') + '</button><div class="pname">' + esc(P.name) + '</div>' +
        (building ? '<span class="pill origin">还没有第一局</span>' : '') + '<span class="grow"></span>' +
        (building ? '' : '<button class="btn sm" data-act="drawer" data-d="assets">素材' + (P.assets.length ? ' ' + P.assets.length : '') + '</button>' +
          '<button class="btn sm" data-act="drawer" data-d="ver">版本 v' + P.versions.length + '</button>') + lib + prov + theme;
    } else {
      h = '<div class="brand"><span class="mark"></span><b>剪映</b><i>游戏工作室</i><em>本地版</em></div><span class="grow"></span>' + lib + prov + theme;
    }
    $('#bar').innerHTML = h;
  }
  App.renderBar = renderBar;

  /* ---------- 路由 ---------- */
  App.render = function () {
    var S = App.S, v = $('#view'), key = S.view === 'bench' ? 'bench:' + S.pid : S.view;
    document.documentElement.setAttribute('data-theme', App.ui.theme);
    renderBar();
    if (v.getAttribute('data-view') !== key) {
      if (App.VIEWS[v.getAttribute('data-kind')] && App.VIEWS[v.getAttribute('data-kind')].leave) App.VIEWS[v.getAttribute('data-kind')].leave();
      v.innerHTML = ''; v.setAttribute('data-view', key); v.setAttribute('data-kind', S.view); v.scrollTop = 0;
      App.VIEWS[S.view].mount(v);
    }
    App.VIEWS[S.view].update(v);
    renderLayer();
  };
  App.go = function (view, pid) {
    var S = App.S;
    App.ui.menu = null;
    if (view === 'bench') {
      return App.api('GET', App.pp(pid)).then(function (P) { S.view = 'bench'; S.pid = pid; S.P = P; history.replaceState(null, '', '#' + encodeURIComponent(pid)); App.render(); });
    }
    if (view === 'skills') {
      if (S.view !== 'skills') S.back = S.view === 'bench' ? S.pid : null;
      S.view = 'skills';
      return App.loadSkills().then(App.render);
    }
    S.view = 'home'; S.pid = null; S.P = null; history.replaceState(null, '', '#');
    return App.api('GET', '/api/projects').then(function (d) { S.projects = d.projects; App.render(); });
  };
  App.ACT.go = function (el) { App.go(el.dataset.to, el.dataset.id); };
  App.ACT.skillsBack = function () { App.refreshStatus().then(function () { if (App.S.back) App.go('bench', App.S.back); else App.go('home'); }); };
  App.ACT.theme = function () { App.ui.theme = App.ui.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('studio-theme', App.ui.theme); App.render(); if (App.themeChanged) App.themeChanged(); };

  /* ---------- 浮层 ---------- */
  function renderLayer() {
    var L = $('#layer'), h = '', d = App.ui.dialog, m = App.ui.menu;
    if (d) {
      h += '<div class="scrim" data-act="dlgClose"></div><div class="dialog"><h3>' + esc(d.title) + '</h3><div class="dbody">' + d.body + '</div><div class="dbtns">' +
        d.buttons.map(function (b, i) { return '<button class="btn' + (b.primary ? ' primary' : '') + '" data-act="dlgBtn" data-i="' + i + '">' + esc(b.label) + '</button>'; }).join('') + '</div></div>';
    }
    if (m) h += '<div class="menu" style="left:' + m.x + 'px;top:' + m.y + 'px;' + (m.w ? 'width:' + m.w + 'px' : '') + '">' + App.MENUS[m.kind](m) + '</div>';
    if (App.ui.toast) h += '<div class="toast">' + esc(App.ui.toast) + '</div>';
    L.innerHTML = h;
    if (m && m.up) { var box = $('.menu'); box.style.top = Math.max(8, m.top - box.offsetHeight - 6) + 'px'; }      /* 往上开的菜单，每次重画都要重新摆 */
  }
  App.renderLayer = renderLayer;
  App.dialog = function (d) { App.ui.dialog = d; renderLayer(); };
  App.ACT.dlgClose = function () { App.ui.dialog = null; renderLayer(); };
  App.ACT.dlgBtn = function (el) { var b = App.ui.dialog.buttons[+el.dataset.i]; App.ui.dialog = null; renderLayer(); if (b.run) b.run(); };
  App.toast = function (t) {
    App.ui.toast = t; renderLayer();
    clearTimeout(App._tt); App._tt = setTimeout(function () { App.ui.toast = null; renderLayer(); }, 3200);
  };
  App.ACT.menu = function (el) {
    var r = el.getBoundingClientRect(), kind = el.dataset.menu;
    if (App.ui.menu && App.ui.menu.kind === kind) { App.ui.menu = null; renderLayer(); return; }
    var w = +el.dataset.w || 240;
    App.ui.menu = { kind: kind, x: Math.max(8, Math.min(window.innerWidth - w - 8, el.dataset.align === 'left' ? r.left : r.right - w)), y: r.bottom + 6, w: w, up: !!el.dataset.up, top: r.top };
    renderLayer();
  };
  App.ACT.copy = function (el) {
    var t = el.dataset.text || '';
    (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { App.toast('已复制'); }, function () { App.toast('复制不了，请手动选中'); });
  };

  /* ---------- 事件分发 ---------- */
  document.addEventListener('click', function (e) {
    var el = e.target.closest('[data-act]');
    if (!el) { if (App.ui.menu && !e.target.closest('.menu')) { App.ui.menu = null; renderLayer(); } return; }
    if (el.disabled) return;
    if (App.ui.menu && el.dataset.act !== 'menu' && !e.target.closest('.menu')) { App.ui.menu = null; renderLayer(); }
    var fn = App.ACT[el.dataset.act]; if (fn) fn(el, e);
  });
  document.addEventListener('input', function (e) { var el = e.target.closest('[data-in]'); if (el && App.IN[el.dataset.in]) App.IN[el.dataset.in](el, e); });
  document.addEventListener('change', function (e) { var el = e.target.closest('[data-ch]'); if (el && App.CH[el.dataset.ch]) App.CH[el.dataset.ch](el, e); });
  document.addEventListener('keydown', function (e) {
    var tag = (e.target.tagName || '').toLowerCase(), typing = tag === 'textarea' || tag === 'input';
    if (e.key === 'Escape') {
      if (App.ui.dialog) { App.ui.dialog = null; renderLayer(); return; }
      if (App.ui.menu) { App.ui.menu = null; renderLayer(); return; }
      if (App.escape) App.escape();
    }
    if (typing && e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.target.dataset.enter) { e.preventDefault(); App.ACT[e.target.dataset.enter](e.target, e); }
  });

  /* ---------- 首页 ---------- */
  function statusCard(st) {
    if (st && st.ready && st.play && !st.play.ready) return '<div class="scard"><h3>' + icon('warn') + 'AI 还不能自己打开游戏试玩</h3><p>' + esc(st.play.detail || '') + '</p></div>';
    if (!st || st.ready) return '';
    return '<div class="scard"><h3>' + icon('warn') + esc(st.detail || '模型还没有接好') + '</h3><p>' + esc(st.help || '') + '</p>' +
      (st.command ? '<div class="cmd"><code>' + esc(st.command) + '</code><button class="btn sm" data-act="copy" data-text="' + esc(st.command) + '">复制</button></div>' : '') +
      '<div class="srow"><button class="btn sm" data-act="recheck">我弄好了，再检查一次</button><span class="dim">工程和界面现在就能看，做游戏和改游戏要等模型接好。</span></div></div>';
  }
  App.statusCard = statusCard;
  App.ACT.recheck = function () { App.refreshStatus(true).then(function (st) { App.toast(st.ready ? '可以用了' : (st.detail || '还不行')); App.render(); }); };

  var EX = ['让大家等月亮经过取景圈再按快门，越靠近圆心分数越高', '让粉丝猜猫会从哪只箱子里出来', '帮我想想这张照片能怎么玩'];
  App.VIEWS.home = {
    mount: function (v) {
      v.innerHTML = '<div class="page" id="home"></div><input type="file" id="hfile" multiple hidden data-ch="homeFiles">';
      v.addEventListener('dragover', function (e) { if (App.S.view === 'home') e.preventDefault(); });
      v.addEventListener('drop', function (e) { if (App.S.view !== 'home') return; e.preventDefault(); addFiles(e.dataTransfer.files); });
    },
    update: function () {
      var S = App.S, st = S.status || {}, h;
      h = '<h1>今天想做一局什么</h1><p class="lead">说一句话，或者带上自己的照片和视频。不用先选游戏类型，也不用写规则。</p>' + statusCard(st) +
        '<div class="hbox"><div class="refs">' + S.home.files.map(function (f, i) {
          return '<span class="ref big">' + icon(/^image/.test(f.file.type) ? 'image' : 'file') + '<span><b>' + esc(f.file.name) + '</b>' +
            '<span class="seg xs"><button class="' + (f.use === 'direct' ? 'on' : '') + '" data-act="homeUse" data-i="' + i + '" data-v="direct">直接用原件</button><button class="' + (f.use === 'ref' ? 'on' : '') + '" data-act="homeUse" data-i="' + i + '" data-v="ref">仅供参考</button></span></span>' +
            '<button data-act="homeDrop" data-i="' + i + '">' + icon('x') + '</button></span>';
        }).join('') + '</div>' +
        '<textarea id="htext" rows="2" placeholder="比如：让粉丝猜猫会从哪只箱子里出来" data-in="homeText" data-enter="homeStart">' + esc(S.home.text) + '</textarea>' +
        '<div class="crow"><button class="ghost sm" data-act="homePick">' + icon('plus') + '添加素材</button><span class="dim">也可以把文件拖进来</span><span class="grow"></span>' +
        '<button class="btn primary" data-act="homeStart"' + (S.starting ? ' disabled' : '') + '>' + (S.starting ? '正在建工程' : '开始做') + '</button></div></div>' +
        '<div class="exs"><span class="dim">可以这样说</span>' + EX.map(function (x) { return '<button class="chip" data-act="homeFill" data-arg="' + esc(x) + '">' + esc(x) + '</button>'; }).join('') + '</div>' +
        '<div class="takeover"><span class="dim">已经有一款游戏？</span><input id="hfrom" type="text" placeholder="把游戏文件夹的路径贴在这里，里面要有 index.html" data-in="homeFrom" value="' + esc(S.home.from || '') + '">' +
        '<button class="btn sm" data-act="homeImport"' + (S.starting ? ' disabled' : '') + '>接手这款游戏</button></div>' +
        '<h2>继续创作<em>回到上次停下的地方</em></h2>';
      if (S.projects.length) h += '<div class="rows">' + S.projects.map(function (p) {
        return '<button class="row prow" data-act="go" data-to="bench" data-id="' + esc(p.id) + '"><div class="rmain"><b>' + esc(p.name) + '</b><span>' + esc(p.note) + '</span></div>' +
          '<div class="rside">' + (p.trial ? '<i class="st amber">有一份没采用的试改</i>' : '') + '<i>' + (p.versions ? p.versions + ' 个版本' : '还没有第一局') + '</i><i>' + esc((p.updated || '').slice(5, 16)) + '</i></div></button>';
      }).join('') + '</div>';
      else h += '<div class="empty wide">还没有工程。上面说一句话就能开始。</div>';
      h += '<p class="foot">工程存放在 ' + esc(st.projects || '') + '。每款游戏一个文件夹，里面是当前版、试改副本和全部历史版本。</p>';
      $('#home').innerHTML = h;
    }
  };
  function addFiles(list) {
    Array.prototype.forEach.call(list || [], function (f) { App.S.home.files.push({ file: f, use: 'direct' }); });
    App.render();
  }
  App.IN.homeText = function (el) { App.S.home.text = el.value; };
  App.IN.homeFrom = function (el) { App.S.home.from = el.value; };
  App.ACT.homeImport = function () {
    var S = App.S, from = (S.home.from || '').trim();
    if (!from) { App.toast('先贴上游戏文件夹的路径'); return; }
    S.starting = true; App.render();
    App.api('POST', '/api/projects', { from: from }).then(function (P) {
      S.home = { text: '', files: [] }; S.starting = false;
      return App.go('bench', P.id);
    }).catch(function () { S.starting = false; App.render(); });
  };
  App.ACT.homeFill = function (el) { App.S.home.text = el.dataset.arg; App.render(); $('#htext').focus(); };
  App.ACT.homePick = function () { $('#hfile').click(); };
  App.CH.homeFiles = function (el) { addFiles(el.files); el.value = ''; };
  App.ACT.homeUse = function (el) { App.S.home.files[+el.dataset.i].use = el.dataset.v; App.render(); };
  App.ACT.homeDrop = function (el) { App.S.home.files.splice(+el.dataset.i, 1); App.render(); };
  App.upload = function (pid, file, use) {
    return App.api('POST', App.pp(pid) + '/assets?name=' + encodeURIComponent(file.name) + '&use=' + use, undefined, file);
  };
  App.ACT.homeStart = function () {
    var S = App.S, text = S.home.text.trim(), files = S.home.files.slice();
    if (!text && !files.length) { App.toast('说一句话，或者加一份素材'); return; }
    if (!text) text = '帮我想想这些素材能怎么玩，直接做一局给我试';
    if (S.status && !S.status.ready) { App.toast('模型还没有接好：' + (S.status.detail || '')); return; }
    S.starting = true; App.render();
    App.api('POST', '/api/projects', { text: text }).then(function (P) {
      var chain = Promise.resolve(), refs = [];
      files.forEach(function (f) {
        chain = chain.then(function () { return App.upload(P.id, f.file, f.use); })
          .then(function (meta) { refs.push({ name: meta.assets[meta.assets.length - 1].name, use: f.use }); });   /* 用服务端存下来的文件名 */
      });
      return chain.then(function () {
        S.home = { text: '', files: [] }; S.starting = false;
        return App.go('bench', P.id).then(function () { App.sendChat(text, refs); });
      });
    }).catch(function () { S.starting = false; App.render(); });
  };

  App.boot = function () {
    App.refreshStatus().then(function () {
      var pid = decodeURIComponent((location.hash || '').slice(1));
      if (pid) App.go('bench', pid).catch(function () { App.go('home'); }); else App.go('home');
    });
  };
})();
