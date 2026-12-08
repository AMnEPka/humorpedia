// Synthetic opt-in module pages through real HTTP, React and admin save/reload.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

module.exports = async function runKvnModulesSmoke({ browser, context, base, output, status }) {
  const baseUrl = new URL(base.href || String(base));
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(baseUrl.hostname));
  const live = await context.request.get(new URL('/__browser_smoke__/status', baseUrl).href);
  assert.deepEqual(await live.json(), status);
  assert.equal(status.run_id, process.env.SMOKE_RUN_ID);
  const editor = await context.newPage();
  const errors = [];
  editor.on('pageerror', error => errors.push(error.message));
  editor.setDefaultTimeout(20000);
  await editor.goto('/admin');
  const token = await editor.evaluate(() => localStorage.getItem('admin_token'));
  assert.ok(token);
  const api = async (route, method = 'GET', data) => {
    const response = await context.request.fetch(new URL('/api' + route, baseUrl).href, {
      method, headers: { Authorization: 'Bearer ' + token }, ...(data === undefined ? {} : { data }),
    });
    const body = await response.json();
    assert.equal(response.status(), 200, route + ': ' + JSON.stringify(body));
    return body;
  };
  const root = await api('/content/kvn/kvn?raw=true');
  const league = await api('/content/kvn/vl-kvn?raw=true');
  const prefix = 'r13r-' + status.run_id.slice(0, 8);
  const parent = await api('/content/kvn', 'POST', {
    title: 'R13r overview parent', name: 'R13r overview parent', slug: prefix,
    parent_id: root.id, status: 'published', page_format: 'modules',
  });
  const make = async (slug, parentId, name, marked = true, nextPath = '') => {
    const created = await api('/content/kvn', 'POST', {
      title: name, name, slug, parent_id: parentId, status: 'published',
      ...(marked ? { page_format: 'modules' } : {}),
      modules: [{ id: 'r13r-body', type: 'text_block', order: 0, visible: true,
        data: { content: '<h2>' + name + ' body</h2><table><tbody><tr><td>R13r cell</td></tr></tbody></table>' +
          (nextPath ? '<a href="' + nextPath + '">R13r authored next</a>' : '') } }],
    });
    return api('/content/kvn/' + created.id + '?raw=true');
  };
  const firstPath = '/kvn/' + prefix + '/2021';
  const secondPath = '/kvn/' + prefix + '/overview-2022';
  const first = await make('2021', parent.id, 'R13r overview 2021', true, secondPath);
  const second = await make('overview-2022', parent.id, 'R13r overview 2022');
  const tv = await make(prefix + '-2023', league.id, 'R13r TV-shaped overview');
  const plain = await api('/content/kvn/r13r-unmarked-control?raw=true');
  for (const item of [first, second, tv]) {
    assert.equal(item.page_format, 'modules');
    assert.ok(!Object.hasOwn(item, 'season_data'));
    for (let read = 0; read < 2; read++) {
      const byPath = await api('/content/kvn/by-path/' + item.full_path);
      assert.equal(byPath.page_format, 'modules');
      assert.ok(!Object.hasOwn(byPath, 'season_data'));
      assert.deepEqual(byPath.modules, item.modules);
    }
    const canonical = await context.request.get(new URL('/api/competitions/seasons/by-page/' + item.id, baseUrl).href,
      { headers: { Authorization: 'Bearer ' + token } });
    assert.equal(canonical.status(), 404);
  }
  const anonymous = await browser.newContext({ baseURL: baseUrl.href });
  const page = await anonymous.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(20000);
  try {
    for (const width of [390, 1120]) {
      await page.setViewportSize({ width, height: 900 });
      for (const item of [first, second, tv, plain]) {
        await page.goto('/' + item.full_path);
        await page.getByRole('heading', { name: item.name + ' body', exact: true }).waitFor();
        assert.equal(await page.locator('table').count(), 1);
        assert.equal(await page.getByText('R13r cell', { exact: true }).count(), 1);
      }
    }
    await page.goto('/kvn/' + prefix);
    await page.getByRole('heading', { name: 'Подразделы', exact: true }).locator('..')
      .getByText(first.name, { exact: true }).click();
    await page.waitForURL('**' + firstPath);
    await page.getByRole('link', { name: 'R13r authored next', exact: true }).click();
    await page.waitForURL('**' + secondPath);
    await page.getByRole('heading', { name: second.name + ' body', exact: true }).waitFor();
    await page.getByRole('link', { name: 'R13r overview parent', exact: true }).click();
    await page.waitForURL('**/kvn/' + prefix);
    await page.getByRole('heading', { name: 'R13r overview parent', exact: true }).waitFor();
    await editor.goto('/admin/kvn/' + first.id);
    await editor.getByRole('button', { name: 'Сохранить', exact: true }).waitFor();
    assert.equal(await editor.getByRole('button', { name: 'Создать шаблон сезона', exact: true }).count(), 0);
    const saved = editor.waitForResponse(r => r.request().method() === 'PUT' && r.url().endsWith('/api/content/kvn/' + first.id));
    await editor.getByRole('button', { name: 'Сохранить', exact: true }).click();
    const response = await saved;
    assert.equal(response.status(), 200);
    assert.equal(response.request().postDataJSON().page_format, 'modules');
    assert.equal((await response.json()).page_format, 'modules');
    await editor.reload();
    await editor.getByRole('button', { name: 'Сохранить', exact: true }).waitFor();
    const reloaded = await api('/content/kvn/' + first.id + '?raw=true');
    assert.equal(reloaded.page_format, 'modules');
    assert.ok(!reloaded.season_data);
    await page.goto(firstPath);
    await page.getByRole('heading', { name: first.name + ' body', exact: true }).waitFor();
    await page.screenshot({ path: path.join(output, 'kvn-modules.png'), fullPage: true });
    assert.deepEqual(errors, []);
    await fs.writeFile(path.join(output, 'kvn-modules.json'), JSON.stringify({
      status: 'passed', run_id: status.run_id, cases: 4, widths: [390, 1120],
      cache_reads_per_marked_page: 2, navigation_clicks: 3, admin_save_reload: true, page_errors: errors,
    }, null, 2));
    console.log('PASS: R13r modules, dated/TV paths, cache, children/authored/breadcrumb clicks, admin save/reload');
  } finally {
    await anonymous.close();
    await editor.close();
  }
};
