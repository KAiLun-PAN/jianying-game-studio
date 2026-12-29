/* 测试用的样例游戏：等月亮经过取景圈，按快门。
   它由 tests/ 里的假代理写进工程，用来验证工作室本身，不代表真实模型的产出。 */
const P = Studio.params({
  span: { name: '单程时长', value: 1400, min: 800, max: 3200, step: 100, unit: '毫秒', note: '月亮走一趟要多久，越大越容易' },
  amp: { name: '摆幅', value: 138, min: 65, max: 138, step: 1, unit: '格', note: '月亮离圆心最远走多远' }
});
const CX = 195, CY = 280;
const TITLE = '月亮入镜';
const S = { t: 0, aim: true, round: 1, best: 0, last: null, flash: 0, recent: [] };

const pos = t => CX - P.amp * Math.cos(t * Math.PI / P.span);
const scoreAt = x => Math.max(0, Math.round(100 - Math.abs(x - CX) * 10 / 23));
const lateBy = t => { let d = (((t - P.span / 2) % P.span) + P.span) % P.span; if (d > P.span / 2) d -= P.span; return Math.round(d); };

function shoot() {
  if (S.aim) {
    const x = pos(S.t), sc = scoreAt(x), late = lateBy(S.t);
    S.last = { x, score: sc, late }; S.aim = false; S.flash = 0.15;
    S.best = Math.max(S.best, sc); S.recent.push(sc); if (S.recent.length > 3) S.recent.shift();
    Studio.event('shot', { score: sc, late, text: `第 ${S.round} 张，${late === 0 ? '按得正好' : (late < 0 ? '按早了 ' : '按晚了 ') + Math.abs(late) + ' 毫秒'}，得 ${sc} 分` });
  } else if (S.flash <= 0) {
    S.aim = true; S.t = 0; S.round++; S.last = null;
    Studio.checkpoint(`第 ${S.round} 张`);
  }
}

const off = id => Studio.offset(id);
Studio.object('bg', { name: '背景', kind: 'image', bounds: () => ({ x: 0, y: 0, w: 390, h: 700 }) });
Studio.object('finder', { name: '取景圈', kind: 'rule', bounds: () => ({ x: CX - 60, y: CY - 60, w: 120, h: 120 }) });
Studio.object('moon', { name: '月亮', kind: 'sprite', bounds: () => { const x = S.aim || !S.last ? pos(S.t) : S.last.x; return { x: x - 34, y: CY - 34, w: 68, h: 68 }; } });
Studio.object('shutter', { name: '快门', kind: 'button', movable: true, bounds: () => ({ x: CX - 47 + off('shutter').dx, y: 537 + off('shutter').dy, w: 94, h: 94 }) });
Studio.object('caption', { name: '提示与结果文案', kind: 'text', movable: true, bounds: () => ({ x: 60 + off('caption').dx, y: 494 + off('caption').dy, w: 270, h: 28 }) });
Studio.object('title', { name: '标题', kind: 'text', text: TITLE, movable: true, bounds: () => ({ x: 85 + off('title').dx, y: 48 + off('title').dy, w: 220, h: 46 }) });

Studio.state({ save: () => JSON.parse(JSON.stringify(S)), load: s => Object.assign(S, s) });
Studio.check('对准圆心按下，得 100 分', () => scoreAt(CX) === 100);
Studio.check('偏 23 格得 90 分，偏 46 格得 80 分', () => scoreAt(CX + 23) === 90 && scoreAt(CX + 46) === 80);
Studio.check('月亮会经过圆心', () => Math.abs(pos(P.span / 2) - CX) < 0.001);
Studio.check('再点一下，回到取景，开始下一张', () => {
  const keep = JSON.stringify(S); S.aim = true; S.t = P.span / 2; S.flash = 0; shoot(); const hit = S.last.score === 100; S.flash = 0; shoot();
  const ok = hit && S.aim && S.last === null; Object.assign(S, JSON.parse(keep)); return ok;
});

const stars = []; { let s = 11; const r = () => (s = (s * 16807) % 2147483647) / 2147483647; for (let i = 0; i < 90; i++) stars.push([r() * 390, r() * 380, 0.5 + r() * 0.9, 0.25 + r() * 0.6]); }

function label(c, text, x, y, size, color, weight) { c.font = `${weight} ${size}px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillStyle = color; c.fillText(text, x, y); }

Studio.run({
  update(dt) { if (S.aim) S.t += dt * 1000; if (S.flash > 0) S.flash = Math.max(0, S.flash - dt); },
  tap() { shoot(); },
  draw(c) {
    let g = c.createLinearGradient(0, 0, 0, 700); g.addColorStop(0, '#040b1f'); g.addColorStop(0.56, '#10284f'); g.addColorStop(0.565, '#0b1c3a'); g.addColorStop(1, '#030816');
    c.fillStyle = g; c.fillRect(0, 0, 390, 700);
    stars.forEach(s => { c.fillStyle = `rgba(255,255,255,${s[3]})`; c.beginPath(); c.arc(s[0], s[1], s[2], 0, 7); c.fill(); });
    c.fillStyle = '#0a1930'; c.beginPath(); c.moveTo(0, 396); [[40, 372], [86, 388], [140, 352], [196, 384], [250, 362], [310, 386], [352, 368], [390, 392], [390, 402], [0, 402]].forEach(p => c.lineTo(p[0], p[1])); c.fill();

    const x = S.aim || !S.last ? pos(S.t) : S.last.x;
    g = c.createRadialGradient(x, CY, 20, x, CY, 70); g.addColorStop(0, 'rgba(255,244,205,.42)'); g.addColorStop(1, 'rgba(255,244,205,0)');
    c.fillStyle = g; c.beginPath(); c.arc(x, CY, 70, 0, 7); c.fill();
    g = c.createRadialGradient(x - 9, CY - 10, 4, x, CY, 30); g.addColorStop(0, '#fffdf0'); g.addColorStop(1, '#f6dfa6');
    c.fillStyle = g; c.beginPath(); c.arc(x, CY, 30, 0, 7); c.fill();

    c.lineCap = 'round'; c.strokeStyle = '#fff5da'; c.lineWidth = 2.1;
    for (let i = 0; i < 4; i++) { const a = Math.PI * i / 2; c.beginPath(); c.arc(CX, CY, 52, a + 0.24, a + Math.PI / 2 - 0.24); c.stroke(); }
    c.strokeStyle = 'rgba(255,248,217,.66)'; c.lineWidth = 1.2; c.beginPath(); c.arc(CX, CY, 39, 0, 7); c.stroke();
    if (S.aim && scoreAt(x) >= 90) { c.strokeStyle = '#fff68b'; c.lineWidth = 2; c.beginPath(); c.arc(CX, CY, 57, 0, 7); c.stroke(); }

    g = c.createLinearGradient(0, 440, 0, 560); g.addColorStop(0, 'rgba(7,21,42,0)'); g.addColorStop(1, 'rgba(7,21,42,.86)');
    c.fillStyle = g; c.fillRect(0, 440, 390, 120); c.fillStyle = 'rgba(7,21,42,.86)'; c.fillRect(0, 560, 390, 140);

    let o = off('title'); label(c, Studio.text('title', TITLE), CX + o.dx, 72 + o.dy, 30, '#fff5da', 700);
    label(c, `第 ${S.round} 张 · 最佳 ${S.best} 分`, CX, 104, 13, '#ffda9c', 600);
    o = off('caption');
    const cap = S.aim || !S.last ? '等月亮走进取景圈，按下快门' : `${S.last.score >= 90 ? '完美合月' : S.last.score >= 60 ? '好时机' : '错过啦'} · ${S.last.score} 分`;
    label(c, cap, CX + o.dx, 508 + o.dy, 17, '#fff5da', 700);
    o = off('shutter'); const sx = CX + o.dx, sy = 584 + o.dy, col = S.aim ? '#ffda9c' : '#a6ecdb';
    c.fillStyle = col; c.beginPath(); c.arc(sx, sy, 38, 0, 7); c.fill();
    c.strokeStyle = col; c.lineWidth = 3; c.beginPath(); c.arc(sx, sy, 45, 0, 7); c.stroke();
    c.strokeStyle = '#07152a'; c.lineWidth = 6; c.beginPath(); c.arc(sx, sy, 21, 0, 7); c.stroke();
    label(c, S.aim ? (S.recent.length ? '近三张  ' + S.recent.join(' · ') : '还没有拍') : '点一下再拍', CX, 676, 12, '#c6daef', 500);
    if (S.flash > 0) { c.fillStyle = `rgba(255,245,219,${Math.min(0.9, S.flash * 5)})`; c.fillRect(0, 0, 390, 700); }
  }
});
Studio.checkpoint('第 1 张');
