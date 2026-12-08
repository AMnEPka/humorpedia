import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import ModuleRenderer from './ModuleRenderer';
import { DesignPilotProvider } from '../design-p4/DesignPilot';

jest.mock('../utils/api', () => ({ __esModule: true, publicApi: {}, default: {} }));

test('a legacy KVN table is in its own named keyboard-scroll region in P4', async () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/kvn/league/lampa/lampa-finals?design=p4']}>
      <DesignPilotProvider>
        <ModuleRenderer module={{ type: 'text_block', data: {
          title: 'Финал', content: '<table id="results" width="900"><tr><td>Результаты</td></tr></table>',
        } }} />
      </DesignPilotProvider>
    </MemoryRouter>));
    const table = host.querySelector('table#results');
    expect(table.parentElement.getAttribute('role')).toBe('region');
    expect(table.parentElement.getAttribute('tabindex')).toBe('0');
    expect(table.parentElement.getAttribute('aria-label')).toBe('Финал');
  } finally {
    await act(async () => root.unmount());
    host.remove();
    sessionStorage.clear();
  }
});
