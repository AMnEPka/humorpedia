/** @jest-environment node */
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import PilotTags from '../design-p4/PilotTags';
import { TeamTags } from '../design-p4/TeamProfile';
import { TagsCloudModule } from '@/components/SystemModules';
import ModuleRenderer from './ModuleRenderer';

jest.mock('../utils/api', () => ({ __esModule: true, default: {}, publicApi: {} }));

const tags = Array.from({ length: 9 }, (_, index) => `Тег ${index + 1}`);
const variants = [
  ['профиль', <TeamTags tags={tags} />],
  ['карточка', <PilotTags tags={tags} />],
  ['модуль tags', <ModuleRenderer module={{ type: 'tags', data: { tags } }} />],
  ...['badges', 'links', 'cloud'].map(style => [
    `tags_cloud ${style}`, <TagsCloudModule data={{ tags }} moduleData={{ style }} />,
  ]),
];

test.each(variants)('%s сохраняет все адреса и согласованное управление в серверном HTML', (_name, element) => {
  const render = () => renderToStaticMarkup(<MemoryRouter>{element}</MemoryRouter>);
  const html = render();
  expect(html).toBe(render());
  expect(html).toContain('data-expanded="false"');
  expect(html).toContain('aria-expanded="false"');
  const controlledId = html.match(/aria-controls="([^"]+)"/)[1];
  expect(html).toContain(`id="${controlledId}"`);
  for (const tag of tags) expect(html).toContain(`/tags/${encodeURIComponent(tag)}`);
});
