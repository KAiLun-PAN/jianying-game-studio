// 夜巡：提着灯笼穿过三排游荡的幽灵，走到出口。点一下往前走一排，被碰到就回到起点、少一颗心。
const P = Studio.params({
  speed: { name: '幽灵速度', value: 90, min: 40, max: 200, step: 10, unit: '像素/秒', note: '幽灵横着飘得多快，越大越难' }
});
const ROW_Y = [585, 470, 355, 240, 125];          // 第 0 排是起点，第 1 到 3 排有幽灵，第 4 排是出口
const ME_X = 195, REACH = 44;                     // 幽灵中心离我不到 44 像素就算碰到
const TITLE = '夜巡';
const S = { t: 0, row: 0, hearts: 3, round: 1, won: false, over: false, hops: 0, score: 0, flash: 0, best: 0 };

// ---- 规则：都是不依赖画面的普通函数
const rowSpeed = r => P.speed * (0.8 + 0.2 * r) * (r % 2 ? 1 : -1);                 // 越靠上越快，相邻两排方向相反
const ghostX = (r, i, t) => (((i * 225 + r * 70 + rowSpeed(r) * t / 1000) % 450) + 450) % 450 - 30;   // 每排两只，从一边出去从另一边回来
const hitAt = (r, t) => r >= 1 && r <= 3 && [0, 1].some(i => Math.abs(ghostX(r, i, t) - ME_X) < REACH);
const scoreOf = (hearts, seconds) => hearts * 100 + Math.max(0, 300 - Math.round(seconds) * 10);

function back(why) {
  S.hearts -= 1; S.row = 0; S.flash = 0.25;
  Studio.event('hit', { hearts: S.hearts, text: `${why}，被幽灵碰到，回到起点，还剩 ${S.hearts} 颗心` });
  if (S.hearts <= 0) { S.over = true; Studio.event('lose', { text: '三颗心用完了，这一局结束' }); }
}
function hop() {
  if (S.won || S.over) {                           // 结束以后再点一下：重新开始
    const round = S.won ? S.round + 1 : 1, best = S.best;
    Object.assign(S, { t: 0, row: 0, hearts: 3, round, won: false, over: false, hops: 0, score: 0, flash: 0, best });
    Studio.checkpoint(`第 ${S.round} 局`);
    return;
  }
  S.row += 1; S.hops += 1;
  if (S.row === 4) {
    S.won = true; S.score = scoreOf(S.hearts, S.t / 1000); S.best = Math.max(S.best, S.score);
    Studio.event('win', { score: S.score, text: `走到了出口，用了 ${Math.round(S.t / 1000)} 秒，剩 ${S.hearts} 颗心，得 ${S.score} 分` });
  } else if (hitAt(S.row, S.t)) back(`走进第 ${S.row} 排时`);
  else Studio.event('hop', { row: S.row, text: `走到了第 ${S.row} 排` });
}

const off = id => Studio.offset(id);
Studio.object('bg', { name: '背景', kind: 'image', bounds: () => ({ x: 0, y: 0, w: 390, h: 700 }) });
Studio.object('exit', { name: '出口', kind: 'rule', bounds: () => ({ x: ME_X - 34, y: ROW_Y[4] - 46, w: 68, h: 78 }) });
[1, 2, 3].forEach(r => Studio.object('row' + r, { name: `第 ${r} 排幽灵`, kind: 'sprite', bounds: () => ({ x: 0, y: ROW_Y[r] - 30, w: 390, h: 60 }) }));
Studio.object('me', { name: '提灯的人', kind: 'sprite', bounds: () => ({ x: ME_X - 20, y: ROW_Y[S.row] - 30, w: 40, h: 56 }) });
Studio.object('hearts', { name: '剩下的心', kind: 'text', movable: true, bounds: () => ({ x: 20 + off('hearts').dx, y: 22 + off('hearts').dy, w: 96, h: 26 }) });
Studio.object('hint', { name: '提示与结果文案', kind: 'text', movable: true, bounds: () => ({ x: 55 + off('hint').dx, y: 640 + off('hint').dy, w: 280, h: 28 }) });
Studio.object('title', { name: '标题', kind: 'text', text: TITLE, movable: true, bounds: () => ({ x: 245 + off('title').dx, y: 18 + off('title').dy, w: 125, h: 34 }) });

Studio.state({ save: () => JSON.parse(JSON.stringify(S)), load: s => Object.assign(S, s) });
Studio.check('三排幽灵都在动，相邻两排方向相反', () => rowSpeed(1) > 0 && rowSpeed(2) < 0 && rowSpeed(3) > rowSpeed(1));
Studio.check('幽灵从一边出去会从另一边回来', () => [0, 5000, 20000].every(t => ghostX(1, 0, t) >= -30 && ghostX(1, 0, t) < 420));
Studio.check('每一排都有走得过去的空档', () => [1, 2, 3].every(r => { for (let t = 0; t < 6000; t += 50) if (!hitAt(r, t)) return true; return false; }));
Studio.check('越快走到出口、剩的心越多，分越高', () => scoreOf(3, 5) > scoreOf(3, 15) && scoreOf(3, 15) > scoreOf(2, 15));
Studio.check('走四步到出口算赢，再点一下开始下一局', () => {
  Object.assign(S, { t: 0, row: 3, hearts: 3, won: false, over: false }); hop(); const won = S.won && S.score > 0; hop();
  return won && !S.won && S.row === 0 && S.round === 2;
});

function ghost(c, x, y, wob) {
  c.save(); c.translate(x, y + Math.sin(wob) * 3); c.globalAlpha = 0.92; c.fillStyle = '#eef3ff';
  c.beginPath(); c.arc(0, -6, 22, Math.PI, 0); c.lineTo(22, 16);
  for (let i = 0; i < 4; i++) c.quadraticCurveTo(22 - i * 11 - 5.5, 26, 22 - (i + 1) * 11, 16);
  c.closePath(); c.fill(); c.globalAlpha = 1; c.fillStyle = '#1b2440';
  c.beginPath(); c.arc(-8, -6, 3.2, 0, 7); c.arc(8, -6, 3.2, 0, 7); c.fill(); c.restore();
}
function label(c, text, x, y, size, color, weight, align) { c.font = `${weight || 600} ${size}px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif`; c.textAlign = align || 'center'; c.textBaseline = 'middle'; c.fillStyle = color; c.fillText(text, x, y); }

Studio.run({
  update(dt) {
    if (S.won || S.over) return;
    S.t += dt * 1000; S.flash = Math.max(0, S.flash - dt);
    if (hitAt(S.row, S.t)) back(`站在第 ${S.row} 排时`);
  },
  tap() { hop(); },
  draw(c) {
    const g = c.createLinearGradient(0, 0, 0, 700); g.addColorStop(0, '#0d1330'); g.addColorStop(1, '#1a2148');
    c.fillStyle = g; c.fillRect(0, 0, 390, 700);
    for (let r = 0; r <= 4; r++) { c.fillStyle = r === 0 || r === 4 ? 'rgba(255,214,140,.07)' : 'rgba(255,255,255,.05)'; c.fillRect(0, ROW_Y[r] - 38, 390, 76); }
    c.fillStyle = '#2b1d12'; c.fillRect(ME_X - 26, ROW_Y[4] - 44, 52, 74); c.fillStyle = '#ffd68c'; c.fillRect(ME_X - 20, ROW_Y[4] - 38, 40, 68);   // 出口：一扇亮着的门
    label(c, '出口', ME_X, ROW_Y[4] - 4, 14, '#5a3a12', 700);
    for (let r = 1; r <= 3; r++) for (let i = 0; i < 2; i++) ghost(c, ghostX(r, i, S.t), ROW_Y[r], S.t / 300 + r + i * 2);
    const y = ROW_Y[S.row];                                                              // 提灯的人
    const glow = c.createRadialGradient(ME_X, y - 2, 4, ME_X, y - 2, 70); glow.addColorStop(0, 'rgba(255,214,140,.35)'); glow.addColorStop(1, 'rgba(255,214,140,0)');
    c.fillStyle = glow; c.fillRect(ME_X - 70, y - 72, 140, 140);
    c.fillStyle = S.flash > 0 ? '#ff8a7a' : '#f4e3c3'; c.beginPath(); c.arc(ME_X, y - 16, 10, 0, 7); c.fill(); c.fillRect(ME_X - 9, y - 6, 18, 26);
    c.fillStyle = '#ffd68c'; c.beginPath(); c.arc(ME_X + 17, y + 6, 6, 0, 7); c.fill();
    const h = off('hearts'); label(c, '♥'.repeat(Math.max(0, S.hearts)) + '♡'.repeat(Math.max(0, 3 - S.hearts)), 24 + h.dx, 36 + h.dy, 22, '#ff8a7a', 700, 'left');
    const tt = off('title'); label(c, Studio.text('title', TITLE) + ` · 第 ${S.round} 局`, 366 + tt.dx, 36 + tt.dy, 15, '#c9d2f2', 600, 'right');
    const hint = S.won ? `到出口了，${S.score} 分 · 点一下再来` : S.over ? '心用完了 · 点一下重新开始' : S.row === 0 ? '看准空档，点一下往前走一排' : '别停太久，幽灵会飘过来';
    const hh = off('hint'); label(c, hint, 195 + hh.dx, 654 + hh.dy, 16, '#ffffff', 600);
  }
});
Studio.checkpoint('第 1 局');
