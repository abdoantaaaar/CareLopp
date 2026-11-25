const dismissedAccounts = new Set<string>();

export function dismissOnboardingPrompt(accountId: string) {
  if (accountId) dismissedAccounts.add(accountId);
}

export function shouldPromptForOnboarding(accountId: string) {
  return Boolean(accountId) && !dismissedAccounts.has(accountId);
}

export function resetOnboardingPrompt(accountId: string) {
  if (accountId) dismissedAccounts.delete(accountId);
}
