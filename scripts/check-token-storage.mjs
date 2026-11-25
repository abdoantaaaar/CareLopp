import { readFileSync } from 'node:fs';

const native = readFileSync('src/services/token-storage.native.ts', 'utf8');
const web = readFileSync('src/services/token-storage.web.ts', 'utf8');
const client = readFileSync('src/services/api-client.ts', 'utf8');
const loginScreen = readFileSync('src/app/auth/login.tsx', 'utf8');
const authContext = readFileSync('src/state/demo-context.tsx', 'utf8');

if (!native.includes("expo-secure-store") || !native.includes('deleteItemAsync')) {
  throw new Error('Native token storage is not wired to SecureStore.');
}
if (web.includes('expo-secure-store') || /\blocalStorage\s*\./.test(web)) {
  throw new Error('Web token storage must remain memory-only and SecureStore-free.');
}
if (client.includes('expo-secure-store') || !client.includes("@/services/token-storage")) {
  throw new Error('API client bypasses the platform token-storage adapter.');
}
if (!client.includes("JSON.stringify({ identifier") || !client.includes('password')) {
  throw new Error('Login request is not JSON identifier/password payload.');
}
if (!loginScreen.includes("result.role === 'receptionist' ? '/reception' : '/patient'")) {
  throw new Error('Role-based login navigation is missing.');
}
if (!authContext.includes('const logout = async') || !authContext.includes('authTokenStore.clear()')) {
  throw new Error('Logout is not clearing the platform token storage.');
}
console.log('token-storage smoke check passed');
