/** Single source of truth for the seven agents' identity — name, role and colour. Backend route
 * keys (left) never change; everything display-facing lives here. `color` mirrors the --agent-*
 * tokens in tokens.css (light theme; all seven share Ampera magenta) for the rare place a CSS
 * variable can't be used. On screen, use the theme-aware var(--agent-*) instead. Who is speaking is
 * shown by name and initial, never by colour alone. */

export type AgentKey =
  | "supervisor"
  | "it_support"
  | "hr_policy"
  | "action"
  | "ticketing"
  | "feedback"
  | "guard";

export type AgentIdentity = {
  key: AgentKey;
  name: string;
  role: string;
  color: string;
  accent: string;
  sampleLine: string;
};

export const AGENT_ORDER: AgentKey[] = [
  "supervisor",
  "it_support",
  "hr_policy",
  "action",
  "ticketing",
  "feedback",
  "guard",
];

export const AGENTS: Record<AgentKey, AgentIdentity> = {
  supervisor: {
    key: "supervisor",
    name: "Front Desk Agent",
    role: "Routes your question",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Routing your question to the right specialist…",
  },
  it_support: {
    key: "it_support",
    name: "IT Support Agent",
    role: "Answers IT questions",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Checking that error code against known fixes…",
  },
  hr_policy: {
    key: "hr_policy",
    name: "HR Support Agent",
    role: "Answers HR questions",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Looking up the leave policy for you…",
  },
  action: {
    key: "action",
    name: "Task Action Agent",
    role: "Carries out requests",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Running that action now…",
  },
  ticketing: {
    key: "ticketing",
    name: "Ticket Agent",
    role: "Raises tickets",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Opening a ticket so this gets tracked…",
  },
  feedback: {
    key: "feedback",
    name: "Feedback Agent",
    role: "Learns from ratings",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Thanks — logging your feedback…",
  },
  guard: {
    key: "guard",
    name: "Privacy Agent",
    role: "Protects private data",
    color: "#9c369a",
    accent: "#f7edf7",
    sampleLine: "Making sure this request is allowed…",
  },
};

export const AGENT_COLORS: Record<string, string> = Object.fromEntries(
  Object.values(AGENTS).map((a) => [a.key, a.color]),
);

export const AGENT_NAMES: Record<string, string> = Object.fromEntries(
  Object.values(AGENTS).map((a) => [a.key, a.name]),
);

/** True when `agent` is one of the seven agent keys (backend events can carry other values). */
export function isAgentKey(agent: string | null | undefined): agent is AgentKey {
  return !!agent && (AGENT_ORDER as readonly string[]).includes(agent);
}
