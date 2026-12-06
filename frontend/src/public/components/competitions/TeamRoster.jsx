import { Link } from 'react-router-dom';
import { Users } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { rosterPortraitUrl } from './RosterPortrait';
import { personHref, yearsLabel } from './labels';

function linkRosterName(element, member, doc) {
  const href = personHref(member.person);
  const namePattern = member.person_name.trim().split(/\s+/)
    .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+');
  const match = new RegExp(`^\\s*(${namePattern})`).exec(element.textContent);
  if (!match) return;
  const from = match[0].length - match[1].length;
  const to = match[0].length;
  const walker = doc.createTreeWalker(element, 4);
  const nodes = [];
  let offset = 0;
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const end = offset + node.textContent.length;
    if (end > from && offset < to) nodes.push({ node, start: offset, end });
    offset = end;
  }
  const sourceLinks = [...new Set(nodes.map(({ node }) => node.parentElement.closest('a')).filter(Boolean))];
  // Ручное решение действует и в архивном HTML. Ссылки в пояснении остаются исходными.
  if (member.roster_section || member.matched_by === 'manual' || member.person_link_disabled || (member.person_id && !member.person)) sourceLinks.forEach(link => {
    if (href) link.setAttribute('href', href);
    else link.replaceWith(...link.childNodes);
  });
  if (!href || !nodes.length || sourceLinks.length) return;
  const range = doc.createRange();
  range.setStart(nodes[0].node, from - nodes[0].start);
  const last = nodes[nodes.length - 1];
  range.setEnd(last.node, to - last.start);
  const link = doc.createElement('a');
  link.setAttribute('href', href);
  link.className = 'text-blue-700 underline';
  link.appendChild(range.extractContents());
  range.insertNode(link);
}

// Неполный импорт состава остаётся исходным HTML. Размечаем только подтверждённые
// записи именно этого модуля, не принимая пояснительные абзацы за участников.
export function rosterHtml(content, members, moduleId) {
  const known = [...(members?.current || []), ...(members?.former || [])]
    .filter((member) => member.source_ref === moduleId && member.person_name);
  if (!known.length || typeof DOMParser === 'undefined') return content;
  const doc = new DOMParser().parseFromString(content, 'text/html');
  let changed = false;
  [...doc.body.querySelectorAll('li, p, div')].forEach((element) => {
    if (element.querySelector('li, p, div')) return;
    const text = element.textContent.replace(/\s+/g, ' ').trim();
    const member = known.find((row) => {
      const name = row.person_name.replace(/\s+/g, ' ').trim();
      const rest = text.slice(name.length);
      return text.startsWith(name) && (!rest || /^[\s*([,;:.–—-]/.test(rest));
    });
    if (!member) return;
    linkRosterName(element, member, doc);
    const body = doc.createElement('span');
    body.className = 'team-roster-member';
    while (element.firstChild) body.appendChild(element.firstChild);
    const marker = doc.createElement('span');
    marker.className = 'team-roster-marker hp-team-member-marker';
    marker.setAttribute('aria-hidden', 'true');
    const photo = rosterPortraitUrl(member);
    if (photo) {
      const portrait = doc.createElement('img');
      portrait.className = 'hp-team-member-photo';
      portrait.setAttribute('src', photo);
      portrait.setAttribute('alt', '');
      portrait.setAttribute('width', '36');
      portrait.setAttribute('height', '36');
      portrait.setAttribute('loading', 'lazy');
      marker.appendChild(portrait);
    }
    element.classList.add('team-roster-entry');
    const owningListItem = element.closest('li');
    if (owningListItem && owningListItem !== element) owningListItem.classList.add('team-roster-owner');
    element.append(marker, body);
    changed = true;
  });
  if (changed) groupRosterRows(doc);
  return changed ? doc.body.innerHTML : content;
}

function groupRosterRows(doc) {
  const isRow = node => node.classList?.contains('team-roster-entry') || node.classList?.contains('team-roster-owner');
  doc.querySelectorAll('.team-roster-owner').forEach(owner => {
    if ([...owner.childNodes].some(node => node.nodeType === 3 ? node.textContent.trim() : !isRow(node))) {
      owner.classList.add('team-roster-with-note');
    }
  });
  doc.querySelectorAll('ul, ol, div').forEach(container => {
    if (isRow(container) || ![...container.children].some(isRow)) return;
    container.classList.add('hp-team-roster-grid');
    [...container.childNodes].forEach(node => {
      if (node.nodeType !== 3 || !node.textContent.trim()) return;
      const note = doc.createElement('span');
      note.className = 'team-roster-note';
      node.replaceWith(note);
      note.appendChild(node);
    });
  });
  // У списков уже есть контейнер; последовательные p/div получают сетку без переноса пояснений.
  let node = doc.body.firstChild;
  while (node) {
    if (!isRow(node)) {
      node = node.nextSibling;
      continue;
    }
    const group = doc.createElement('div');
    group.className = 'hp-team-roster-grid';
    node.before(group);
    while (node && (isRow(node) || (node.nodeType === 3 && !node.textContent.trim()))) {
      const next = node.nextSibling;
      group.appendChild(node);
      node = next;
    }
  }
}

// Структурированный состав команды (memberships). Заменяет текстовый блок, если тот разобран полностью.
export default function TeamRoster({ members, title = 'Состав команды', anchorId }) {
  const current = members?.current || [];
  const former = members?.former || [];
  if (current.length === 0 && former.length === 0) return null;

  return (
    <Card id={anchorId} className="scroll-mt-20">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Users className="h-5 w-5 text-blue-600" /> {title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        {current.length > 0 && <MemberList members={current} />}
        {former.length > 0 && (
          <div>
            <h3 className="text-sm font-semibold text-gray-500 mb-2">Бывшие участники</h3>
            <MemberList members={former} muted />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function MemberList({ members, muted = false }) {
  return (
    <ul className="space-y-1.5">
      {members.map((member) => {
        const href = personHref(member.person);
        const years = yearsLabel(member);
        const details = [member.roles?.join(', '), years].filter(Boolean).join(' · ');
        return (
          <li key={member._id} className="grid grid-cols-[1rem_minmax(0,1fr)] text-sm leading-snug">
            <span aria-hidden="true" className="text-gray-500">{href ? '' : '○'}</span>
            <span>
              {href ? (
                <Link to={href} className="text-blue-700 hover:underline">
                  {member.person?.name || member.person_name}
                </Link>
              ) : (
                <span className={muted ? 'text-gray-600' : 'text-gray-900'}>{member.person_name}</span>
              )}
              {details && <span className="text-gray-500"> — {details}</span>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
