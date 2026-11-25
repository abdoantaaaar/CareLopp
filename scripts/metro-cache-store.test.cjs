const assert = require('node:assert/strict');
const test = require('node:test');
const { createBoundedCacheStores } = require('./metro-cache-store.cjs');

test('limits simultaneous reads and writes across all stores without losing results', async () => {
  let active = 0;
  let peak = 0;
  let completed = 0;
  const operation = async (value) => {
    peak = Math.max(peak, ++active);
    await new Promise((resolve) => setImmediate(resolve));
    active--;
    completed++;
    return value;
  };
  const raw = () => ({ get: (key) => operation(key), set: (key, value) => operation(value), clear() {} });
  const stores = createBoundedCacheStores([raw(), raw()], { concurrency: 4 });
  const results = await Promise.all(Array.from({ length: 2000 }, (_, i) =>
    i % 2 ? stores[0].get(i) : stores[1].set(i, i)));
  assert.equal(peak, 4);
  assert.equal(active, 0);
  assert.equal(completed, 2000);
  assert.deepEqual(results, Array.from({ length: 2000 }, (_, i) => i));
});

test('retries transient file-limit failures with a bounded delay', async () => {
  let calls = 0;
  const delays = [];
  const raw = {
    get() {
      calls++;
      if (calls < 3) throw Object.assign(new Error('file pressure'), { code: calls === 1 ? 'EMFILE' : 'ENFILE' });
      return Buffer.from('cached module');
    },
    set() {}, clear() {},
  };
  const [store] = createBoundedCacheStores([raw], { wait: async (ms) => { delays.push(ms); } });
  assert.deepEqual(await store.get('key'), Buffer.from('cached module'));
  assert.equal(calls, 3);
  assert.deepEqual(delays, [25, 75]);
});

test('persistent EMFILE is surfaced after three attempts and the queue recovers', async () => {
  let calls = 0;
  const failure = Object.assign(new Error('file pressure'), { code: 'EMFILE' });
  const raw = { get: () => 'next read', set() { calls++; throw failure; }, clear() {} };
  const [store] = createBoundedCacheStores([raw], { concurrency: 1, wait: async () => {} });
  const results = await Promise.allSettled([store.set('key', 'module'), store.get('next')]);
  assert.equal(results[0].reason, failure);
  assert.equal(results[1].value, 'next read');
  assert.equal(calls, 3);
});

test('other cache failures are not hidden or retried', async () => {
  let calls = 0;
  const failure = Object.assign(new Error('permission denied'), { code: 'EACCES' });
  const raw = { get() { calls++; throw failure; }, set() {}, clear() {} };
  const [store] = createBoundedCacheStores([raw]);
  await assert.rejects(store.get('key'), (error) => error === failure);
  assert.equal(calls, 1);
});

test('preserves cache misses, values, method receiver and synchronous clear', async () => {
  const raw = {
    value: null,
    get() { return this.value; },
    set(_key, value) { this.value = value; },
    clear() { this.value = null; return 'cleared'; },
  };
  const [store] = createBoundedCacheStores([raw]);
  assert.equal(await store.get('key'), null);
  await store.set('key', { code: 'transformed source' });
  assert.deepEqual(await store.get('key'), { code: 'transformed source' });
  assert.equal(store.clear(), 'cleared');
  assert.equal(raw.value, null);
});

test('rejects invalid queue limits', () => {
  assert.throws(() => createBoundedCacheStores([], { concurrency: 0 }), RangeError);
});
