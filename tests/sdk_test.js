/* studio-sdk.js 的回归检查。run_tests.py 把它和 SDK 拼在一起，交给 node 或 jsc 跑。
   这里的「游戏」故意写得不干净：检查里直接调用真正的玩法函数，而且不收拾。 */
var say = typeof print === 'function' ? print : console.log;
function t(name, cond) { say((cond ? 'ok' : 'no') + '\t' + name); }
function kinds() { return posted.map(function (m) { return m.t; }); }
function host(m) { m.src = 'studio-host'; handlers.message.forEach(function (fn) { fn({ data: m }); }); }

var S = { best: 0, round: 1 };
Studio.state({ save: function () { return { best: S.best, round: S.round }; }, load: function (s) { S.best = s.best; S.round = s.round; } });
function shoot(score) {
  S.best = Math.max(S.best, score);
  Studio.event('shot', { score: score, text: '得 ' + score + ' 分' });
  S.round++; Studio.checkpoint('第 ' + S.round + ' 张');
}
Studio.store.set('record', 60);                 /* 玩家存下的纪录 */
Studio.check('满分那一下', function () { shoot(100); Studio.store.set('record', 100); return S.best === 100 && Studio.store.get('record', 0) === 100; });
Studio.check('会抛错的检查', function () { shoot(100); throw new Error('坏了'); });

Studio.checkpoint('第 1 张');
shoot(60);                                   /* 玩家真的打了一下，60 分 */
t('玩家的事件和重试点照常发出', kinds().indexOf('event') >= 0 && kinds().indexOf('checkpoint') >= 0);

posted.length = 0;
host({ t: 'checks' });
var res = posted.filter(function (m) { return m.t === 'checks'; });
t('检查照常跑完并报告结果', res.length === 1 && res[0].results.length === 2 && res[0].results[0].ok === true && res[0].results[1].ok === false && res[0].results[1].err === '坏了');
t('检查里触发的事件没有当成玩家的发出去', kinds().indexOf('event') < 0);
t('检查里触发的重试点没有发出去', kinds().indexOf('checkpoint') < 0);
t('检查完，最好成绩还是玩家自己的 60 分', S.best === 60 && S.round === 2);

t('检查里写的存档没有真的存下去，纪录还是玩家的', Studio.store.get('record', 0) === 60);

host({ t: 'retry' });
t('从这里重试，回到的是玩家自己的那一局', S.best === 60 && S.round === 2);

posted.length = 0;
shoot(70);
t('检查之后，玩家的事件照常发出', posted.filter(function (m) { return m.t === 'event' && m.data.score === 70; }).length === 1);
