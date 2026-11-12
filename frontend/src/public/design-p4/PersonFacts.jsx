import { CalendarDays, Info, MapPin, Trophy, UserRound } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { addAgeToDate } from '@/components/SystemModules';
import { orderedFacts } from '@/utils/media';

function bioDate(value) {
  if (value && typeof value === 'string') {
    try {
      const date = new Date(value);
      if (!isNaN(date.getTime())) return date;
    } catch { return null; }
  }
  return value || null;
}

// The same presentation values feed both the original table and the P4 dossier.
export function personFactEntries(person) {
  return orderedFacts(person.facts, person.facts_order)
    .filter(([, value]) => value !== null && value !== undefined && ['string', 'number', 'boolean'].includes(typeof value))
    .map(([label, value]) => {
      let displayValue = typeof value === 'boolean' ? (value ? 'Да' : 'Нет') : String(value);
      if (label === 'Дата рождения' || label === 'Дата смерти') {
        const birthDate = bioDate(person.bio?.birth_date);
        const deathDate = bioDate(person.bio?.death_date || person.facts['Дата смерти']);
        const birthFact = person.facts['Дата рождения'];
        let birthDateText = null;
        if (typeof birthFact === 'string') birthDateText = birthFact.replace(/\s*\(\d+\s+(?:лет|года?)\)\s*$/, '').trim();
        else if (typeof birthFact === 'number' || typeof birthFact === 'boolean') birthDateText = String(birthFact);
        displayValue = addAgeToDate(displayValue, label, birthDate, deathDate, birthDateText);
      }
      return { label, value: displayValue };
    });
}

function factIcon(label) {
  if (/место|город|страна|родина|гражданств/i.test(label)) return MapPin;
  if (/дата|родил|умер|смерт/i.test(label)) return CalendarDays;
  if (/имя|фамили|отчеств|псевдоним/i.test(label)) return UserRound;
  return Info;
}

export default function PersonFacts({ person, pilot = false }) {
  const entries = personFactEntries(person);
  if (pilot && !entries.length) return null;
  if (pilot) return <section className="hp-team-facts" aria-label="Биографические данные">
    <h2>Биографические данные</h2>
    <dl>{entries.map(({ label, value }) => {
      const Icon = factIcon(label);
      return <div key={label}>
        <dt><Icon size={16} strokeWidth={1.7} aria-hidden="true" /><span>{label}</span></dt>
        <dd dangerouslySetInnerHTML={{ __html: value }} />
      </div>;
    })}</dl>
  </section>;
  return <Card className="order-6" aria-label="Биографические данные">
    <CardHeader><CardTitle className="flex items-center gap-2"><Trophy className="h-5 w-5" /> Информация</CardTitle></CardHeader>
    <CardContent className="p-4 pt-0"><table className="w-full text-sm border-collapse border border-gray-200"><tbody>
      {entries.map(({ label, value }, index) => <tr key={label} className={`border-b border-gray-200 ${index % 2 === 0 ? 'bg-white' : 'bg-gray-50'}`}>
        <td className="py-2 pr-4 pl-2 text-gray-600 font-medium border-r border-gray-200">{label}</td>
        <td className="py-2 pl-2" dangerouslySetInnerHTML={{ __html: value }} />
      </tr>)}
    </tbody></table></CardContent>
  </Card>;
}
