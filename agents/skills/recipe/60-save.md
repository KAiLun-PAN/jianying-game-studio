# 存档、纪录与进度
> 什么时候读：要记住最高分、解锁了什么、打到第几关、今天玩没玩过时；出现「刷新以后进度没了」「重开后纪录还是旧的」时。
> 来源：综合

## 两种「记住」，别混

- **这一局里的状态**（位置、分数、剩几条命）：放在状态对象里，用 `Studio.state` 登记。它管的是「从这里重试」，页面关了就没了。
- **跨次打开还在的东西**（纪录、解锁、进度、设置）：用 `Studio.store`。

```js
const best = Studio.store.get('best', 0);                 // 没存过就得到默认值
Studio.store.set('best', Math.max(best, S.score));        // 值可以是数字、字符串、数组、对象

const save = Studio.store.get('save', { level: 1, coins: 0, owned: [] });
save.level = 3; Studio.store.set('save', save);           // 改完要再 set 一次才算存下
```

不要直接用 `localStorage`。`Studio.store` 做了三件事：当前版和试改各存各的，互不串；规则检查时写的不会真的存下去；存不了的环境里不会报错。

## 什么时候存

- 在事情发生的那一刻存：过关时、买到东西时、破纪录时。不要每帧存。
- 不要只在「退出时」存，网页随时可能被关掉。
- 一局中途的局面一般不存。要做「下次回来接着玩」，存的是关卡号和关键资源，不是每个对象的位置。

## 存的东西要经得起改版

游戏会一直改。读出来的存档可能是旧版本留下的，字段不全：

```js
const DEF = { v: 2, level: 1, coins: 0, owned: [], seenTips: {} };
function load() {
  const s = Object.assign({}, DEF, Studio.store.get('save', {}));      // 缺的字段用默认值补上
  if (!Array.isArray(s.owned)) s.owned = [];                           // 类型不对的也纠正
  s.level = Math.max(1, Math.min(LEVELS.length, s.level | 0));         // 越界的拉回范围里
  return s;
}
```

改了关卡数量、删了某件道具以后，旧存档里指向它们的东西要能安全地被忽略。

## 每日一局、连续几天

```js
const day = new Date().toISOString().slice(0, 10);          // 今天的日期当种子，所有人同一天是同一局
const seed = [...day].reduce((a, ch) => (a * 31 + ch.charCodeAt(0)) >>> 0, 7);
const last = Studio.store.get('lastDay', '');
if (last !== day) { Studio.store.set('lastDay', day); /* 今天第一次玩 */ }
```

连续签到这类设计，断了一天不要清零到底，退几步就好。

## 要点

- 给作者留一个清档的办法（比如标题长按），他自己测的时候用得上。
- 纪录要显示出来，并且在破纪录的那一刻告诉玩家。存了不显示等于没存。
- 存档里不要放素材、不要放很长的历史。几百个字符以内。

## 自己查

`play_game` 每次都是一个全新的环境，存档是空的，所以它验的是「第一次打开」。在同一次试玩里：打出一个成绩，`reload`，再 `state` 或 `look`，纪录应该还在。然后用 `script` 往存档里塞一份缺字段的旧数据，`reload`，游戏不该报错。
