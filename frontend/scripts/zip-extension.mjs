// Packs ../extension into a ZIP. No dependencies: a plain ZIP writer.
//
//   node scripts/zip-extension.mjs          public/modgent-extension.zip, the site's download.
//                                           Runs before every build.
//   node scripts/zip-extension.mjs --store  ../docs/chrome-web-store/modgent-extension.zip, for the
//                                           Chrome Web Store: the same files, with the local-development
//                                           addresses taken out of the manifest.
import { crc32, deflateRawSync } from 'node:zlib';
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const source = join(here, '..', '..', 'extension');
const store = process.argv.includes('--store');
const target = store
  ? join(here, '..', '..', 'docs', 'chrome-web-store', 'modgent-extension.zip')
  : join(here, '..', 'public', 'modgent-extension.zip');
// Test files and the shared test table stay out of the package.
const skip = (path) => /\.test\.js$/.test(path) || path.endsWith('field-cases.json');

if (!existsSync(join(source, 'manifest.json'))) {
  console.warn(`zip-extension: ${source} not found, skipping the extension download.`);
  process.exit(0);
}

/** The store build talks only to the hosted site; local installs load the folder unpacked. */
const LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1)[:/]/;
function storeManifest(data) {
  const manifest = JSON.parse(data.toString('utf8'));
  manifest.host_permissions = manifest.host_permissions.filter((match) => !LOCAL.test(match));
  for (const script of manifest.content_scripts) script.matches = script.matches.filter((match) => !LOCAL.test(match));
  return Buffer.from(JSON.stringify(manifest, null, 2) + '\n');
}

const files = [];
(function walk(folder) {
  for (const name of readdirSync(folder).sort()) {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) walk(path);
    else if (!skip(path)) files.push(path);
  }
})(source);

const locals = [];
const centrals = [];
let offset = 0;
for (const path of files) {
  const name = Buffer.from(relative(source, path).split(sep).join('/'));
  const raw = readFileSync(path);
  const data = store && path === join(source, 'manifest.json') ? storeManifest(raw) : raw;
  const packed = deflateRawSync(data);
  const crc = crc32(data);

  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt16LE(20, 4); // version needed
  local.writeUInt16LE(0x0800, 6); // UTF-8 names
  local.writeUInt16LE(8, 8); // deflate
  local.writeUInt32LE(0x00210000, 10); // 1980-01-01 00:00, so builds are reproducible
  local.writeUInt32LE(crc, 14);
  local.writeUInt32LE(packed.length, 18);
  local.writeUInt32LE(data.length, 22);
  local.writeUInt16LE(name.length, 26);
  locals.push(local, name, packed);

  const central = Buffer.alloc(46);
  central.writeUInt32LE(0x02014b50, 0);
  central.writeUInt16LE(20, 4);
  central.writeUInt16LE(20, 6);
  central.writeUInt16LE(0x0800, 8);
  central.writeUInt16LE(8, 10);
  central.writeUInt32LE(0x00210000, 12);
  central.writeUInt32LE(crc, 16);
  central.writeUInt32LE(packed.length, 20);
  central.writeUInt32LE(data.length, 24);
  central.writeUInt16LE(name.length, 28);
  central.writeUInt32LE(offset, 42);
  centrals.push(central, name);
  offset += local.length + name.length + packed.length;
}

const directory = Buffer.concat(centrals);
const end = Buffer.alloc(22);
end.writeUInt32LE(0x06054b50, 0);
end.writeUInt16LE(files.length, 8);
end.writeUInt16LE(files.length, 10);
end.writeUInt32LE(directory.length, 12);
end.writeUInt32LE(offset, 16);

mkdirSync(dirname(target), { recursive: true });
writeFileSync(target, Buffer.concat([...locals, directory, end]));
console.log(`zip-extension: ${files.length} files -> ${relative(process.cwd(), target)}`);
