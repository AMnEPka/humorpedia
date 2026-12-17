import { publicNewsSources } from '../../utils/newsSources';

export default function NewsSources({ sources }) {
  const valid = publicNewsSources(sources);
  if (!valid.length) return null;
  if (valid.length === 1) {
    const source = valid[0];
    return <div className="hp-news-sources"><a href={source.url} target="_blank" rel="noopener noreferrer" title={source.title} aria-label={`Источник: ${source.title}`}>Источник</a></div>;
  }
  return <details className="hp-news-sources">
    <summary>Источники ({valid.length})</summary>
    <div>{valid.map((source, index) => <a key={`${source.url}-${index}`} href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a>)}</div>
  </details>;
}
