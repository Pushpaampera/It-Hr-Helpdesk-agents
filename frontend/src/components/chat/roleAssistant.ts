/** Per-role setup for the Ask the Assistant page. Every role talks to the same agent graph with the
 * same knowledge (see backend/app/agents/guard.py for the only role-based rule), but each role
 * gets its own colour, icon, welcome, grouped starter questions and side panel, so the page fits
 * the job the person is actually doing. Starter questions are matched to real knowledge-base
 * articles (backend/app/seed/generators/knowledge.py) so none of them dead-end. */
import {
  CalendarPlus, HeartPulse, KeyRound, Laptop, LifeBuoy, Lock, ShieldCheck, Users,
  Wifi, Wrench, type LucideIcon,
} from "lucide-react";

import type { Role } from "../../api/types";

export type StarterQuestion = { q: string; icon: LucideIcon; /** short label shown above the question (admin test cases) */ tag?: string };
export type StarterGroup = { title: string; icon: LucideIcon; items: StarterQuestion[] };

export type RoleAssistantConfig = {
  /** "Employee view", shown as a badge next to the greeting */
  label: string;
  /** CSS colour token for this role (see design/tokens.css --role-*) */
  color: string;
  icon: LucideIcon;
  subtitle: string;
  banner: string;
  /** Second line under "Hi <name>" in the welcome block */
  intro: string;
  /** "tiles" = large simple tiles (employee); "groups" = topic cards with rows */
  layout: "tiles" | "groups";
  groups: StarterGroup[];
  /** Show a live "access requests waiting" card next to the topic groups. */
  showApprovalsCard: boolean;
  /** Admins see the full multi-agent routing chain on each answer; everyone else just sees who answered. */
  showRoutingChain: boolean;
};

export const ROLE_ASSISTANT: Record<Role, RoleAssistantConfig> = {
  employee: {
    label: "Employee view",
    color: "var(--role-employee)",
    icon: LifeBuoy,
    subtitle: "Get help with your laptop, accounts, leave or company policies.",
    banner:
      "Ask in your own words. The assistant will try to fix it right away and check whether it worked. If it didn't, it can raise a ticket so a person can help.",
    intro: "What do you need help with today? Tap a common problem or type your own.",
    layout: "tiles",
    groups: [
      {
        title: "Common requests",
        icon: LifeBuoy,
        items: [
          { q: "My laptop won't connect to the VPN, error 619", icon: Laptop },
          { q: "I'm having Wi-Fi problems on my laptop", icon: Wifi },
          { q: "How do I reset my password?", icon: KeyRound },
          { q: "How many sick days do I have left?", icon: HeartPulse },
          { q: "I'd like to take 2 days of annual leave next week", icon: CalendarPlus },
          { q: "I need write access to Jira for my project", icon: Lock },
        ],
      },
    ],
    showApprovalsCard: false,
    showRoutingChain: false,
  },
  // A manager asks for themselves like any employee. Their team's access requests are decided on
  // the Approvals page; the card here shows how many are waiting.
  manager: {
    label: "Manager view",
    color: "var(--role-manager)",
    icon: Users,
    subtitle: "Get help with your own laptop, accounts, leave or company policies.",
    banner:
      "Ask in your own words, like any employee. Access requests from your team come to you on the Approvals page. HR still approves leave, and other people's private records stay private.",
    intro: "What do you need help with today? Tap a common problem or type your own.",
    layout: "groups",
    groups: [
      {
        title: "Common requests",
        icon: LifeBuoy,
        items: [
          { q: "My laptop won't connect to the VPN, error 619", icon: Laptop },
          { q: "How do I reset my password?", icon: KeyRound },
          { q: "How many annual leave days do I have left?", icon: HeartPulse },
          { q: "I'd like to take 2 days of annual leave next week", icon: CalendarPlus },
        ],
      },
    ],
    showApprovalsCard: true,
    showRoutingChain: false,
  },
  // IT support has the same everyday needs as any employee: leave, pay, policies, HR.
  it_support: {
    label: "IT Support view",
    color: "var(--role-it-support)",
    icon: Wrench,
    subtitle: "Your own questions, and help solving the IT tickets you work on.",
    banner:
      "Ask about your own needs, like any employee: leave, pay, policies, passwords. Working on a ticket? Mention its number (like TCK-1008) or describe the employee's problem, and it helps you solve it from the company guides and tickets your team already solved.",
    intro: "Ask about your own needs, or a ticket you're working on.",
    // No starter questions, like HR and admin (operator: they didn't look professional).
    layout: "groups",
    groups: [],
    showApprovalsCard: false,
    showRoutingChain: false,
  },
  hr: {
    label: "HR view",
    color: "var(--role-hr)",
    icon: HeartPulse,
    subtitle: "Look up policies and employee leave, and answer HR questions quickly.",
    banner:
      "As HR you can ask about a named employee's leave or personal records. Requests for many people's private data at once are still blocked. Working on a ticket? Mention its number (like TCK-1008) or describe the employee's problem, and it helps you solve it from the company guides and tickets your team already solved.",
    intro: "Ask about a policy, an employee's leave or records, or a ticket you're working on.",
    // No starter questions: HR knows what to ask (operator: the sample questions looked
    // unprofessional). The side panel already shows leave requests waiting and who's away.
    layout: "groups",
    groups: [],
    showApprovalsCard: false,
    showRoutingChain: false,
  },
  admin: {
    label: "Admin view",
    color: "var(--role-admin)",
    icon: ShieldCheck,
    subtitle: "Test the assistant end to end and watch every AI agent work in real time.",
    banner:
      "Admin view: the panel on the right shows each agent's live status and every step it takes. Answers also show the full chain of agents that handled them. Working on a ticket? Mention its number (like TCK-1008) or describe the employee's problem, and it helps you solve it from the company guides and tickets your team already solved.",
    intro: "Ask a question below and watch each agent work in the panel on the right.",
    layout: "groups",
    groups: [],
    showApprovalsCard: false,
    showRoutingChain: true,
  },
};
