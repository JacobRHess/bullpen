import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';

// A paired phone opens the office over plain http, where browsers leave these out.
const MISSING = /crypto\.(randomUUID|subtle)|navigator\.(serviceWorker|mediaDevices|wakeLock)|showOpenFilePicker/;

test('no page uses what a phone does not have', () => {
  const root = new URL('../src/bullpen/', import.meta.url);
  for (const folder of ['static/', 'phone/']) {
    for (const file of readdirSync(new URL(folder, root)).filter((f) => f.endsWith('.js'))) {
      const code = readFileSync(new URL(folder + file, root), 'utf8').replace(/^\s*\/\/.*$/gm, '');
      assert.doesNotMatch(code, MISSING, file);
    }
  }
});
