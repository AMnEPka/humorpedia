export default function ImportantNewsMark({ important }) {
  return important === true
    ? <><span role="img" aria-label="Важная новость" title="Важная новость">🔥</span>&nbsp;</>
    : null;
}
