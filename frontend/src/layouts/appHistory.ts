/** Where the page header's back arrow goes. DashboardLayout records every app page you open; the
 * arrow then steps back to the page you were on (browser history, so a reopened chat or a ticket
 * comes back as it was). It falls back to Overview when there's nothing in the app behind you
 * (the first page after signing in, a reload, or a link opened in a new tab), so it never leaves
 * the app. */
let current: string | null = null;
let previous: string | null = null;

export function recordAppPage(pathname: string): void {
  if (pathname === current) return;
  previous = current;
  current = pathname;
}

/** `here`: the page asking. A page draws before DashboardLayout records it, so then the page
 * behind it is still `current`. */
export function canGoBackInApp(here: string): boolean {
  const idx = (window.history.state as { idx?: number } | null)?.idx ?? 0;
  const behind = current !== null && current !== here ? current : previous;
  return behind !== null && idx > 0;
}
