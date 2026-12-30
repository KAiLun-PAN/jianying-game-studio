# 用图片和写文字
> 什么时候读：要把作者的图片画进游戏、做帧动画、让角色朝左朝右时；文字要换行、要描边、要塞进固定的框里时。
> 来源：综合

## 图片：先加载，再用，没好之前有东西顶着

```js
const IMG = {};
function img(name) {                               // 用到时才加载，重复调用只加载一次
  if (!IMG[name]) { const im = new Image(); im.src = Studio.asset(name); IMG[name] = im; }
  return IMG[name];
}
const ready = im => im.complete && im.naturalWidth > 0;

function drawCat(c, x, y, h) {                     // x, y 是脚底中间的位置，h 是想要的显示高度
  const im = img('cat.png');
  if (!ready(im)) { c.fillStyle = '#c9a27a'; c.beginPath(); c.arc(x, y - h / 2, h / 2, 0, 7); c.fill(); return; }   // 没加载好：画个占位
  const w = h * im.naturalWidth / im.naturalHeight;
  c.drawImage(im, x - w / 2, y - h, w, h);
}
```

不要等所有图片都加载完才开始游戏。先用占位图形跑起来，图回来了自然换上。

## 只取图里看得见的那一块

作者的图四周常有很宽的透明边。先用 `play_game` 的 `image assets/文件名` 量出看得见的部分，然后只画那一块：

```js
const BOX = { x: 340, y: 300, w: 350, h: 420 };    // image 量出来的看得见的范围，写成常量
function drawTrim(c, im, x, y, h) {                // 按看得见的部分来定大小和位置
  const w = h * BOX.w / BOX.h;
  c.drawImage(im, BOX.x, BOX.y, BOX.w, BOX.h, x - w / 2, y - h, w, h);
}
```

判定范围也按这一块来定，再收小一圈。

## 朝向、旋转、帧动画

```js
function drawFlip(c, im, x, y, w, h, left) {       // 素材朝右，需要朝左时翻过来
  c.save(); c.translate(x, y); if (left) c.scale(-1, 1);
  c.drawImage(im, -w / 2, -h, w, h); c.restore();
}
function drawFrame(c, sheet, n, cols, fw, fh, x, y, w, h) {   // 一张图上排着很多帧，画第 n 帧
  c.drawImage(sheet, (n % cols) * fw, Math.floor(n / cols) * fh, fw, fh, x - w / 2, y - h, w, h);
}
const frame = Math.floor(S.t * 10) % 6;            // 每秒 10 帧，6 帧一循环
```

角色的位置只由代码来推。帧动画里人物自己在往前走的那种素材，要么只取原地的帧，要么别再用代码推它。

## 文字：换行、塞进框里、压在图上看得清

```js
function wrap(c, text, maxW) {                     // 按宽度拆成几行，中文按字拆
  const lines = []; let line = '';
  for (const ch of text) {
    if (ch === '\n' || c.measureText(line + ch).width > maxW) { lines.push(line); line = ch === '\n' ? '' : ch; }
    else line += ch;
  }
  if (line) lines.push(line);
  return lines;
}
function textBox(c, text, x, y, maxW, size, color) {          // 居中画多行，返回占了多高
  c.font = `600 ${size}px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif`;
  c.textAlign = 'center'; c.textBaseline = 'top';
  const lines = wrap(c, text, maxW);
  lines.forEach((ln, i) => {
    c.lineWidth = 4; c.strokeStyle = 'rgba(0,0,0,.55)'; c.lineJoin = 'round'; c.strokeText(ln, x, y + i * size * 1.4);   // 深色描边，压在图上也看得清
    c.fillStyle = color; c.fillText(ln, x, y + i * size * 1.4);
  });
  return lines.length * size * 1.4;
}
function fitSize(c, text, maxW, size, min) {       // 一行放不下就缩字，但不小于 min
  do { c.font = `600 ${size}px sans-serif`; } while (c.measureText(text).width > maxW && --size > min);
  return size;
}
```

## 要点

- 正文不小于 16 像素，说明文字不小于 13 像素。放不下时先删次要的，不要把核心文字缩到看不清。
- 符号和表情在有些设备上会显示成方框。箭头、星星、心这类关键符号，画成图形更稳。
- 字体只用系统自带的，写一串备选。不要依赖要下载的字体。
- 会变的文字（分数、提示、按钮上的字）用程序画，不要做进图片里。能让作者改的文字用 `Studio.text(id, 默认值)`。
- 文字压在图片或复杂背景上时，加描边或者垫一块半透明的深色底。
- 图片的文件名大小写要和代码里写的一模一样。

## 自己查

`play_game` 的报告里会列出找不到的文件。`look` 看文字有没有出框、有没有方框、有没有被别的东西压住。换一种 `size` 再看一眼。用 `script` 里的 `px` 和 `contrast` 量文字和它背后的对比度，正文不低于 4.5。
