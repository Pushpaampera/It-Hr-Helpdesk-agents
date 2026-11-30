/** How many notifications are unread, set by the bell and shown in the tab title ("(2) Overview ·
 * Ampera HelpDesk") by DashboardLayout. */
import { create } from "zustand";

type UnreadState = { count: number; setCount: (count: number) => void };

export const useUnreadStore = create<UnreadState>((set) => ({
  count: 0,
  setCount: (count) => set({ count }),
}));
