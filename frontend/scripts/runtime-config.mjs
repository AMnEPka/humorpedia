import { writeFile } from 'node:fs/promises';
import { renderRuntimeConfig } from '../tooling/runtime-config.mjs';

const args = process.argv.slice(2);
const options = {};
let output;
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--public-html-enabled' && ['true', 'false'].includes(args[i + 1])) options.publicHtmlEnabled = args[++i] === 'true';
  else if (args[i] === '--same-origin') options.backendSameOrigin = true;
  else if (args[i] === '--output' && args[i + 1]) output = args[++i];
  else throw new Error('Usage: node scripts/runtime-config.mjs [--public-html-enabled true|false] [--same-origin] [--output PATH]');
}
const config = await renderRuntimeConfig(options);
if (output) await writeFile(output, config);
else process.stdout.write(config);
