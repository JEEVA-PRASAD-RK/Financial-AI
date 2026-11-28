// Syntax-checks every frontend script: standalone .js files and the inline
// <script> blocks inside each .html page. Run: node scripts/check-frontend.mjs
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const dir = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', 'frontend');
const files = fs.readdirSync(dir).filter(f => /\.(html|js)$/.test(f));
let failed = 0;
for (const name of files) {
  const file = path.join(dir, name);
  const src = fs.readFileSync(file, 'utf8');
  const chunks = name.endsWith('.js')
    ? [src]
    : [...src.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type="module")[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
  chunks.forEach((code, i) => {
    try { new vm.Script(code, { filename: `${name}#${i}` }); }
    catch (e) { failed++; console.log(`FAIL ${name} script ${i}: ${e.message}`); }
  });
  // Stray control characters have broken regexes here before; catch them.
  if (/[\x00-\x08\x0B\x0C\x0E-\x1F]/.test(src)) { failed++; console.log(`FAIL ${name}: contains a control character`); }
}
console.log(`${files.length} files checked, ${failed} problem(s).`);
process.exit(failed ? 1 : 0);
