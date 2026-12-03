import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { StageSection } from './StageSection';

jest.mock('./GameTable', () => ({ GameTable: () => <div>Протокол игры</div> }));

test('a canonical protocol fragment opens its collapsed game in the public season design', async () => {
  const host = document.createElement('div');
  const root = createRoot(host);
  document.body.appendChild(host);
  window.history.replaceState(null, '', '/kvn/1l-kvn/1l-2018#game-first%20%2F%20%23');
  try {
    await act(async () => root.render(<StageSection collapsible protocolGameIds={['first / #', 'second']} stage={{
      name: '1/4 финала', games: [{ name: 'Первая 1/4 финала' }, { name: 'Вторая 1/4 финала' }],
    }} />));
    const first = host.querySelectorAll('details')[0];
    const second = host.querySelectorAll('details')[1];
    expect(first.id).toBe('game-first / #');
    expect(first.open).toBe(true);
    expect(first.querySelector('strong').textContent).toBe('Первый четвертьфинал');
    expect(second.open).toBe(false);
    window.history.replaceState(null, '', '#game-second');
    await act(async () => window.dispatchEvent(new Event('hashchange')));
    expect(second.open).toBe(true);
  } finally {
    await act(async () => root.unmount());
    host.remove();
    window.history.replaceState(null, '', '/');
  }
});
