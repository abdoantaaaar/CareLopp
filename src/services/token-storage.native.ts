import * as SecureStore from 'expo-secure-store';

const TOKEN_KEY = 'careloop.access-token';

/** Native token storage for Android/iOS. The JWT never goes through AsyncStorage or logs. */
export const tokenStorage = {
  get: () => SecureStore.getItemAsync(TOKEN_KEY),
  set: (token: string) => SecureStore.setItemAsync(TOKEN_KEY, token),
  clear: () => SecureStore.deleteItemAsync(TOKEN_KEY),
};
