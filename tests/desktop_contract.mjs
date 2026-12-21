// Runtime check of desktop/plugin.js against a stand-in for the Hermes Desktop plugin host.
//   HERMES_DESKTOP_NODE_MODULES=<folder holding react, react-dom and jsdom> node tests/desktop_contract.mjs
// (Hermes Desktop's own apps/desktop/node_modules has all three.) Without that variable the check says so and exits 0.
// It proves what a validator cannot: the bundle links against the SDK names it imports, registers a sidebar button, a page
// and a palette entry under the plugin's id, and the page behaves (opens the board, explains failures, no bounce-back).
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const modules = process.env.HERMES_DESKTOP_NODE_MODULES;
if (!modules) {
  console.log('SKIP desktop_contract: set HERMES_DESKTOP_NODE_MODULES to a folder with react, react-dom and jsdom');
  process.exit(0);
}
const req = createRequire(modules.replace(/\/?$/, '/') + 'package.json');
const React = req('react');
const {createRoot} = req('react-dom/client');
const {JSDOM} = req('jsdom');

const dom = new JSDOM('<!doctype html><div id="root"></div>', {pretendToBeVisual: true});
for (const k of ['window', 'document', 'navigator', 'Element', 'Node', 'Event', 'EventTarget', 'MouseEvent', 'HTMLElement']) {
  Object.defineProperty(globalThis, k, {value: dom.window[k], configurable: true, writable: true});
}
globalThis.requestAnimationFrame = (f) => setTimeout(f, 0);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const bundle = readFileSync(fileURLToPath(new URL('../desktop/plugin.js', import.meta.url)), 'utf8');

// The host lets a plugin import only these two specifiers.
const imports = [...bundle.matchAll(/^import\s.+?from\s+'([^']+)';?$/gm)].map((m) => m[1]);
assert.deepEqual([...new Set(imports)].sort(), ['@hermes/plugin-sdk', 'react']);
for (const banned of ['setDis' + 'played', 'project' + 'Scope', 'querySelector', 'fetch(', 'XMLHttpRequest', '127.0.0.' + '1']) {
  assert.ok(!bundle.includes(banned), 'bundle must not contain ' + banned);
}

const navigations = [];
const SDK = {
  host: {navigate: (p) => navigations.push(p)},
  ROUTES_AREA: 'routes', SIDEBAR_NAV_AREA: 'sidebar.nav', PALETTE_AREA: 'palette',
};
globalThis.__SDK__ = SDK;
globalThis.__REACT__ = React;
// Link exactly the names the bundle imports; a name the host does not export would fail here.
const linked = bundle.replace(/^import\s+\{([^}]*)\}\s+from\s+'@hermes\/plugin-sdk';?$/m, (_, names) => {
  for (const n of names.split(',').map((s) => s.trim()).filter(Boolean)) assert.ok(n in SDK, 'SDK has no export ' + n);
  return `const {${names}} = globalThis.__SDK__;`;
}).replace(/^import\s+\{([^}]*)\}\s+from\s+'react';?$/m, (_, names) => {
  for (const n of names.split(',').map((s) => s.trim().split(' as ')[0]).filter(Boolean)) {
    assert.ok(n in React, 'React has no export ' + n);
  }
  return `const {${names.replace(/(\w+) as (\w+)/, '$1: $2')}} = globalThis.__REACT__;`;
});
const plugin = (await import('data:text/javascript;base64,' + Buffer.from(linked).toString('base64'))).default;

assert.equal(plugin.id, 'chat-to-action-tracker');
assert.equal(typeof plugin.register, 'function');

const registered = [];
let restImpl = async () => { throw new Error('not set'); };
const restCalls = [];
plugin.register({
  register: (r) => { registered.push(r); return () => {}; },
  rest: async (path, init) => { restCalls.push([path, init]); return restImpl(path, init); },
});

const by = (area) => registered.filter((r) => r.area === area);
assert.equal(registered.length, 3);
assert.equal(by('sidebar.nav')[0].data.label, 'CAT');
assert.equal(by('sidebar.nav')[0].data.path, '/chat-to-action-tracker');
assert.equal(by('routes')[0].data.path, '/chat-to-action-tracker');
assert.equal(by('palette')[0].data.id, 'chat-to-action-tracker.open');
by('palette')[0].data.run();
assert.deepEqual(navigations.splice(0), ['/chat-to-action-tracker']);

const flush = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 5)); };
async function mount() {
  const el = dom.window.document.getElementById('root');
  el.replaceChildren();
  const root = createRoot(el);
  const errors = [];
  const orig = console.error;
  console.error = (...a) => errors.push(a.join(' '));
  await React.act(async () => { root.render(by('routes')[0].render()); await flush(); });
  console.error = orig;
  assert.deepEqual(errors, [], 'no React warnings');
  return {text: () => el.textContent, el, unmount: () => React.act(() => root.unmount())};
}

// 1. works: asks the backend, opens the board once
restImpl = async () => ({ok: true, page_path: '/genui-board/chat-to-action-tracker', tabs: ['Portfolio', 'Harbor Workshops']});
let view = await mount();
assert.deepEqual(restCalls[0], ['/refresh', {method: 'POST'}]);
assert.deepEqual(navigations.splice(0), ['/genui-board/chat-to-action-tracker']);
assert.match(view.text(), /The board is ready \(2 tabs\)/);
await view.unmount();

// 2. Back button within the cooldown: no second bounce, but a button to open it
view = await mount();
assert.deepEqual(navigations, []);
const open = [...view.el.querySelectorAll('button')].find((b) => /Open Chat-to-Action Tracker/.test(b.textContent));
assert.ok(open, 'an Open button is shown');
await React.act(async () => { open.dispatchEvent(new dom.window.MouseEvent('click', {bubbles: true})); });
assert.deepEqual(navigations.splice(0), ['/genui-board/chat-to-action-tracker']);
await view.unmount();

// 3. the backend's own plain message is shown
restImpl = async () => { throw new Error('503: ' + JSON.stringify({ok: false, error: 'genui-missing', message: 'Install hermes-genui, then try again.'})); };
view = await mount();
assert.match(view.text(), /Install hermes-genui, then try again\./);
assert.deepEqual(navigations, []);
assert.ok([...view.el.querySelectorAll('button')].some((b) => /Try again/.test(b.textContent)));
await view.unmount();

// 4. an unmounted backend route (host's generic 404) says "restart Hermes", never "no data"
restImpl = async () => { throw new Error('404: {"detail":"Not Found"}'); };
view = await mount();
assert.match(view.text(), /Restart Hermes once/);
await view.unmount();

// 5. a nonsense answer, or a path outside the board prefix, is refused instead of navigated to
for (const answer of [{}, {ok: true, page_path: 'https://example.invalid/'}, {ok: false, page_path: '/genui-board/x'}]) {
  restImpl = async () => answer;
  view = await mount();
  assert.match(view.text(), /could not draw the board/);
  assert.deepEqual(navigations, []);
  await view.unmount();
}

console.log('desktop_contract: OK');
