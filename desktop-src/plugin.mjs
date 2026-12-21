// Chat-to-Action Tracker (CAT), sidebar half. A "CAT" button in the sidebar. It asks this plugin's backend to redraw the
// board from the Hermes Kanban and Projects, then opens the board in hermes-genui (the page the backend keeps).
// Only @hermes/plugin-sdk and React are used. The board itself is drawn by hermes-genui, not here.
import {host, ROUTES_AREA, SIDEBAR_NAV_AREA, PALETTE_AREA} from '@hermes/plugin-sdk';
import {createElement as h, useState, useEffect, useCallback, useRef} from 'react';

// When the board was last opened automatically. Pressing Back from the board lands here again; within the cooldown
// the page waits for a click instead of bouncing you straight back into the board.
const lastAutoOpen = {at: 0};

// ctx.rest rejects with "<status>: <body>"; turn that into one plain sentence.
function explain(error) {
  const raw = String((error && error.message) || error || '');
  const status = (raw.match(/(?:^|\s)(\d{3}):/) || [])[1];
  const jsonAt = raw.indexOf('{');
  if (jsonAt >= 0) {
    try {
      const body = JSON.parse(raw.slice(jsonAt));
      if (body && typeof body.message === 'string') return body.message;
      if (status === '404') return 'CAT is installed, but Hermes has not started its backend yet. Restart Hermes once, then open CAT again.';
    } catch (_) { /* fall through */ }
  }
  return 'CAT could not draw the board just now. Try again in a moment.';
}

const box = {padding: '32px', maxWidth: '640px', margin: '0 auto', lineHeight: 1.5};

function Launcher({ctx}) {
  const [state, setState] = useState({phase: 'working'});
  const alive = useRef(true);
  const run = useCallback((auto) => {
    setState({phase: 'working'});
    ctx.rest('/refresh', {method: 'POST'}).then((result) => {
      const path = result && result.page_path;
      if (!result || result.ok !== true || typeof path !== 'string' || !path.startsWith(CONFIG.boardPathPrefix)) {
        throw new Error('unexpected answer');
      }
      if (!alive.current) return;
      setState({phase: 'ready', path, result});
      if (auto && Date.now() - lastAutoOpen.at > CONFIG.autoOpenCooldownMs) {
        lastAutoOpen.at = Date.now();
        host.navigate(path);
      }
    }).catch((error) => {
      if (alive.current) setState({phase: 'error', message: explain(error)});
    });
  }, [ctx]);
  useEffect(() => {
    alive.current = true;
    run(true);
    return () => { alive.current = false; };
  }, [run]);
  const button = (label, onClick) => h('button', {type: 'button', onClick, style: {padding: '6px 14px', marginRight: '8px'}}, label);
  let body;
  if (state.phase === 'working') {
    body = h('p', {role: 'status'}, 'Drawing your board from your Hermes projects and Kanban…');
  } else if (state.phase === 'error') {
    body = h('div', null, h('p', {role: 'alert'}, state.message), button('Try again', () => run(false)));
  } else {
    const r = state.result;
    body = h('div', null,
      h('p', {role: 'status'}, 'The board is ready' + (Array.isArray(r.tabs) ? ' (' + r.tabs.length + ' tabs).' : '.')),
      button('Open ' + CONFIG.fullName, () => host.navigate(state.path)),
      button('Redraw', () => run(false)));
  }
  return h('main', {style: box, 'data-cat': 'launcher'}, h('h1', null, '🐱 ' + CONFIG.fullName), body);
}

export default {
  id: CONFIG.pluginId,
  name: CONFIG.name,
  register(ctx) {
    ctx.register({id: 'page', area: ROUTES_AREA, data: {path: CONFIG.route}, render: () => h(Launcher, {ctx})});
    ctx.register({id: 'nav', area: SIDEBAR_NAV_AREA, order: CONFIG.sidebarOrder, data: {path: CONFIG.route, label: CONFIG.name, codicon: 'project'}});
    ctx.register({id: 'open', area: PALETTE_AREA, data: {id: CONFIG.pluginId + '.open', label: 'Open ' + CONFIG.fullName, keywords: ['cat', 'chat', 'action', 'tracker', 'catch', 'board', 'projects'], run: () => host.navigate(CONFIG.route)}});
  },
};
