'use strict';
const { JSDOM, VirtualConsole } = require('jsdom'),
  fs = require('fs'),
  assert = require('assert');
const [base, uid, out] = process.argv.slice(2);
async function wait(fn) {
  const end = Date.now() + 15000;
  while (Date.now() < end) {
    if (fn()) return;
    await new Promise((r) => setTimeout(r, 20));
  }
  throw Error('等待条件超时');
}
(async () => {
  const errors = [],
    vc = new VirtualConsole();
  vc.on('jsdomError', (e) => errors.push(e.message));
  let checks = 0,
    inflight = 0,
    maxFlight = 0,
    hidden = false,
    changeVersion = 'v1',
    changeCalls = 0,
    intervalFn = null,
    intervalClears = 0,
    missingUnit = false,
    missingScope = false,
    confirmCalls = 0,
    extraBook = false,
    lateReview = null,
    lateNavigation = null,
    holdReview = false,
    holdNavigation = false,
    holdChain = false,
    lateChain = null,
    missingAPI = false;
  const html = await (await fetch(base)).text();
  const dom = new JSDOM(html, {
    url: base,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(w) {
      Object.defineProperty(w.document, 'hidden', { get: () => hidden });
      w.setInterval = (fn) => {
        intervalFn = fn;
        return 1;
      };
      w.clearInterval = () => {
        intervalFn = null;
        intervalClears++;
      };
      w.confirm = () => {
        confirmCalls++;
        return true;
      };
      w.fetch = async (u, o) => {
        const url = new URL(u, base);
        if (url.pathname === '/review' && holdReview) {
          holdReview = false;
          await new Promise((r) => {
            lateReview = r;
          });
        }
        if (url.pathname === '/navigation' && holdNavigation) {
          holdNavigation = false;
          await new Promise((r) => {
            lateNavigation = r;
          });
        }
        if (url.pathname === '/participation' && holdChain) {
          holdChain = false;
          await new Promise((r) => {
            lateChain = r;
          });
          return {
            ok: true,
            json: async () => ({
              notice: '迟到链禁止显示',
              chain: [],
              reasons: [],
              pdf_mtime: null,
              pdf_may_be_stale: true,
            }),
          };
        }
        if (url.pathname === '/changes' && missingAPI)
          return { ok: false, status: 404, json: async () => ({ error: '接口不存在' }) };
        if (url.pathname === '/changes') {
          changeCalls++;
          inflight++;
          maxFlight = Math.max(maxFlight, inflight);
          await new Promise((r) => setTimeout(r, 30));
          inflight--;
          return {
            ok: true,
            json: async () => ({
              books: [
                { name: 'Book', version: changeVersion, changed: changeVersion === 'v2' },
                ...(extraBook ? [{ name: 'AddedBook', version: 'new', changed: false }] : []),
              ],
              removed_books: [],
              checked_at: '2026-10-13T01:00:00Z',
            }),
          };
        }
        if (url.pathname === '/review' && url.searchParams.get('unit') === 'C99/S01/N01') {
          url.searchParams.set('unit', uid);
          return fetch(url, o);
        }
        if (url.pathname === '/participation' && url.searchParams.get('unit') === 'C99/S01/N01') {
          url.searchParams.set('unit', uid);
          return fetch(url, o);
        }
        if (url.pathname === '/navigation') {
          const response = await fetch(url, o);
          const data = await response.json();
          data.books[0].units.push({
            ...data.books[0].units[0],
            id: 'C99/S01/N01',
            title: '隔离模拟第二单位',
          });
          if (missingUnit) data.books[0].units = data.books[0].units.filter((x) => x.id !== uid);
          if (missingScope)
            data.books[0].scopes = data.books[0].scopes.filter(
              (x) => x !== w.document.getElementById('scope').value,
            );
          return { ok: true, json: async () => data };
        }
        return fetch(url, o);
      };
    },
  });
  const w = dom.window,
    $ = (id) => w.document.getElementById(id);
  const check = (name, v) => {
    assert(v, name);
    checks++;
  };
  try {
    await wait(() => $('body') && $('baseline').textContent && intervalFn);
    await wait(() => changeCalls > 0 && inflight === 0);
    check('打开搜索命中默认拒绝', $('hitOpenTex').disabled);
    check('读取时间显示', $('readTime').textContent.includes('所选数据读取'));
    $('issues').value = '未保存输入';
    $('conclusion').value = '保留结论';
    changeVersion = 'v2';
    w.dispatchEvent(new w.Event('focus'));
    w.dispatchEvent(new w.Event('focus'));
    intervalFn();
    await wait(() => $('freshness').textContent.includes('过期'));
    check('请求singleflight', maxFlight === 1);
    check(
      '变化提示保留dirty输入',
      $('issues').value === '未保存输入' && $('conclusion').value === '保留结论',
    );
    hidden = true;
    w.document.dispatchEvent(new w.Event('visibilitychange'));
    const count = changeCalls;
    w.dispatchEvent(new w.Event('focus'));
    await new Promise((r) => setTimeout(r, 60));
    check('隐藏停止轮询', intervalFn === null && changeCalls === count && intervalClears > 0);
    hidden = false;
    w.document.dispatchEvent(new w.Event('visibilitychange'));
    await wait(() => changeCalls > count && inflight === 0);
    check('重新可见恢复轮询', !!intervalFn);
    changeVersion = 'v1';
    $('dailyRefresh').click();
    await wait(() => $('message').textContent.includes('手动重新读取'));
    check(
      '手动重读保留输入',
      $('issues').value === '未保存输入' && $('conclusion').value === '保留结论',
    );
    check('重读不冒称其它快照最新', $('message').textContent.includes('其它审计/搜索/PDF'));
    $('fullQuery').value = 'TODO';
    $('bookSearch').click();
    await wait(
      () =>
        $('fullStatus').textContent.includes('命中文件') ||
        $('fullStatus').textContent.includes('无命中'),
    );
    if ($('fullResults').querySelector('.hit-row')) {
      await wait(() => $('hitParticipation').textContent.includes('静态'));
      check('命中打开仍未授权', $('hitOpenTex').disabled);
    }
    extraBook = true;
    intervalFn();
    await wait(() => $('freshness').textContent.includes('AddedBook'));
    check('运行中新书新增提示', true);
    extraBook = false;
    holdReview = true;
    $('unit').value = 'C99/S01/N01';
    $('unit').dispatchEvent(new w.Event('change'));
    await wait(() => lateReview);
    holdNavigation = true;
    $('dailyRefresh').click();
    await wait(() => lateNavigation);
    lateReview();
    lateNavigation();
    await wait(() => $('message').textContent.includes('手动重新读取'));
    check('刷新起点使迟到review无效', $('unit').value === 'C99/S01/N01');
    holdChain = true;
    $('unit').value = uid;
    $('unit').dispatchEvent(new w.Event('change'));
    await wait(() => lateChain);
    $('unit').value = 'C99/S01/N01';
    $('unit').dispatchEvent(new w.Event('change'));
    await wait(() => $('message').textContent.includes('已读取所选单位'));
    lateChain();
    await new Promise((r) => setTimeout(r, 50));
    check('迟到编译链不覆盖当前单位', !$('participation').textContent.includes('迟到链禁止显示'));
    $('plan').value = 'runtime未存计划';
    const beforeConfirm = confirmCalls;
    const choices = [...$('unit').options];
    if (choices.length > 1) {
      $('unit').value = choices.find((x) => x.value !== $('unit').value).value;
      $('unit').dispatchEvent(new w.Event('change'));
      await wait(() => $('message').textContent.includes('已读取所选'));
      check('切单位保留runtime输入', $('plan').value === 'runtime未存计划');
      $('scope').dispatchEvent(new w.Event('change'));
      await wait(() => $('message').textContent.includes('已读取所选总结'));
      check('其它面板dirty仍需确认', confirmCalls >= beforeConfirm + 2);
    }
    $('unit').value = uid;
    $('unit').dispatchEvent(new w.Event('change'));
    await wait(() => $('message').textContent.includes('已读取所选单位'));
    $('issues').value = '不能错绑的草稿';
    missingUnit = true;
    $('dailyRefresh').click();
    await wait(() => $('message').textContent.includes('已从登记移除'));
    check(
      '删除当前unit保留身份和草稿',
      $('unit').value === uid && $('issues').value === '不能错绑的草稿',
    );
    check(
      '删除当前unit禁所有保存',
      $('saveReview').disabled && $('saveSummary').disabled && $('saveRuntime').disabled,
    );
    missingUnit = false;
    missingScope = true;
    $('dailyRefresh').click();
    await wait(() => $('message').textContent.includes('已从登记移除'));
    check(
      '删除当前scope禁保存且保留草稿',
      $('saveSummary').disabled && $('issues').value === '不能错绑的草稿',
    );
    await wait(() => inflight === 0);
    await new Promise((r) => setTimeout(r, 20));
    missingAPI = true;
    intervalFn();
    await wait(() => $('freshness').textContent.includes('需加载新版后端'));
    check('旧后端404停止轮询', intervalFn === null);
    w.document.dispatchEvent(new w.Event('visibilitychange'));
    check('404不会可见时重启轮询', intervalFn === null);
    check('控制台无错误', errors.length === 0);
    fs.writeFileSync(
      out + '/ui_evidence.json',
      JSON.stringify({ checks, errors, maxFlight, changeCalls }, null, 2),
    );
    console.log(JSON.stringify({ checks, errors }));
  } finally {
    w.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
