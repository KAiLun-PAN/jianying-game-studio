# 场景与一局的流程
> 什么时候读：游戏不止一个画面（开局、游玩、暂停、结算、商店、下一关）时；重开以后总有东西没清干净时。
> 来源：综合

## 用一个字段说清现在在哪

```js
const S = { scene: 'play', t: 0, score: 0, lives: 3, level: 1 };   // scene: 'play' | 'over' | 'shop' ...

function fresh(level) {            // 一局的初始状态只在这一个地方写
  return { scene: 'play', t: 0, score: 0, lives: 3, level: level || 1 };
}
function restart(level) {
  const best = S.best;             // 要跨局留下的东西单独拿出来
  Object.assign(S, fresh(level), { best });
  Studio.checkpoint(`第 ${S.level} 关`);
}
```

重开就是把状态整个换成 `fresh()` 的结果。不要一个字段一个字段地手动归零，漏一个就是重开后的怪毛病。

## 每个场景只管自己的输入、更新和画面

```js
const SCENES = {
  play: {
    update(dt) { S.t += dt; /* 游玩时的逻辑 */ if (S.lives <= 0) go('over'); },
    tap(x, y) { /* 游玩时的点击 */ },
    draw(c) { /* 游玩画面 */ }
  },
  over: {
    enter() { S.best = Math.max(S.best || 0, S.score); Studio.event('over', { score: S.score, text: `这一局 ${S.score} 分` }); },
    tap() { restart(1); },
    draw(c) { SCENES.play.draw(c); /* 在游玩画面上盖一层结算 */ }
  }
};
function go(name) { S.scene = name; if (SCENES[name].enter) SCENES[name].enter(); }

Studio.run({
  update(dt) { const s = SCENES[S.scene]; if (s.update) s.update(dt); },
  tap(x, y) { const s = SCENES[S.scene]; if (s.tap) s.tap(x, y); },
  draw(c) { SCENES[S.scene].draw(c); }
});
```

这样结算画面上的点击不会漏到游玩逻辑里，游玩时的计时在结算后也不会接着走。

## 要点

- 没有特别的理由，不设「点击开始」的封面。打开就在玩，第一下点击就有结果。
- 结算画面出现后，隔 0.3 秒左右再接受「再来一局」的点击，免得玩家连点时把结果直接跳过去。
- 结算要写清这一局的结果，和上一次比是好是坏。
- 场景名、初始状态都放在状态对象里，`Studio.state` 才能把它存下来、装回去。
- 切到后台时浏览器不再给画面帧，回来后第一帧的时间差很大。`Studio.run` 已经把每帧的步长封了顶，自己写循环的话要记得做。

## 自己查

重开三次，`state` 读到的每个字段都和第一次开局一样（除了有意留下的纪录）。在结算画面连点两下，不该跳过结果直接进下一局还顺手出了一招。
