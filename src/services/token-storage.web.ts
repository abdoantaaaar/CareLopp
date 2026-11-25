let token: string | null = null;

/**
 * Expo Web development storage. This is intentionally memory-only: refreshing the
 * browser requires logging in again and no JWT is written to localStorage/cookies.
 */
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
