// Запуск из корня Алулы: node --test tools/test_prepare_sdk.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  link, mkdir, mkdtemp, readFile, readdir, rm, rmdir, stat, symlink, unlink, writeFile,
} from 'node:fs/promises';
import { createHash } from 'node:crypto';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { prepare, SDK_FILES } from './viewer/prepare-sdk.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SCRIPT = path.join(HERE, 'viewer/prepare-sdk.mjs');
const README = path.join(HERE, 'viewer/README.md');
const NAMES = Object.keys(SDK_FILES);
const sha256 = data => createHash('sha256').update(data).digest('hex');

async function fixture(context) {
  const base = await mkdtemp(path.join(os.tmpdir(), 'prepare-sdk-'));
  context.after(() => rm(base, { recursive: true, force: true }));
  const sdk = path.join(base, 'sdk');
  const root = path.join(base, 'alula');
  const contents = Object.fromEntries(NAMES.map(name => [name, Buffer.from(`sdk ${name}`)]));
  const pins = Object.fromEntries(NAMES.map(name => [name, sha256(contents[name])]));
  for (const name of NAMES) await mkdir(path.dirname(path.join(sdk, name)), { recursive: true });
  for (const [name, data] of Object.entries(contents)) await writeFile(path.join(sdk, name), data);
  await mkdir(path.join(root, 'tools/viewer/src'), { recursive: true });
  await writeFile(path.join(root, 'tools/viewer/README.md'), 'readme');
  await writeFile(path.join(root, 'tools/viewer/src/screen.js'), 'foreign');
  const tree = async () => Object.fromEntries(
    await Promise.all((await readdir(root, { recursive: true, withFileTypes: true }))
      .filter(item => item.isFile())
      .map(async item => [path.relative(root, path.join(item.parentPath, item.name)),
        (await readFile(path.join(item.parentPath, item.name))).toString('base64')])));
  return { base, sdk, root, contents, pins, tree };
}

async function refused(promise, reason) {
  const result = await promise;
  assert.equal(result.code, 1, result.text);
  const payload = JSON.parse(result.text);
  assert.equal(payload.status, 'refused');
  if (reason) assert.ok(payload.reason.includes(reason), payload.reason);
  return payload;
}

test('закреплённые SHA256 соответствуют README', () => {
  assert.deepEqual(NAMES, ['tools/ui/nova.toml', 'tools/ui/src/ui.nv', 'tools/viewer/src/graph.js']);
  for (const digest of Object.values(SDK_FILES)) assert.match(digest, /^[0-9a-f]{64}$/);
  assert.ok(readFileSync(README).includes(SDK_FILES['tools/viewer/src/graph.js']));
});

test('установка создаёт только закреплённые файлы', async context => {
  const f = await fixture(context);
  const before = await f.tree();
  const result = await prepare(f.sdk, f.root, { pins: f.pins });
  assert.equal(result.code, 0, result.text);
  const payload = JSON.parse(result.text);
  assert.equal(payload.idempotent, false);
  assert.deepEqual(payload.files.map(item => item.state), ['created', 'created', 'created']);
  const after = await f.tree();
  for (const [name, data] of Object.entries(before)) assert.equal(after[name], data);
  assert.deepEqual(Object.keys(after).sort(), [...Object.keys(before), ...NAMES].sort());
  for (const [index, name] of NAMES.entries()) {
    assert.equal(after[name], f.contents[name].toString('base64'));
    assert.equal(payload.files[index].sha256, f.pins[name]);
  }
  assert.deepEqual(await leftovers(f.root), []);
});

test('повторная установка идемпотентна и не перезаписывает файлы', async context => {
  const f = await fixture(context);
  await prepare(f.sdk, f.root, { pins: f.pins });
  const times = await Promise.all(NAMES.map(name => stat(path.join(f.root, name)).then(item => item.mtimeMs)));
  const payload = JSON.parse((await prepare(f.sdk, f.root, { pins: f.pins })).text);
  assert.equal(payload.idempotent, true);
  assert.deepEqual(payload.files.map(item => item.state), ['unchanged', 'unchanged', 'unchanged']);
  assert.deepEqual(await Promise.all(NAMES.map(name => stat(path.join(f.root, name)).then(item => item.mtimeMs))), times);
  assert.deepEqual(await leftovers(f.root), []);
});

test('--check ничего не пишет', async context => {
  const f = await fixture(context);
  const before = await f.tree();
  const payload = JSON.parse((await prepare(f.sdk, f.root, { pins: f.pins, check: true })).text);
  assert.deepEqual(payload.files.map(item => item.state), ['created', 'created', 'created']);
  assert.deepEqual(await f.tree(), before);
  await prepare(f.sdk, f.root, { pins: f.pins });
  const installed = await f.tree();
  const again = JSON.parse((await prepare(f.sdk, f.root, { pins: f.pins, check: true })).text);
  assert.deepEqual(again.files.map(item => item.state), ['unchanged', 'unchanged', 'unchanged']);
  assert.deepEqual(await f.tree(), installed);
});

test('неверный SHA256 любого файла даёт отказ до записи', async context => {
  const f = await fixture(context);
  for (const name of NAMES) {
    await writeFile(path.join(f.sdk, name), 'tampered');
    const before = await f.tree();
    await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'SHA256');
    assert.deepEqual(await f.tree(), before);
    assert.deepEqual(await leftovers(f.root), []);
    await writeFile(path.join(f.sdk, name), f.contents[name]);
  }
});

test('отсутствующий файл SDK даёт отказ', async context => {
  const f = await fixture(context);
  await rm(path.join(f.sdk, NAMES[2]));
  const before = await f.tree();
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'недост');
  assert.deepEqual(await f.tree(), before);
});

test('каталог вместо файла SDK даёт отказ', async context => {
  const f = await fixture(context);
  await rm(path.join(f.sdk, NAMES[0]));
  await mkdir(path.join(f.sdk, NAMES[0]));
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'не подходящий файл');
  await refused(prepare(f.base, f.root, { pins: f.pins }), 'недост');
  await writeFile(path.join(f.base, 'notdir'), 'x');
  await refused(prepare(path.join(f.base, 'notdir'), f.root, { pins: f.pins }), 'не является каталогом');
  await refused(prepare(path.join(f.base, 'absent'), f.root, { pins: f.pins }), 'недост');
});

test('символическая ссылка в каталоге SDK или в файле даёт отказ', async context => {
  const f = await fixture(context);
  const outside = path.join(f.base, 'outside');
  await mkdir(path.join(outside, 'src'), { recursive: true });
  await writeFile(path.join(outside, 'src/ui.nv'), f.contents[NAMES[1]]);
  await rm(path.join(f.sdk, 'tools/ui'), { recursive: true });
  await symlink(outside, path.join(f.sdk, 'tools/ui'), 'dir');
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'символическая ссылка');
  await rm(path.join(f.sdk, 'tools/ui'));
  await mkdir(path.join(f.sdk, 'tools/ui/src'), { recursive: true });
  await symlink(path.join(outside, 'src/ui.nv'), path.join(f.sdk, NAMES[1]));
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'символическая ссылка');
});

test('файл SDK больше лимита даёт отказ', async context => {
  const f = await fixture(context);
  await writeFile(path.join(f.sdk, NAMES[1]), Buffer.alloc(1024 * 1024 + 1));
  const before = await f.tree();
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'слишком велик');
  assert.deepEqual(await f.tree(), before);
});

test('чужой файл на закреплённом пути никогда не перезаписывается', async context => {
  const f = await fixture(context);
  for (const name of NAMES) {
    const target = path.join(f.root, name);
    await mkdir(path.dirname(target), { recursive: true });
    await writeFile(target, 'owner content');
    const before = await f.tree();
    await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'другой файл');
    assert.deepEqual(await f.tree(), before);
    assert.deepEqual(await leftovers(f.root), []);
    await rm(target);
  }
});

test('конфликт каталога даёт отказ до любой записи', async context => {
  const f = await fixture(context);
  const cases = {
    'файл на месте прародителя': 'tools/ui',
    'файл на месте родителя': path.dirname(NAMES[1]),
    'каталог на месте файла': NAMES[2],
  };
  for (const [label, conflict] of Object.entries(cases)) {
    const victim = path.join(f.root, conflict);
    await mkdir(path.dirname(victim), { recursive: true });
    if (label === 'каталог на месте файла') await mkdir(victim);
    else await writeFile(victim, 'owner');
    const before = await f.tree();
    await refused(prepare(f.sdk, f.root, { pins: f.pins }));
    assert.deepEqual(await f.tree(), before, label);
    assert.equal(await stat(path.join(f.root, NAMES[0])).catch(() => null), null, label);
    if (label === 'каталог на месте файла') await rmdir(victim);
    else {
      await rm(victim);
      await rmdir(path.join(f.root, 'tools/ui')).catch(() => {});
    }
  }
});

test('символическая ссылка на целевом пути даёт отказ', async context => {
  const f = await fixture(context);
  const outside = path.join(f.base, 'outside');
  await mkdir(path.join(outside, 'src'), { recursive: true });
  await writeFile(path.join(outside, 'src/ui.nv'), 'untouched');
  await symlink(outside, path.join(f.root, 'tools/ui'), 'dir');
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'символическая ссылка');
  assert.equal(await readFile(path.join(outside, 'src/ui.nv'), 'utf8'), 'untouched');
  assert.deepEqual(await readdir(outside), ['src']);
  await unlink(path.join(f.root, 'tools/ui'));
  await prepare(f.sdk, f.root, { pins: f.pins });
  await rm(path.join(f.root, NAMES[2]));
  await symlink(path.join(outside, 'src/ui.nv'), path.join(f.root, NAMES[2]));
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'символическая ссылка');
  assert.equal(await readFile(path.join(outside, 'src/ui.nv'), 'utf8'), 'untouched');
});

test('жёсткая ссылка на целевом пути с другим содержимым даёт отказ без записи', async context => {
  const f = await fixture(context);
  const other = path.join(f.base, 'other');
  await writeFile(other, 'owner');
  await link(other, path.join(f.root, NAMES[2]));
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'другой файл');
  assert.equal(await readFile(other, 'utf8'), 'owner');
});

test('корень без tools/viewer/README.md даёт отказ без создания каталога', async context => {
  const f = await fixture(context);
  const elsewhere = path.join(f.base, 'elsewhere');
  await refused(prepare(f.sdk, elsewhere, { pins: f.pins }), 'README.md');
  await stat(elsewhere).then(() => assert.fail('created'), error => assert.equal(error.code, 'ENOENT'));
});

test('временные файлы эксклюзивны, чужие не трогаются', async context => {
  const f = await fixture(context);
  const stale = path.join(f.root, 'tools/viewer/src/.prepare-sdk-stale');
  await writeFile(stale, 'someone else');
  await prepare(f.sdk, f.root, { pins: f.pins });
  assert.equal(await readFile(stale, 'utf8'), 'someone else');
  assert.deepEqual(await leftovers(f.root), ['.prepare-sdk-stale']);
  await writeFile(path.join(f.root, NAMES[0]), 'owner');
  await refused(prepare(f.sdk, f.root, { pins: f.pins }), 'другой файл');
  assert.deepEqual(await leftovers(f.root), ['.prepare-sdk-stale']);
});

test('права установленного файла 0644', async context => {
  const f = await fixture(context);
  await prepare(f.sdk, f.root, { pins: f.pins });
  for (const name of NAMES) assert.equal((await stat(path.join(f.root, name))).mode & 0o777, 0o644);
});

test('командная строка возвращает код выхода и отвергает лишние аргументы', async context => {
  const f = await fixture(context);
  const run = args => spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8' });
  // Синтетическое содержание не совпадает с настоящими SHA256: установка через CLI даёт отказ.
  for (const args of [[f.sdk, f.root], [f.sdk, f.root, '--check']]) {
    const result = run(args);
    assert.equal(result.status, 1, result.stderr);
    assert.equal(JSON.parse(result.stdout).status, 'refused');
  }
  for (const args of [[f.sdk, f.root, '--force'], [f.sdk], [], [f.sdk, f.root, '--check', 'extra'],
    [f.sdk, f.root, '--unknown']]) assert.equal(run(args).status, 2);
  assert.equal(await stat(path.join(f.root, NAMES[0])).then(() => 'created', error => error.code), 'ENOENT');
});

async function leftovers(root) {
  return (await readdir(root, { recursive: true })).map(name => path.basename(name))
    .filter(name => name.startsWith('.prepare-sdk-'));
}
