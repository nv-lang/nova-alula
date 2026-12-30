#!/usr/bin/env node
// Подключает локальный SDK просмотрщика №195 к корню Алулы.
//
//   node tools/viewer/prepare-sdk.mjs <sdk-dir> <alula-root> [--check]
//
// <sdk-dir> — распакованный каталог с tools/ui и tools/viewer/src/graph.js.
// Без сети и Python. Читаются только три закреплённых файла, каждый сверяется
// с SHA256 до записи. Чужие файлы не создаются, не изменяются и не удаляются.

import { constants } from 'node:fs';
import { link, lstat, mkdir, open, readFile, unlink } from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

// NovaUI b2d7fdc318dd195d4b10a7fd8b8a4ec5f122bf17 и клиент e21f0b97e2b8dbf304961999cc2266cf902266c9
// из tools/viewer/README.md. Ревизий в каталоге нет, привязка только по содержимому.
export const SDK_FILES = Object.freeze({
  'tools/ui/nova.toml': 'da47b2de52e541155edfa86459559e4922041d3a4e37ef13014568e30c9c7e5f',
  'tools/ui/src/ui.nv': 'b57ffbd04e5ecb48b42b05ee62acc4c761e797daf46f3f428619b39a62dfe4e8',
  'tools/viewer/src/graph.js': '5453f50922f9bb0f6b6a88989ad29ede202fc31dc34bd23d3f091559845e34ad',
});
const MAX_FILE_BYTES = 1024 * 1024;

class Refused extends Error {}

function sha256(data) {
  return createHash('sha256').update(data).digest('hex');
}

// Каждый компонент пути ниже base должен быть настоящим каталогом или файлом.
async function checkComponents(base, names, leaf) {
  for (const name of names) {
    let current = base;
    const parts = name.split('/');
    for (const [index, part] of parts.entries()) {
      current = path.join(current, part);
      let stat;
      try {
        stat = await lstat(current);
      } catch (error) {
        if (error.code === 'ENOENT') continue;
        throw error;
      }
      const last = index === parts.length - 1;
      if (stat.isSymbolicLink()) throw new Refused(`символическая ссылка на пути: ${name}`);
      if (!last && !stat.isDirectory()) throw new Refused(`каталог занят файлом: ${name}`);
      if (last && !leaf(stat)) throw new Refused(`не подходящий файл: ${name}`);
    }
  }
}

// Читает не больше лимита плюс один байт; сверяет размер и SHA256 до любой записи.
async function readSdk(directory, pins) {
  let root;
  try {
    root = await lstat(directory);
  } catch (error) {
    throw new Refused(`каталог SDK недоступен: ${error.code ?? error.message}`);
  }
  if (!root.isDirectory()) throw new Refused('каталог SDK не является каталогом');
  await checkComponents(directory, Object.keys(pins), stat => stat.isFile());
  const files = {};
  for (const [name, expected] of Object.entries(pins).sort()) {
    let handle;
    try {
      handle = await open(path.join(directory, name), constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
    } catch (error) {
      throw new Refused(`файл SDK недоступен: ${name} (${error.code ?? error.message})`);
    }
    try {
      const stat = await handle.stat();
      if (!stat.isFile()) throw new Refused(`не обычный файл: ${name}`);
      if (stat.size > MAX_FILE_BYTES) throw new Refused(`файл SDK слишком велик: ${name}`);
      const data = await handle.readFile();
      if (data.length > MAX_FILE_BYTES) throw new Refused(`файл SDK слишком велик: ${name}`);
      if (sha256(data) !== expected) throw new Refused(`SHA256 не совпал: ${name}`);
      files[name] = data;
    } finally {
      await handle.close();
    }
  }
  return files;
}

// Существующий файл должен байт-в-байт совпадать с закреплённым.
async function plan(target, files) {
  const actions = [];
  for (const name of Object.keys(files).sort()) {
    const file = path.join(target, name);
    let stat;
    try {
      stat = await lstat(file);
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
      actions.push([name, 'created']);
      continue;
    }
    if (stat.isDirectory()) throw new Refused(`путь занят каталогом: ${name}`);
    if (!stat.isFile() || stat.size !== files[name].length || sha256(await readFile(file)) !== sha256(files[name])) {
      throw new Refused(`существует другой файл: ${name}`);
    }
    actions.push([name, 'unchanged']);
  }
  return actions;
}

// Эксклюзивный временный файл со случайным именем и жёсткая ссылка на место:
// существующий чужой файл не перезаписывается.
async function place(file, data) {
  const temporary = path.join(path.dirname(file), `.prepare-sdk-${randomBytes(12).toString('hex')}`);
  const handle = await open(temporary, 'wx', 0o644);
  try {
    await handle.writeFile(data);
    await handle.sync();

    await link(temporary, file);
  } finally {
    await handle.close();
    await unlink(temporary).catch(error => {
      if (error.code !== 'ENOENT') throw error;
    });
  }
}

export async function prepare(sdkDirectory, rootDirectory, { check = false, pins = SDK_FILES } = {}) {
  const out = payload => JSON.stringify(payload, null, 1);
  try {
    if (!(await lstat(path.join(rootDirectory, 'tools/viewer/README.md')).catch(() => null))?.isFile()) {
      throw new Refused('корень Алулы не содержит tools/viewer/README.md');
    }
    const files = await readSdk(sdkDirectory, pins);
    await checkComponents(rootDirectory, Object.keys(files), stat => stat.isFile());
    const actions = await plan(rootDirectory, files);
    const changed = actions.some(([, state]) => state !== 'unchanged');
    if (!check) {
      for (const [name, state] of actions) {
        if (state === 'created') await mkdir(path.dirname(path.join(rootDirectory, name)), { recursive: true });
      }
      await checkComponents(rootDirectory, Object.keys(files), stat => stat.isFile());
      for (const [name, state] of actions) {
        if (state === 'created') await place(path.join(rootDirectory, name), files[name]);
      }
      await plan(rootDirectory, files);
    }
    return { code: 0, text: out({ status: 'ok', idempotent: !changed, files: actions.map(
      ([name, state]) => ({ file: name, sha256: pins[name], state })) }) };
  } catch (error) {
    const reason = error instanceof Refused ? error.message : String(error.code ?? error.message);
    return { code: 1, text: out({ status: 'refused', reason }) };
  }
}

async function main(argv) {
  let values;
  let positionals;
  try {
    ({ values, positionals } = parseArgs({ args: argv, allowPositionals: true, options: { check: { type: 'boolean' } } }));
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    return 2;
  }
  const [sdk, root, extra] = positionals;
  if (!sdk || !root || extra) {
    process.stderr.write('использование: prepare-sdk.mjs <sdk-dir> <alula-root> [--check]\n');
    return 2;
  }
  const result = await prepare(path.resolve(sdk), path.resolve(root), { check: values.check });
  process.stdout.write(result.text + '\n');
  return result.code;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = await main(process.argv.slice(2));
}
