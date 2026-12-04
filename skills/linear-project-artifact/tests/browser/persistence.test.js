// Behavioural tests of the page (sidebar filters + remembered selection) in jsdom.
// Run through tests/run-browser-tests.sh (Docker) or tests/test_page_persistence.py.
// REPORT_HTML points at a page built by project_report.py from the milestone fixture.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const { JSDOM } = require('jsdom');

const SRC = fs.readFileSync(process.env.REPORT_HTML, 'utf8');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const KEY = 'linear-report:Staging then production (made up)';

// Add a Type and a Label to a few tickets so every filter has something to filter.
function withData(html) {
  return html.replace(/(<script type="application\/json" id="payload">)([\s\S]*?)(<\/script>)/, (m, a, json, c) => {
    const p = JSON.parse(json);
    p.nodes['MS-1'].type = 'Feature'; p.nodes['MS-2'].type = 'Bug'; p.nodes['MS-6'].type = 'Bug';
    p.nodes['MS-2'].labels = ['repo/hub']; p.nodes['MS-6'].labels = ['repo/hub', 'urgent'];
    return a + JSON.stringify(p).replace(/</g, '\\u003c') + c;
  });
}
const HTML = withData(SRC);

// One "visit" = one page load. `store` is the browser's storage shared between visits;
// `live` (optional) feeds the Linear connector; `brokenStorage` makes localStorage throw.
async function visit({ store = {}, live = null, brokenStorage = false } = {}) {
  const dom = new JSDOM(HTML, {
    url: 'https://artifact.test/', runScripts: 'dangerously', pretendToBeVisual: true,
    beforeParse(w) {
      if (brokenStorage) {
        Object.defineProperty(w, 'localStorage', { get() { throw new w.DOMException('denied', 'SecurityError'); } });
        Object.defineProperty(w, 'sessionStorage', { get() { throw new w.DOMException('denied', 'SecurityError'); } });
      } else {
        Object.keys(store).forEach((k) => w.localStorage.setItem(k, store[k]));
      }
      if (live) {
        w.claude = { use: async () => ({ callTool: async () => ({ payload: { issues: live(JSON.parse(w.document.getElementById('payload').textContent)), hasNextPage: false } }) }) };
      }
    },
  });
  await sleep(200);
  return dom;
}
const doc = (d) => d.window.document;
const stored = (d) => { const o = {}; const s = d.window.localStorage; for (let i = 0; i < s.length; i++) o[s.key(i)] = s.getItem(s.key(i)); return o; };
const tab = (d) => doc(d).querySelector('.tabs [aria-selected="true"]').getAttribute('data-tab');
const shown = (d) => [...doc(d).querySelectorAll('#rows td.id')].map((td) => td.textContent);
const clickTab = (d, name) => doc(d).querySelector('button[data-tab="' + name + '"]').click();
function toggle(d, key, val, checked) {
  const box = doc(d).querySelector('input[data-key="' + key + '"][data-val="' + val + '"]');
  box.checked = checked; box.dispatchEvent(new d.window.Event('change', { bubbles: true }));
}
function toggleAll(d, key, checked) {
  const box = doc(d).querySelector('input[data-all="' + key + '"]');
  box.checked = checked; box.dispatchEvent(new d.window.Event('change', { bubbles: true }));
}
const liveOf = (extra = []) => (P) => Object.keys(P.nodes).map((id) => {
  const n = P.nodes[id];
  return { id, title: n.title, url: n.url, status: n.state_name, statusType: n.state,
    labels: (n.type ? [n.type] : []).concat(n.labels.map((l) => l.split('/').pop())), assignee: n.assignee,
    projectMilestone: n.milestone ? { name: n.milestone } : null };
}).concat(extra);

const star = (d, id) => doc(d).querySelector('button[data-fav="' + id + '"]');
const favToggle = (d) => doc(d).getElementById('fav-toggle');
const favCount = (d) => doc(d).getElementById('fav-count').textContent;

test('every row has a star; toggling it fills it and counts it in the sidebar', async () => {
  const d = await visit();
  clickTab(d, 'Staging');
  assert.equal(doc(d).querySelectorAll('#rows button[data-fav]').length, shown(d).length, 'one star per row');
  assert.equal(star(d, 'MS-2').getAttribute('aria-pressed'), 'false');
  assert.equal(favCount(d), '0');
  star(d, 'MS-2').click(); star(d, 'MS-7').click();
  assert.equal(star(d, 'MS-2').getAttribute('aria-pressed'), 'true');
  assert.equal(star(d, 'MS-2').textContent, '★');
  assert.equal(favCount(d), '2');
  star(d, 'MS-2').click();
  assert.equal(star(d, 'MS-2').getAttribute('aria-pressed'), 'false');
  assert.equal(favCount(d), '1');
});

test('the Favoris toggle shows only starred tickets and combines with tab and filters', async () => {
  const d = await visit();
  clickTab(d, 'Staging');
  star(d, 'MS-2').click(); star(d, 'MS-7').click(); star(d, 'MS-1').click();
  favToggle(d).click();
  assert.equal(favToggle(d).getAttribute('aria-pressed'), 'true');
  assert.deepEqual(shown(d), ['MS-2', 'MS-7', 'MS-1']);
  toggle(d, 'status', 'Done', false);
  assert.deepEqual(shown(d), ['MS-2', 'MS-7'], 'status filter still applies');
  toggle(d, 'type', 'Bug', false);
  assert.deepEqual(shown(d), ['MS-7'], 'type filter still applies');
  clickTab(d, 'Production');
  assert.deepEqual(shown(d).filter((id) => ['MS-2', 'MS-7', 'MS-1'].indexOf(id) < 0), [], 'only starred tickets, whatever the tab');
  favToggle(d).click();
  assert.ok(shown(d).length > 0, 'toggle off brings the other tickets back');
});

test('favourites and the toggle survive a reload, per project', async () => {
  let d = await visit();
  star(d, 'MS-2').click(); star(d, 'MS-6').click(); favToggle(d).click();
  const store = stored(d);
  store['linear-report:Another project'] = JSON.stringify({ tab: '__all', off: { status: [], type: [], label: [] }, favs: ['X-1'], onlyFav: false });
  d = await visit({ store });
  assert.equal(favToggle(d).getAttribute('aria-pressed'), 'true');
  assert.deepEqual(shown(d).sort(), ['MS-2', 'MS-6']);
  assert.equal(favCount(d), '2');
  assert.deepEqual(JSON.parse(stored(d)['linear-report:Another project']).favs, ['X-1'], 'the other project is untouched');
  star(d, 'MS-2').click();
  assert.deepEqual(JSON.parse(stored(d)['linear-report:Another project']).favs, ['X-1'], 'starring here does not leak there');
});

test('favourites survive the live refresh; a vanished ticket leaves no ghost and no crash', async () => {
  const store = { [KEY]: JSON.stringify({ tab: '__all', off: { status: [], type: [], label: [] }, favs: ['MS-2', 'GONE-9'], onlyFav: true }) };
  let d = await visit({ store, live: liveOf() });
  assert.equal(doc(d).getElementById('live').textContent.startsWith('Live'), true);
  assert.deepEqual(shown(d), ['MS-2']);
  assert.equal(favCount(d), '1', 'the ghost is not counted');
  assert.ok(!doc(d).querySelector('button[data-fav="GONE-9"]'), 'no ghost row');
  // live no longer knows MS-2: nothing shown, nothing thrown, the star stays stored
  d = await visit({ store: stored(d), live: (P) => liveOf()(P).filter((i) => i.id !== 'MS-2') });
  assert.deepEqual(shown(d), []);
  assert.equal(favCount(d), '0');
  assert.ok(doc(d).querySelector('#rows td.muted'), 'an empty-state row is shown');
  assert.deepEqual(JSON.parse(stored(d)[KEY]).favs, ['MS-2', 'GONE-9'], 'stored favourites are not pruned');
});

test('a malformed favs entry is ignored', async () => {
  const store = { [KEY]: JSON.stringify({ tab: '__all', favs: 'oops', onlyFav: 'yes' }) };
  const d = await visit({ store });
  assert.equal(favCount(d), '0');
  assert.equal(favToggle(d).getAttribute('aria-pressed'), 'false');
  assert.ok(shown(d).length > 0);
});

test('storage that throws: stars still work for the session and the viewer is told', async () => {
  const d = await visit({ brokenStorage: true });
  star(d, 'MS-2').click(); favToggle(d).click();
  assert.deepEqual(shown(d), ['MS-2']);
  assert.equal(favCount(d), '1');
  assert.ok(!doc(d).getElementById('store-note').hidden, 'the not-remembered note is visible');
});

test('the three filters live in a left sidebar, with a select-all box each', async () => {
  const d = await visit();
  const side = doc(d).querySelector('aside.sidebar');
  assert.ok(side, 'an aside.sidebar exists');
  ['status', 'type', 'label'].forEach((k) => {
    assert.ok(side.querySelector('details.dd input[data-all="' + k + '"]'), k + ' dropdown with its select-all box is in the sidebar');
  });
  assert.equal(doc(d).querySelectorAll('#toolbar details.dd').length, 0, 'no filter left in the panel toolbar');
});

test('filters, counts, progress and table move together', async () => {
  const d = await visit();
  clickTab(d, 'Staging');
  assert.deepEqual(shown(d), ['MS-2', 'MS-6', 'MS-7', 'MS-1']);
  toggle(d, 'status', 'Done', false);
  assert.deepEqual(shown(d), ['MS-2', 'MS-6', 'MS-7']);
  assert.match(doc(d).getElementById('count').textContent, /^3 ticket\(s\) affiché\(s\) sur 4/);
  assert.match(doc(d).getElementById('bar-txt').textContent, /^0 terminés sur 3/);
  toggle(d, 'type', 'Bug', false);
  assert.deepEqual(shown(d), ['MS-7']);
  toggleAll(d, 'label', false);
  assert.deepEqual(shown(d), [], 'every label unchecked hides everything');
  toggleAll(d, 'label', true);
  assert.deepEqual(shown(d), ['MS-7']);
});

test('tab and every filter survive a reload and a visit to another project', async () => {
  let d = await visit();
  clickTab(d, 'Staging'); toggle(d, 'status', 'Done', false); toggle(d, 'type', 'Bug', false); toggle(d, 'label', 'repo/hub', false);
  const store = stored(d);
  store['linear-report:Another project'] = JSON.stringify({ tab: 'Production', off: { status: ['Todo'], type: [], label: [] } });
  d = await visit({ store });
  assert.equal(tab(d), 'Staging');
  assert.deepEqual(shown(d), ['MS-7']);
  assert.ok(doc(d).querySelector('input[data-key="status"][data-val="Done"]:not(:checked)'));
  assert.ok(doc(d).querySelector('input[data-key="label"][data-val="repo/hub"]:not(:checked)'));
  assert.equal(JSON.parse(stored(d)['linear-report:Another project']).tab, 'Production', 'the other project is untouched');
});

test('a selection survives the live refresh, including a milestone only live knows', async () => {
  const extra = [{ id: 'MS-20', title: 'Hotfix', url: null, status: 'Todo', statusType: 'unstarted', labels: [], assignee: null, projectMilestone: { name: 'Hotfix week' } }];
  let d = await visit({ live: liveOf(extra) });
  assert.equal(doc(d).getElementById('live').textContent.startsWith('Live'), true);
  clickTab(d, 'Hotfix week'); toggle(d, 'status', 'Todo', false);
  const store = stored(d);
  // reopen: the page paints from the snapshot first, then the live data brings the milestone back
  d = await visit({ store, live: liveOf(extra) });
  assert.equal(tab(d), 'Hotfix week', 'tab restored once live data knows the milestone');
  assert.ok(doc(d).querySelector('input[data-key="status"][data-val="Todo"]:not(:checked)'));
  // reopen while live is down: the tab falls back to "all" for display only, nothing is erased
  d = await visit({ store });
  assert.equal(tab(d), '__all');
  toggle(d, 'status', 'Done', false);
  assert.equal(JSON.parse(stored(d)[KEY]).tab, 'Hotfix week', 'the remembered tab is kept while its milestone is missing');
});

test('stored values missing from the data neither crash nor re-check everything', async () => {
  const store = { [KEY]: JSON.stringify({ tab: 'Gone', off: { status: ['Done', 'Ghost'], type: 'oops', label: ['Ghost'] } }) };
  const d = await visit({ store });
  assert.equal(tab(d), '__all');
  assert.ok(doc(d).querySelector('input[data-key="status"][data-val="Done"]:not(:checked)'), 'Done is still unchecked');
  assert.ok(!shown(d).includes('MS-1'));
  toggle(d, 'status', 'Todo', false);
  assert.deepEqual(JSON.parse(stored(d)[KEY]).off.status.sort(), ['Done', 'Ghost', 'Todo'], 'unknown values are kept');
});

test('"Tout décocher" in one tab keeps what was unchecked in another', async () => {
  const d = await visit();
  clickTab(d, 'Staging'); toggle(d, 'status', 'Done', false);
  clickTab(d, 'Production'); toggleAll(d, 'status', false);
  assert.ok(JSON.parse(stored(d)[KEY]).off.status.includes('Done'));
  toggleAll(d, 'status', true);
  clickTab(d, 'Staging');
  assert.ok(doc(d).querySelector('input[data-key="status"][data-val="Done"]:not(:checked)'), 'Done still unchecked in Staging');
});

test('storage that throws: no crash, filters still work, the viewer is told', async () => {
  const d = await visit({ brokenStorage: true });
  clickTab(d, 'Staging'); toggle(d, 'status', 'Done', false);
  assert.deepEqual(shown(d), ['MS-2', 'MS-6', 'MS-7']);
  const note = doc(d).getElementById('store-note');
  assert.ok(note && !note.hidden, 'a visible note says the selection is not remembered');
});
