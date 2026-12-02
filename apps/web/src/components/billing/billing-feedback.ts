/**
 * Page-level error/status banners on /dashboard/billing, shared by every billing tab so an
 * action in one section can report its outcome in the single banner area above the tabs.
 */
export interface BillingFeedback {
  showError: (message: string) => void;
  showStatus: (message: string) => void;
  /** Clears both banners before a new user action starts. */
  clear: () => void;
  clearError: () => void;
}
