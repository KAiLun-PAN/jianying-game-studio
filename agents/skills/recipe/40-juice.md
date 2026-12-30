# 反馈小件
> 什么时候读：玩法已经能玩，要加上缓动、飘字、震动、停顿、粒子这些让操作有回应的东西时。
> 来源：综合

这些小件都很短，按需取用。原则是轻重对应：小事轻反馈，大事才重。每一下都地动山摇，就没有重点了。

## 缓动：让数值平滑地到位

```js
const ease = {
  out: t => 1 - (1 - t) ** 3,                         // 先快后慢，最常用
  back: t => 1 + 2.7 * (t - 1) ** 3 + 1.7 * (t - 1) ** 2,   // 冲过头再回来，适合弹出
  bounce: t => Math.abs(Math.sin(t * Math.PI * 2.5)) * (1 - t) + t
};
const tweens = [];
function tween(obj, key, to, sec, fn) { tweens.push({ obj, key, from: obj[key], to, t: 0, sec, fn: fn || ease.out }); }
function stepTweens(dt) {
  for (let i = tweens.length - 1; i >= 0; i--) {
    const w = tweens[i]; w.t = Math.min(1, w.t + dt / w.sec);
    w.obj[w.key] = w.from + (w.to - w.from) * w.fn(w.t);
    if (w.t >= 1) tweens.splice(i, 1);
  }
}
// 用法：按钮被按下时 tween(btn, 'scale', 0.92, 0.06)，松开 tween(btn, 'scale', 1, 0.18, ease.back)
```

更省事的写法，每帧向目标靠拢：`x += (target - x) * (1 - Math.exp(-12 * dt))`，12 越大跟得越紧。

## 飘字：告诉玩家刚才得了什么

```js
const pops = [];
function pop(text, x, y, color) { pops.push({ text, x, y, color: color || '#fff', t: 0 }); }
function drawPops(c, dt) {
  for (let i = pops.length - 1; i >= 0; i--) {
    const p = pops[i]; p.t += dt; if (p.t > 0.8) { pops.splice(i, 1); continue; }
    c.globalAlpha = 1 - Math.max(0, p.t - 0.4) / 0.4;
    c.font = '700 22px sans-serif'; c.textAlign = 'center'; c.fillStyle = p.color;
    c.fillText(p.text, p.x, p.y - 40 * ease.out(p.t / 0.8));
  }
  c.globalAlpha = 1;
}
```

飘字出现在事情发生的地方，不要都堆在角落的分数旁边。

## 震动和停顿：只给重要的那一下

```js
let shake = 0, freeze = 0;
function hit(strong) { shake = strong ? 10 : 4; freeze = strong ? 0.08 : 0; }   // 幅度几个像素，停顿不到 0.1 秒
function update(dt) {
  if (freeze > 0) { freeze -= dt; return; }            // 停顿时整个世界不动
  shake = Math.max(0, shake - 40 * dt);                // 很快衰减
  /* ……平常的更新…… */
}
function draw(c) {
  c.save(); c.translate((Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake);
  /* ……画场景…… */
  c.restore();
  /* 界面在 restore 之后画，不跟着震 */
}
```

## 粒子：复用，不要一直新建

```js
const parts = Array.from({ length: 120 }, () => ({ life: 0 }));     // 开局就建好一池
function burst(x, y, color, n) {
  for (const p of parts) {
    if (n <= 0) break; if (p.life > 0) continue;
    const a = Math.random() * 6.283, v = 80 + Math.random() * 160;
    Object.assign(p, { x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 60, life: 0.5, color }); n--;
  }
}
function drawParts(c, dt) {
  for (const p of parts) {
    if (p.life <= 0) continue;
    p.life -= dt; p.vy += 600 * dt; p.x += p.vx * dt; p.y += p.vy * dt;
    c.globalAlpha = Math.max(0, p.life / 0.5); c.fillStyle = p.color; c.fillRect(p.x - 2, p.y - 2, 4, 4);
  }
  c.globalAlpha = 1;
}
```

一次八到十六个就够，颜色取自被打中的东西。

## 数字滚动

分数变化时，显示的数字每帧向真实的数字靠拢，而不是瞬间换掉：`shown += (S.score - shown) * (1 - Math.exp(-10 * dt))`，画的时候取整。

## 要点

- 这些都只改画面，不改规则。规则函数里不要出现它们，否则规则检查和模拟会受影响。
- 随机只用在表现上时也要小心：试玩时随机是固定种子的，表现用的随机和规则用的随机分开，免得加了个粒子就让关卡的随机序列变了。
- 作者说「太花了」时，先减震动和粒子，保留飘字和缓动。

## 自己查

操作之后紧接着 `look`：这一帧里已经看得出回应了吗。连续 `look` 两三次间隔 100 毫秒，看反馈有没有很快收住。`compare` 加反馈之前和之后：状态和得分应该完全一样，只有画面不同。
