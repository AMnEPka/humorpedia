import { Clapperboard } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ProjectResultList } from './ShowAppearances';

export const TEAM_PROJECTS_TITLE = 'Участие членов команды в других проектах';

const LEGACY_PROJECT_TITLES = [
  'сторонние проекты команды после/во время игры в квн',
  'сторонние проекты команды после или во время игры в квн',
  TEAM_PROJECTS_TITLE.toLowerCase(),
];

export function isTeamProjectsModule(module) {
  if (module?.type !== 'text_block') return false;
  const title = String(module.data?.title || '').trim().toLowerCase().replace(/\s+/g, ' ');
  return LEGACY_PROJECT_TITLES.includes(title);
}

export function hasManualTeamProjects(modules = []) {
  return modules.some((module) => String(module.data?.content || '').trim());
}

function manualProjectHtml(content) {
  if (typeof DOMParser === 'undefined') return content;
  const doc = new DOMParser().parseFromString(content, 'text/html');
  let changed = false;
  doc.body.querySelectorAll('a[href]').forEach((link) => {
    let target;
    const base = typeof window !== 'undefined' ? window.location.origin : 'https://humorpedia.ru';
    try { target = new URL(link.getAttribute('href'), base); } catch { return; }
    if (!['http:', 'https:'].includes(target.protocol)
        || !['humorpedia.ru', 'www.humorpedia.ru', new URL(base).hostname].includes(target.hostname)
        || !/^\/(?:shows\/|kvn\/teams\/)/.test(target.pathname)) return;
    const match = /^(\s*(?:шоу\s*)?«)(.+)(»\s*)$/i.exec(link.textContent);
    if (!match) return;
    // Убираем только текст по краям ссылки, сохраняя теги внутри названия.
    const walker = doc.createTreeWalker(link, 4);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    let prefix = match[1].length;
    nodes.forEach((node) => {
      const length = Math.min(prefix, node.textContent.length);
      node.textContent = node.textContent.slice(length);
      prefix -= length;
    });
    let suffix = match[3].length;
    [...nodes].reverse().forEach((node) => {
      const length = Math.min(suffix, node.textContent.length);
      node.textContent = node.textContent.slice(0, node.textContent.length - length);
      suffix -= length;
    });
    link.before(doc.createTextNode(match[1]));
    link.after(doc.createTextNode(match[3]));
    link.classList.add('text-blue-700', 'underline', 'underline-offset-2');
    changed = true;
  });
  return changed ? doc.body.innerHTML : content;
}

export function groupTeamProjects(items = []) {
  const people = new Map();
  items.forEach((project) => {
    (project.members || []).forEach((member) => {
      const id = member.person_id || member.person_url || member.person_name;
      if (!people.has(id)) people.set(id, { id, name: member.person_name, projects: [] });
      const person = people.get(id);
      person.projects.push({
        ...member,
        show_id: project.show_id,
        show_title: project.show_title,
        show_url: project.show_url,
      });
    });
  });
  return [...people.values()]
    .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ru'));
}

export default function TeamProjects({ items = [], manualModules = [] }) {
  const manual = manualModules.filter((module) => String(module.data?.content || '').trim());
  if (!items.length && !manual.length) return null;

  return (
    <Card id="section-team-projects" className="scroll-mt-20">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Clapperboard className="h-5 w-5 text-blue-600" /> {TEAM_PROJECTS_TITLE}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <TeamProjectsContent items={items} manualModules={manual} />
      </CardContent>
    </Card>
  );
}

export function TeamProjectsContent({ items = [], manualModules = [] }) {
  const manual = manualModules.filter((module) => String(module.data?.content || '').trim());
  const people = groupTeamProjects(items);
  return <>
        {items.length > 0 && (
          <div>
            <ul className="space-y-4">
              {people.map((person) => (
                <li key={person.id} data-project-person={person.id}>
                  <p className="font-semibold text-gray-900">{person.name}</p>
                  <div className="mt-1.5 pl-4"><ProjectResultList items={person.projects} /></div>
                </li>
              ))}
            </ul>
          </div>
        )}

        {manual.length > 0 && (
          <div className={items.length > 0 ? 'border-t pt-4' : ''}>
            <div className="space-y-4">
              {manual.map((module) => (
                <div
                  key={module.id}
                  className="prose prose-blue max-w-none overflow-x-auto break-words"
                  dangerouslySetInnerHTML={{ __html: manualProjectHtml(module.data?.content || '') }}
                />
              ))}
            </div>
          </div>
        )}
  </>;
}
