let token: string | null = null;

// TypeScript fallback; Metro/Webpack select .native.ts or .web.ts at runtime.
export const tokenStorage = {
  async get() {
    return token;
  },
  async set(value: string) {
    token = value;
  },
  async clear() {
    token = null;
  },
};
