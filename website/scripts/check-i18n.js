const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const enDir = path.join(root, 'docs');
const esDir = path.join(root, 'i18n', 'es', 'docusaurus-plugin-content-docs', 'current');

function walk(dir, base = dir, out = []) {
  for (const name of fs.readdirSync(dir)) {
    const full = path.join(dir, name);
    const stat = fs.statSync(full);
    if (stat.isDirectory()) walk(full, base, out);
    else if (name.endsWith('.md')) out.push(path.relative(base, full).replace(/\\/g, '/'));
  }
  return out.sort();
}

function frontmatterField(text, field) {
  const match = text.match(new RegExp(`^${field}:\\s*(.+)$`, 'm'));
  if (!match) return '';
  return match[1].trim().replace(/^['"]|['"]$/g, '');
}

const errors = [];
const enFiles = walk(enDir);
const esFiles = walk(esDir);
const esSet = new Set(esFiles);
const enSet = new Set(enFiles);

for (const file of enFiles) {
  if (!esSet.has(file)) errors.push(`Missing Spanish translation: ${file}`);
}
for (const file of esFiles) {
  if (!enSet.has(file)) errors.push(`Spanish file without English source: ${file}`);
}

for (const [locale, dir, files] of [
  ['en', enDir, enFiles],
  ['es', esDir, esFiles],
]) {
  for (const file of files) {
    const text = fs.readFileSync(path.join(dir, file), 'utf8');
    const description = frontmatterField(text, 'description');
    const title = frontmatterField(text, 'title');
    if (description.length > 160) {
      errors.push(`[${locale}] description is ${description.length} chars (>160): ${file}`);
    }
    if (title.length > 60) {
      errors.push(`[${locale}] title is ${title.length} chars (>60): ${file}`);
    }
  }
}

if (errors.length) {
  console.error('SEO/i18n doc checks failed:');
  for (const error of errors) console.error('  - ' + error);
  process.exit(1);
}

console.log(`SEO/i18n doc checks passed: ${enFiles.length} docs in EN/ES, titles <=60, descriptions <=160.`);
