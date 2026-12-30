# 格子与棋盘
> 什么时候读：游戏画面是一格一格的（消除、合成、拼图、扫雷、棋类、摆放、地图）时。
> 来源：综合

## 数据是数据，画面是画面

棋盘存成一个数组，规则只看数组，画面照着数组画。不要让规则去问「画面上这里是什么」。

```js
const COLS = 6, ROWS = 8, CELL = 56, OX = (390 - COLS * CELL) / 2, OY = 150;   // 棋盘左上角
const board = [];                                   // board[r][c]，0 表示空
const at = (r, c) => (r >= 0 && r < ROWS && c >= 0 && c < COLS) ? board[r][c] : -1;

// 格子和像素互相换算，全游戏只用这两个函数
const cellAt = (x, y) => {
  const c = Math.floor((x - OX) / CELL), r = Math.floor((y - OY) / CELL);
  return (r >= 0 && r < ROWS && c >= 0 && c < COLS) ? { r, c } : null;
};
const center = (r, c) => ({ x: OX + c * CELL + CELL / 2, y: OY + r * CELL + CELL / 2 });
const NEAR = [[-1, 0], [1, 0], [0, -1], [0, 1]];    // 上下左右
```

## 常用的几种规则

```js
// 找出所有横竖连成三个以上的格子
function matches() {
  const hit = new Set();
  for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) {
    const v = board[r][c]; if (!v) continue;
    if (at(r, c + 1) === v && at(r, c + 2) === v) [0, 1, 2].forEach(k => hit.add(r * COLS + c + k));
    if (at(r + 1, c) === v && at(r + 2, c) === v) [0, 1, 2].forEach(k => hit.add((r + k) * COLS + c));
  }
  return [...hit].map(i => ({ r: Math.floor(i / COLS), c: i % COLS }));
}

// 从一格出发，找出相连的同类（点消、连通块）
function group(r, c) {
  const v = board[r][c], seen = new Set([r * COLS + c]), todo = [[r, c]], out = [];
  while (todo.length) {
    const [y, x] = todo.pop(); out.push({ r: y, c: x });
    for (const [dy, dx] of NEAR) {
      const k = (y + dy) * COLS + x + dx;
      if (at(y + dy, x + dx) === v && !seen.has(k)) { seen.add(k); todo.push([y + dy, x + dx]); }
    }
  }
  return out;
}

// 消掉以后往下落，上面补新的
function settle(make) {
  for (let c = 0; c < COLS; c++) {
    let w = ROWS - 1;
    for (let r = ROWS - 1; r >= 0; r--) if (board[r][c]) { board[w][c] = board[r][c]; if (w !== r) board[r][c] = 0; w--; }
    for (; w >= 0; w--) board[w][c] = make();
  }
}
```

## 要点

- 格子不小于 48 像素见方，手指才点得准。6 列在 390 宽的画面上正好。
- 交换、下落、消除都是「数据先变，画面慢慢跟上」：每个格子另存一个正在显示的位置，每帧向真正的位置靠拢。动画没播完时先不接受下一次操作，或者把操作排队。
- 开局和每次补新块以后，检查两件事：有没有一上来就自动消掉的，还有没有可走的一步。没有可走的就重排。
- 连锁（消掉以后落下来又能消）要一轮一轮算，每一轮之间留一点时间让玩家看清。
- 棋盘在别的屏幕比例上保持格子是正方形，整体居中，多出来的地方给背景。

## 自己查

用 `script` 直接调用规则函数：随机生成几百个棋盘，统计开局就有可消的比例、没有可走一步的比例；模拟「随便点」和「挑最大的点」两种打法各几百局，比平均分。点四条边和四个角上的格子，确认点到的是看到的那一格。
