/* 游戏工作室 · 技能库：看得见的一整库创作技能。官方的和自己上传的，分门别类，可以开关，可以给某一款游戏指定必读。 */
(function () {
  'use strict';
  var App = window.App, $ = App.$, esc = App.esc, icon = App.icon;
  var K = App.K = { list: [], dir: '', mode: 'all', open: null, card: null, q: '', loaded: false };

  App.loadSkills = function () {
    return App.api('GET', '/api/skills').then(function (d) { K.list = d.skills; K.dir = d.dir; K.mode = d.mode; K.loaded = true; return d; });
  };

  /* 够用的 Markdown：标题、列表、表格、引用、粗体、行内代码、代码块 */
  function inline(s) {
    return esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
  }
  function md(text) {
    var L = String(text || '').replace(/^---\s*\n[\s\S]*?\n---\s*\n/, '').split('\n'), h = '', i = 0, para = [];
    function flush() { if (para.length) { h += '<p>' + inline(para.join(' ')) + '</p>'; para = []; } }
    while (i < L.length) {
      var s = L[i], t = s.trim();
      if (/^```/.test(t)) { flush(); var code = []; i++; while (i < L.length && !/^```/.test(L[i].trim())) code.push(L[i++]); i++; h += '<pre>' + esc(code.join('\n')) + '</pre>'; continue; }
      if (!t) { flush(); i++; continue; }
      var m = /^(#{1,4})\s+(.*)$/.exec(t);
      if (m) { flush(); h += '<h' + (m[1].length + 1) + '>' + inline(m[2]) + '</h' + (m[1].length + 1) + '>'; i++; continue; }
      if (/^\|/.test(t)) {
        flush(); var rows = [];
        while (i < L.length && /^\|/.test(L[i].trim())) { rows.push(L[i].trim().replace(/^\||\|$/g, '').split('|').map(function (c) { return c.trim(); })); i++; }
        rows = rows.filter(function (r) { return !r.every(function (c) { return /^:?-+:?$/.test(c); }); });
        h += '<table>' + rows.map(function (r, k) { return '<tr>' + r.map(function (c) { return (k ? '<td>' : '<th>') + inline(c) + (k ? '</td>' : '</th>'); }).join('') + '</tr>'; }).join('') + '</table>';
        continue;
      }
      if (/^>/.test(t)) { flush(); h += '<blockquote>' + inline(t.replace(/^>\s?/, '')) + '</blockquote>'; i++; continue; }
      if (/^(-|\d+\.)\s+/.test(t)) {
        flush(); var ord = /^\d+\./.test(t), items = [];
        while (i < L.length && /^\s*(-|\d+\.)\s+/.test(L[i])) { items.push(L[i].replace(/^\s*(-|\d+\.)\s+/, '')); i++; }
        h += (ord ? '<ol>' : '<ul>') + items.map(function (x) { return '<li>' + inline(x) + '</li>'; }).join('') + (ord ? '</ol>' : '</ul>');
        continue;
      }
      para.push(t); i++;
    }
    flush();
    return h;
  }
  App.md = md;

  function cats(list) { var c = []; list.forEach(function (g) { if (c.indexOf(g.cat) < 0) c.push(g.cat); }); return c; }
  function badge(g) { return '<span class="tag ' + (g.src === 'mine' ? 'me' : g.origin === '自研' ? 'ai' : '') + '">' + esc(g.src === 'mine' ? '我的' : g.origin) + '</span>'; }

  App.VIEWS.skills = {
    mount: function (v) {
      v.innerHTML = '<div class="skills"><aside class="sklist" id="sklist"></aside><section class="skread" id="skread"></section></div>' +
        '<input type="file" id="skfile" accept=".md,.txt,text/markdown,text/plain" multiple hidden data-ch="skillFiles">';
      v.addEventListener('dragover', function (e) { if (App.S.view === 'skills') e.preventDefault(); });
      v.addEventListener('drop', function (e) { if (App.S.view !== 'skills') return; e.preventDefault(); upload(e.dataTransfer.files); });
    },
    update: function () { $('.skills').classList.toggle('reading', !!K.card); rList(); rRead(); }
  };

  function rList() {
    var q = K.q.trim().toLowerCase(), list = K.list.filter(function (g) { return !q || (g.title + g.when + g.cat + g.name).toLowerCase().indexOf(q) >= 0; });
    var on = K.list.filter(function (g) { return g.on; }).length, mine = K.list.filter(function (g) { return g.src === 'mine'; }).length;
    var h = '<div class="skhead"><h1>技能库</h1><p class="lead">游戏创作的专业方法，一页一个主题。AI 手里只有这份目录，用到哪一份才读哪一份。你可以关掉不想用的，上传自己的，也可以在做某一款游戏时指定它必读的。</p>' +
      (K.mode !== 'all' ? '<p class="sknote">' + icon('warn') + (K.mode === 'none' ? '现在的配置不给 AI 任何技能（guides: none）。' : K.mode === 'core' ? '现在的配置只给 AI 四份核心技能（guides: core）。' : K.mode === 'methods' ? '现在的配置只给 AI「通用方法」这一类（guides: methods）。' : '现在的配置只给 AI 其中一部分技能。') + '</p>' : '') +
      '<div class="skbar"><input type="text" placeholder="搜一下" value="' + esc(K.q) + '" data-in="skillQ"><button class="btn sm" data-act="skillPick">' + icon('plus') + '上传我的技能</button></div>' +
      '<p class="dim skcount">共 ' + K.list.length + ' 份，开着 ' + on + ' 份' + (mine ? '，其中我的 ' + mine + ' 份' : '') + '。也可以把 .md 文件拖进来。</p></div>';
    cats(list).forEach(function (c) {
      var rows = list.filter(function (g) { return g.cat === c; });
      h += '<h2>' + esc(c) + '<em>' + rows.length + ' 份</em></h2><div class="skrows">' + rows.map(function (g) {
        return '<div class="skcard' + (K.open === g.name ? ' cur' : '') + (g.on ? '' : ' off') + '"><button class="skmain" data-act="skillOpen" data-n="' + esc(g.name) + '"><b>' + esc(g.title) + badge(g) + '</b><span>' + esc(g.when) + '</span></button>' +
          '<button class="sw' + (g.on ? ' on' : '') + '" data-act="skillToggle" data-n="' + esc(g.name) + '" title="' + (g.on ? '开着：AI 的目录里有它。点一下关掉' : '关着：AI 看不到它。点一下打开') + '"><i></i></button></div>';
      }).join('') + '</div>';
    });
    if (!list.length) h += '<div class="empty wide">没有找到。</div>';
    var el = $('#sklist'), keep = el.scrollTop, focus = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.in === 'skillQ';
    el.innerHTML = h; el.scrollTop = keep;
    if (focus) { var inp = $('[data-in="skillQ"]'); inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
  }
  function rRead() {
    var g = K.card, el = $('#skread');
    if (!g) { el.innerHTML = '<div class="empty wide">点左边的一份，看它的全文。</div>'; return; }
    el.innerHTML = '<div class="skdoc"><div class="skmeta"><button class="btn sm skback" data-act="skillClose">' + icon('back') + '返回列表</button>' + badge(g) + '<span class="dim">' + esc(g.cat) + ' · ' + g.size + ' 字 · 名字 ' + esc(g.name) + '</span><span class="grow"></span>' +
      (g.src === 'mine' ? '<button class="btn sm" data-act="skillDelete" data-n="' + esc(g.name) + '">删除</button>' : '') + '</div>' + md(g.text) + '</div>';
    el.scrollTop = 0;
  }
  App.IN.skillQ = function (el) { K.q = el.value; rList(); };
  App.ACT.skillOpen = function (el) {
    K.open = el.dataset.n;
    App.api('GET', '/api/skills/' + encodeURIComponent(K.open)).then(function (g) { K.card = g; App.render(); });
  };
  App.ACT.skillClose = function () { K.card = null; K.open = null; App.render(); };
  App.ACT.skillToggle = function (el) {
    var g = K.list.filter(function (x) { return x.name === el.dataset.n; })[0];
    App.api('POST', '/api/skills/' + encodeURIComponent(g.name) + '/toggle', { on: !g.on }).then(function (d) { K.list = d.skills; rList(); App.refreshStatus(); });
  };
  App.ACT.skillDelete = function (el) {
    var n = el.dataset.n;
    App.dialog({ title: '删除这份技能', body: '<p>只删除你上传的这一份文件，删了就找不回来了。</p>', buttons: [{ label: '取消' }, { label: '删除', primary: true, run: function () {
      App.api('POST', '/api/skills/' + encodeURIComponent(n) + '/delete', {}).then(function (d) { K.list = d.skills; K.open = null; K.card = null; App.render(); });
    } }] });
  };
  App.ACT.skillPick = function () { $('#skfile').click(); };
  App.CH.skillFiles = function (el) { upload(el.files); el.value = ''; };
  function upload(files) {
    var chain = Promise.resolve(), last = null;
    Array.prototype.forEach.call(files || [], function (f) {
      chain = chain.then(function () { return App.api('POST', '/api/skills?name=' + encodeURIComponent(f.name), undefined, f); }).then(function (g) { last = g; }, function () { /* 已经提示过 */ });
    });
    chain.then(App.loadSkills).then(function () {
      if (last) { K.open = last.name; App.toast('收下了「' + last.title + '」，放在「' + last.cat + '」里'); return App.api('GET', '/api/skills/' + encodeURIComponent(last.name)).then(function (g) { K.card = g; }); }
    }).then(App.render);
  }

  /* 工作台里：给这一款游戏指定必读的技能 */
  App.MENUS.skills = function () {
    var P = App.S.P, pin = (P && P.skills) || [], list = K.list.filter(function (g) { return g.on; }), h;
    h = '<div class="mhead">这款游戏必读的技能 · AI 每次开工前先读这几份</div><div class="skmenu">';
    cats(list).forEach(function (c) {
      h += '<div class="mcat">' + esc(c) + '</div>' + list.filter(function (g) { return g.cat === c; }).map(function (g) {
        var on = pin.indexOf(g.name) >= 0;
        return '<button class="mrow' + (on ? ' on' : '') + '" data-act="skillPin" data-n="' + esc(g.name) + '" title="' + esc(g.when) + '">' + (on ? icon('check') : '<span class="nochk"></span>') + '<span>' + esc(g.title) + '</span></button>';
      }).join('');
    });
    return h + '</div><div class="mfoot"><span class="dim">不指定也行，AI 会按你的话自己挑。</span><button class="lk" data-act="go" data-to="skills">打开技能库</button></div>';
  };
  App.ACT.skillPin = function (el) {
    var P = App.S.P, pin = (P.skills || []).slice(), n = el.dataset.n, i = pin.indexOf(n);
    if (i >= 0) pin.splice(i, 1); else pin.push(n);
    P.skills = pin; App.renderLayer();
    App.api('POST', App.pp(App.S.pid) + '/state', { skills: pin }).then(function (meta) { App.S.P.skills = meta.skills || []; App.render(); });
  };
})();
