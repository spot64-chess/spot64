(name, a, b) => {
  const reply = value => JSON.stringify({ value });
  const fail = error => JSON.stringify({ error });
  const shown = node => node.checkVisibility({ visibilityProperty: true });
  const find = target => {
    try {
      const node = document.querySelector(target);
      if (node) return node;
    } catch { /* not a selector: look for the text */ }
    const controls = [...document.querySelectorAll('button, a, label, summary, [role="button"], [role="tab"], [role="radio"]')].filter(shown);
    const words = node => (node.getAttribute('aria-label') ?? node.textContent ?? '').trim();
    return controls.find(node => words(node) === target) ?? null;
  };
  try {
    if (['click', 'type', 'key'].includes(name) && location.pathname.startsWith('/settings')) {
      return fail('Control cannot change the settings');
    }
    if (name === 'status') {
      return reply({ path: location.pathname, title: document.title, width: innerWidth, height: innerHeight, ratio: devicePixelRatio });
    }
    if (name === 'open') {
      history.pushState(null, '', a);
      dispatchEvent(new PopStateEvent('popstate', { state: null }));
      return reply({ path: location.pathname });
    }
    if (name === 'key') {
      const target = document.activeElement ?? document.body;
      for (const type of ['keydown', 'keyup']) target.dispatchEvent(new KeyboardEvent(type, { key: a, bubbles: true, cancelable: true }));
      return reply(true);
    }
    if (name === 'read' && !a) return reply(document.body.innerText);
    if (name === 'enter-move' || name === 'move-piece' || name === 'move-arrived') {
      if (!/^[a-h][1-8]$/.test(a) || !/^[a-h][1-8]$/.test(b) || a === b) return fail('Choose two different board squares');
      if (location.pathname.startsWith('/settings')) return fail('Control cannot change the settings');
      const board = document.querySelector('cg-board')?.closest('.coach-board');
      if (!board) return fail('The page has no board');
      const pieces = [...board.querySelectorAll('[aria-label="Pieces by square"] li')];
      const occupant = square => pieces.map(node => node.textContent).find(text => text.startsWith(square + ': '))?.slice(4);
      if (name === 'move-arrived') return reply(occupant(a) ? null : occupant(b) ?? null);
      const piece = occupant(a);
      if (!piece) return fail('There is no piece on the starting square');
      if (name === 'move-piece') return reply(piece);
      const form = board.querySelector('form[aria-label="Enter chess move"]');
      if (!form) return fail('This board does not accept typed moves');
      const input = form.querySelector('input');
      if (input.readOnly || form.querySelector('button[type="submit"]').disabled) return fail('The board is not accepting moves');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, a + b);
      input.dispatchEvent(new Event('input', { bubbles: true }));
      form.requestSubmit();
      return reply(piece);
    }
    if (name === 'square') {
      const board = document.querySelector('cg-board');
      if (!board || !/^[a-h][1-8]$/.test(a)) return fail('The page has no board or the square is unknown');
      if (location.pathname.startsWith('/settings')) return fail('Control cannot change the settings');
      board.scrollIntoView({ block: 'nearest' });
      const { x, y, width, height } = board.getBoundingClientRect();
      const black = board.closest('.orientation-black') !== null;
      const file = a.charCodeAt(0) - 97;
      const row = 8 - Number(a[1]);
      return reply({ x: x + ((black ? 7 - file : file) + 0.5) * width / 8, y: y + ((black ? 7 - row : row) + 0.5) * height / 8 });
    }
    const node = find(a);
    if (!node) return fail('Nothing on the page matches the target');
    if (name === 'read') return reply(node.innerText ?? node.textContent);
    if (name === 'measure') {
      const { x, y, width, height } = node.getBoundingClientRect();
      return reply({ x, y, width, height });
    }
    if (!shown(node)) return fail('The target is not visible');
    if (name === 'click') {
      if (node.disabled) return fail('The target is disabled');
      node.scrollIntoView({ block: 'nearest' });
      node.focus?.();
      node.click();
      return reply(true);
    }
    if (name === 'type') {
      const kind = [HTMLInputElement, HTMLTextAreaElement, HTMLSelectElement].find(type => node instanceof type);
      if (!kind) return fail('The target does not take text');
      node.focus();
      Object.getOwnPropertyDescriptor(kind.prototype, 'value').set.call(node, b);
      node.dispatchEvent(new Event('input', { bubbles: true }));
      node.dispatchEvent(new Event('change', { bubbles: true }));
      return reply(true);
    }
    return fail('Unknown action');
  } catch (error) {
    return fail(String(error));
  }
}
