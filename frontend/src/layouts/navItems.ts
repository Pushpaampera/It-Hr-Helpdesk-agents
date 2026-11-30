/** Role-aware sidebar navigation, per docs/00_PROJECT_OVERVIEW.md's role list. Every nav item
 * is now `implemented: true` as of Phase 11 (Control Room/Reinforcement Lab/Evaluation/Costs/
 * Audit Log, all admin-only). */
import {
  BarChart3, BookOpen, Brain, CheckSquare, ClipboardCheck, ClipboardList, DollarSign, HeartHandshake,
  LayoutDashboard, LockKeyhole, MessageCircle, MessageCircleHeart, Radar, ScrollText, Ticket, Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import type { Role } from "../api/types";

export type NavItem = {
  label: string;
  path: string;
  icon: LucideIcon;
  roles: Role[];
  implemented: boolean;
};

const ALL_ROLES: Role[] = ["employee", "manager", "it_support", "hr", "admin"];

// IT support: their IT ticket work (Overview + Tickets), Company Policies (they manage the IT
// ones), plus the assistant and Talk to HR for their own leave / pay / policy questions, like any
// employee. No approvals or admin pages.
// Manager: like an employee for their own needs, plus Approvals for their team's access requests.
export const NAV_ITEMS: NavItem[] = [
  { label: "Overview", path: "/app/overview", icon: LayoutDashboard, roles: ALL_ROLES, implemented: true },
  { label: "Ask the Assistant", path: "/app/assistant", icon: MessageCircle, roles: ALL_ROLES, implemented: true },
  { label: "Tickets", path: "/app/tickets", icon: Ticket, roles: ALL_ROLES, implemented: true },
  // My access requests (asked for through the assistant): status, reason, and resubmit a rejected one.
  { label: "My requests", path: "/app/my-requests", icon: ClipboardList, roles: ALL_ROLES, implemented: true },
  // Private channel to HR for complaints, conflicts and personal matters: employees and IT
  // support. HR handle these cases in "Private Cases"; admins don't use it.
  { label: "Talk to HR", path: "/app/hr-support", icon: MessageCircleHeart, roles: ["employee", "manager", "it_support"], implemented: true },
  { label: "People", path: "/app/people", icon: Users, roles: ["admin"], implemented: true },
  // System-access requests: decided by the requester's manager (their team's only), else an admin.
  { label: "Approvals", path: "/app/approvals", icon: CheckSquare, roles: ["admin", "manager"], implemented: true },
  { label: "HR Dashboard", path: "/app/hr-insights", icon: HeartHandshake, roles: ["hr"], implemented: true },
  // Confidential cases: HR only. Deliberately NOT admin or IT support.
  { label: "Private Cases", path: "/app/hr-cases", icon: LockKeyhole, roles: ["hr"], implemented: true },
  { label: "Company Policies", path: "/app/kb", icon: BookOpen, roles: ["hr", "it_support", "admin"], implemented: true },
  // AI vs staff, tickets, ratings, AI cost; CSV / Excel download. HR see HR data only (backend-enforced).
  { label: "Reports", path: "/app/reports", icon: BarChart3, roles: ["hr", "admin"], implemented: true },
  { label: "Control Room", path: "/app/control-room", icon: Radar, roles: ["admin"], implemented: true },
  { label: "Reinforcement Lab", path: "/app/reinforcement-lab", icon: Brain, roles: ["admin"], implemented: true },
  { label: "Evaluation", path: "/app/evaluation", icon: ClipboardCheck, roles: ["admin"], implemented: true },
  { label: "Costs", path: "/app/costs", icon: DollarSign, roles: ["admin"], implemented: true },
  { label: "Audit Log", path: "/app/audit-log", icon: ScrollText, roles: ["admin"], implemented: true },
];
