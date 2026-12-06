export default function ImportantNewsMark({ important }) {
  return important === true
    ? <span role="img" aria-label="Важная новость" title="Важная новость" className="ms-1">🔥</span>
    : null;
}
