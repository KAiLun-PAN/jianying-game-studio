# 随机与公平
> 什么时候读：游戏里有随机（出什么、掉什么、在哪出现、暴击、抽取）时；作者说「全靠运气」「总是出同一个」「连着倒霉」时。
> 来源：综合

## 规则用的随机，自己带一个种子

```js
function makeRng(seed) {                       // 同一个种子，出来的序列永远一样
  let s = seed >>> 0;
  return () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
let rng = makeRng(Date.now());                 // 每一局换一个种子，并把种子记在状态里
const pick = arr => arr[Math.floor(rng() * arr.length)];
const between = (a, b) => a + rng() * (b - a);
```

把种子存进状态，「从这里重试」和对比两版才会出现同样的局面。表现用的随机（粒子往哪飞）继续用 `Math.random()`，两者分开。

## 洗牌袋：保证每种都会出现

纯随机会连着出好几个一样的，玩家觉得被针对。把一轮里要出的东西放进袋子打乱，出完再装一袋：

```js
function bag(items) {
  let left = [];
  return () => {
    if (!left.length) { left = items.slice(); for (let i = left.length - 1; i > 0; i--) { const j = Math.floor(rng() * (i + 1)); [left[i], left[j]] = [left[j], left[i]]; } }
    return left.pop();
  };
}
const nextShape = bag(['L', 'T', 'I', 'O', 'S']);   // 每五个里每种正好一个
```

## 按权重抽，带保底

```js
function weighted(table) {                     // table: [{ item, w }]
  let total = 0; for (const e of table) total += e.w;
  let x = rng() * total;
  for (const e of table) { x -= e.w; if (x < 0) return e.item; }
  return table[table.length - 1].item;
}
let dry = 0;                                   // 连续多少次没出好东西
function draw() {
  dry++;
  if (dry >= 10) { dry = 0; return 'rare'; }   // 保底：第十次必出
  const got = weighted([{ item: 'rare', w: 1 }, { item: 'common', w: 9 }]);
  if (got === 'rare') dry = 0;
  return got;
}
```

暴击、闪避这类「一定概率触发」的，用同样的思路：每次没触发就把概率加一点，触发了就归零。平均概率不变，但不会出现连着十次不触发。

## 生成的局面要有解

随机摆出来的关卡、棋盘、题目，生成以后用一个简单的解法走一遍：走不通就重新生成，或者从一个有解的局面倒着打乱。开局不该有必输的。

## 难度随时间变，不靠运气变

出现的间隔、速度、种类写成关于时间或关卡的函数，随机只在这个范围里抖动：

```js
const gap = t => Math.max(0.45, 1.2 - t * 0.012);         // 第 t 秒时，两次出现隔多久
const next = t => gap(t) * between(0.85, 1.15);           // 上下浮动 15%
```

## 要点

- 玩家看得见的概率要写出来；写了 30% 就真的是 30%。
- 对玩家有利的随机可以多一点，对玩家不利的随机要有预兆：先亮一下、先晃一下，再发生。
- 开头几次的结果可以安排好（先易后难、先给一次甜头），之后再交给随机。

## 自己查

`play_game` 换几十个 `seed` 各玩一局同样的操作，看最好和最坏差多少。用 `script` 把抽取函数连跑一万次，统计各项的实际比例、最长连续不出的次数。生成一千个局面，统计无解的比例，应该是零。
