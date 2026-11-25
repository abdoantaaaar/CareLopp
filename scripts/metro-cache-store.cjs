// Metro reads its transform cache before submitting work to maxWorkers.
// Bound those reads/writes separately to avoid Windows EMFILE failures.
function createBoundedCacheStores(stores, { concurrency = 32, wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms)) } = {}) {
  if (!Number.isInteger(concurrency) || concurrency < 1) {
    throw new RangeError('Cache concurrency must be a positive integer');
  }
  const queue = [];
  let active = 0;

  async function run({ operation, resolve, reject }) {
    try {
      for (let attempt = 0; ; attempt++) {
        try {
          resolve(await operation());
          break;
        } catch (error) {
          if (!['EMFILE', 'ENFILE'].includes(error?.code) || attempt >= 2) throw error;
          await wait(attempt === 0 ? 25 : 75);
        }
      }
    } catch (error) {
      reject(error);
    } finally {
      active--;
      drain();
    }
  }

  function drain() {
    while (active < concurrency && queue.length) {
      active++;
      void run(queue.shift());
    }
  }

  function schedule(operation) {
    return new Promise((resolve, reject) => {
      queue.push({ operation, resolve, reject });
      drain();
    });
  }

  return stores.map((store) => ({
    name: `Bounded${store.name ?? store.constructor.name}`,
    get: (key) => schedule(() => store.get(key)),
    set: (key, value) => schedule(() => store.set(key, value)),
    // Metro's startup cache reset is synchronous; preserve that contract.
    clear: () => store.clear(),
  }));
}

module.exports = { createBoundedCacheStores };
