const path = require('node:path');
const { getDefaultConfig } = require('expo/metro-config');
const { createBoundedCacheStores } = require('./scripts/metro-cache-store.cjs');

const config = getDefaultConfig(__dirname);
const defaults = config.resolver.blockList;

// Bound Windows file pressure even when starting Expo without --max-workers.
if (process.platform === 'win32') {
  config.maxWorkers = Math.min(config.maxWorkers, 2);
  config.cacheStores = createBoundedCacheStores(config.cacheStores);
}

// Python environments, private uploads and local browser/build artifacts are
// not frontend modules. Keep them out of Metro's file map on Windows.
const excludedDirectories = [
  'backend',
  'uploads',
  '.expo/dev-runtime',
  '.expo/orb-visual-test',
  '.expo/orb-web-export',
  '.expo/local-orb-export',
  '.expo/local-orb-final-export',
];

config.resolver.blockList = [
  ...(Array.isArray(defaults) ? defaults : defaults ? [defaults] : []),
  ...excludedDirectories.map((directory) => {
    const escaped = path.resolve(__dirname, directory)
      .replaceAll('\\', '/')
      .replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      .replaceAll('/', '[\\\\/]');
    return new RegExp(`^${escaped}(?:[\\\\/]|$)`);
  }),
];

module.exports = config;
