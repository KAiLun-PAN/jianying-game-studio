# 声音
> 什么时候读：作者要音效或背景音乐时；出现「手机上没声音」「声音叠在一起」「一直响停不下来」时。作者没要声音就不用读。
> 来源：综合

没有音频文件也能做出够用的音效：用浏览器自带的合成。

## 第一次按下以后才能出声

浏览器规定：页面被用户按过，才允许播放声音。所以声音系统在第一次操作里启动。

```js
let AC = null, master = null, muted = false;
function audio() {                                   // 在第一次点按的回调里调用一次；之后随时可用
  if (!AC) {
    const C = window.AudioContext || window.webkitAudioContext; if (!C) return null;
    AC = new C(); master = AC.createGain(); master.gain.value = 0.5; master.connect(AC.destination);
  }
  if (AC.state === 'suspended') AC.resume();
  return AC;
}
document.addEventListener('visibilitychange', () => { if (AC) (document.hidden ? AC.suspend() : AC.resume()); });   // 切到后台就停
```

## 一个函数出各种短音效

```js
// freq 起始音高，to 结束音高，dur 秒，type 波形：'sine' 圆润 'triangle' 柔和 'square' 像素味 'sawtooth' 尖
function beep(freq, to, dur, type, vol) {
  const a = audio(); if (!a || muted) return;
  const o = a.createOscillator(), g = a.createGain(), t = a.currentTime;
  o.type = type || 'sine';
  o.frequency.setValueAtTime(freq * (0.97 + Math.random() * 0.06), t);       // 每次音高浮动一点，重复听不腻
  o.frequency.exponentialRampToValueAtTime(Math.max(30, to), t + dur);
  g.gain.setValueAtTime(vol || 0.3, t); g.gain.exponentialRampToValueAtTime(0.001, t + dur);
  o.connect(g); g.connect(master); o.start(t); o.stop(t + dur + 0.02);
}
const sfx = {
  tap:  () => beep(520, 660, 0.06, 'triangle', 0.2),          // 点一下
  good: () => beep(660, 990, 0.14, 'sine', 0.3),              // 得分、命中
  bad:  () => beep(220, 110, 0.22, 'sawtooth', 0.2),          // 失误
  jump: () => beep(300, 620, 0.16, 'square', 0.15),
  win:  () => [523, 659, 784, 1047].forEach((f, i) => setTimeout(() => beep(f, f, 0.18, 'triangle', 0.25), i * 90))
};
```

连击时让音高一级一级升上去：`beep(520 * Math.pow(1.06, combo), ...)`，封顶在两个八度以内。

## 用音频文件时

```js
const SND = {};
async function loadSound(name) {                     // 解码一次，之后重复用
  const a = audio(); if (!a || SND[name]) return;
  const buf = await (await fetch(Studio.asset(name))).arrayBuffer();
  SND[name] = await a.decodeAudioData(buf);
}
function playSound(name, vol, loop) {
  const a = audio(); if (!a || muted || !SND[name]) return null;
  const s = a.createBufferSource(), g = a.createGain();
  s.buffer = SND[name]; s.loop = !!loop; g.gain.value = vol == null ? 0.6 : vol;
  s.connect(g); g.connect(master); s.start();
  return s;                                          // 背景音乐留着这个返回值，要停的时候调 stop()
}
```

## 要点

- **音效不抢戏**：音效的音量低于音乐里最响的部分。击中的声音要短，几十到一两百毫秒。
- **不叠成一片**：同一种音效在很短的时间里连着触发，只响一次，或者限制同时响的个数。
- **有静音的办法**：给一个开关，并且记住玩家的选择（用 `Studio.store`）。
- **背景音乐只有一份**：重开、切关时先停掉旧的再放新的，否则会叠成两层。
- **声音只是反馈的一层**：很多人是静音玩的。重要的信息画面上也要有。
- **和音乐同步的玩法**，时间以音频播放到哪了为准（`AC.currentTime`），不按画面帧数累加。

## 自己查

你听不到声音。能查的是：第一次操作之后声音系统启动了（`AC.state` 是 `running`）；触发的次数和事件的次数对得上；切到后台再回来（`hide`）状态正确；重开三次以后只有一份背景音乐在播。好不好听、合不合拍，写成没验证，请作者自己听。
