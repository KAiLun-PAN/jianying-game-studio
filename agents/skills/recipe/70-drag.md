# 拖动与放置
> 什么时候读：玩家要把东西拖到某处（摆放、换位、拼图、配对、喂食、拉弹弓）时；出现「拖不动」「松手没反应」「拖着拖着丢了」时。
> 来源：综合

`Studio.run` 的回调里有 `down(x, y)`、`move(x, y)`、`up(x, y)`，坐标都是设计坐标。

## 一次拖动的三步

```js
const items = [/* { id, x, y, w, h, home: {x, y} } */];
const slots = [/* { id, x, y, w, h, accept: id => true, holds: null } */];
let drag = null;                                   // 正在拖的：{ item, dx, dy }

const inside = (p, r) => p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h;

function down(x, y) {
  for (let i = items.length - 1; i >= 0; i--) {    // 从上层往下找，先碰到的先拿
    const it = items[i];
    if (inside({ x, y }, it)) {
      drag = { item: it, dx: x - it.x, dy: y - it.y };          // 记住手指抓在东西的哪里
      items.push(items.splice(i, 1)[0]);                        // 拿起来的放到最上层
      return;
    }
  }
}
function move(x, y) { if (drag) { drag.item.x = x - drag.dx; drag.item.y = y - drag.dy; } }
function up(x, y) {
  if (!drag) return;
  const it = drag.item; drag = null;                            // 先清掉，下面不管走哪条路都已经收尾
  const cx = it.x + it.w / 2, cy = it.y + it.h / 2;
  const slot = slots.find(s => inside({ x: cx, y: cy }, s) && !s.holds && s.accept(it.id));
  if (slot) { slot.holds = it.id; it.target = { x: slot.x + (slot.w - it.w) / 2, y: slot.y + (slot.h - it.h) / 2 }; placed(it, slot); }
  else it.target = { x: it.home.x, y: it.home.y };              // 放不下：自己回去
}
// 每帧让东西向 target 靠拢，放下和弹回都有个过程
function glide(dt) {
  for (const it of items) if (it.target && (!drag || drag.item !== it)) {
    const k = 1 - Math.exp(-16 * dt);
    it.x += (it.target.x - it.x) * k; it.y += (it.target.y - it.y) * k;
  }
}
```

## 要点

- **抓得住**：能拖的东西至少 48 像素见方。小的东西把可抓的范围做得比图形大。
- **抓的时候不跳**：记下手指相对东西的偏移，东西不要一下子把中心挪到手指底下。
- **看得见**：拖着的时候把它抬高一点（放大百分之五、加个影子），而且让它显示在手指上方一点，别被手指盖住。
- **知道能放哪**：拖起来以后，能放的位置亮起来；悬在某个位置上方时，那个位置有反应。
- **放不下要说为什么**：弹回去的同时给一个提示，比如「这里已经有了」「放不下这么大的」。
- **吸附**：离目标近到一定程度就吸过去。按东西的中心算，不按手指的位置算。
- **收尾**：结算、切场景、切到后台时，如果正在拖，把 `drag` 清掉并让东西回去。否则重开以后会拖不动，或者有个东西永远悬在半空。
- **点和拖要分开**：按下后移动不到 8 像素就松开，算点击；超过了才算拖动。
- 换位类（两个东西对调）：拖到另一个东西上松手，两者交换 `home`，都向新位置靠拢。

## 弹弓式的拖动

按下的位置是起点，拖出去的方向反过来就是发射方向，距离就是力度，设一个上限。松手前把预计轨迹的前一小段画出来。拖得太短（不到 20 像素）松手，当作取消。

## 自己查

`play_game` 里用 `drag x1 y1 x2 y2 400` 拖到正确的位置、错误的位置、画面外各一次，读状态：放对了的记上了，放错了的回到原处，`drag` 状态都是空的。再试「拖到一半时这一局结束」：结算以后重开，还能正常拖。`look boxes` 看可抓的范围。
