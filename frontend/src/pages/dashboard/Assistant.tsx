/** The AI Assistant page. A real chat UI against the live LangGraph agent graph
 * (POST /api/chat/stream, SSE): the side panel shows which helper is working, driven by the real
 * event stream (docs/01_ARCHITECTURE.md); approval_required shows a live "waiting on a human"
 * banner (the SSE connection stays open, so the eventual decision elsewhere resolves this same
 * turn); and a final answer surfaces its cited sources plus a feedback widget that feeds the
 * live bandit.
 *
 * Accessibility: a hidden live region announces "working on it" and then the finished answer
 * once (not token by token), the message box has a label, and errors are announced.
 */
import { AlertTriangle, BookOpen, Clock, Mic, Plus, Send, ShieldAlert, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { Link, useSearchParams } from "react-router-dom";
import remarkGfm from "remark-gfm";

import { ApiError, apiGet, apiPost } from "../../api/client";
import { streamSSE } from "../../api/sse";
import type {
  ChatEvent, ChatSource, ConfirmationGate, Conversation, ConversationDetail, HrRedirect, StaffAnswer, StaffSource, TicketDetail,
} from "../../api/types";
import staffStyles from "../../components/chat/staffAnswer.module.css";
import AgentActivityPanel, { type AgentDeskState, type CaptionLogEntry } from "../../components/chat/AgentActivityPanel";
import FeedbackWidget from "../../components/chat/FeedbackWidget";
import HrRedirectCard from "../../components/chat/HrRedirectCard";
import RoleSidePanel from "../../components/chat/RoleSidePanel";
import RoleWelcome from "../../components/chat/RoleWelcome";
import { ROLE_ASSISTANT } from "../../components/chat/roleAssistant";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import InfoBanner from "../../components/ui/InfoBanner";
import Panel from "../../components/ui/Panel";
import { AGENT_ORDER, AGENTS, type AgentKey } from "../../design/agents";
import AgentAvatar from "../../components/ui/AgentAvatar";
import { SILENCE_TIMEOUT_MS, useVoiceInput } from "../../hooks/useVoiceInput";
import { useSpeechOutput } from "../../hooks/useSpeechOutput";
import { useAuthStore } from "../../store/authStore";
import { useUIStore } from "../../store/uiStore";

function isKnownAgent(agent: string | null): agent is AgentKey {
  return !!agent && (AGENT_ORDER as readonly string[]).includes(agent);
}

function emptyAgentStates(): Partial<Record<AgentKey, AgentDeskState>> {
  return {};
}

// The backend's `final` event's `route` is the department the supervisor picked — "IT"/"HR"/
// "OTHER" (see backend/app/agents/supervisor.py) — not an agent key. Mirrors the same IT->The IT Support Agent/
// HR->The HR Support Agent convention backend/app/agents/events.py's own caption builder already uses.
function routeToAgentKey(route: string | null): AgentKey | null {
  if (route === "IT") return "it_support";
  if (route === "HR") return "hr_policy";
  return null;
}


type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  ticketNumber?: string | null;
  resolved?: boolean;
  runId?: string | null;
  pending?: boolean;
  /** Private HR matter: show the "Talk to HR privately" card instead of feedback stars. */
  hrRedirect?: HrRedirect | null;
  /** What the person typed, kept only in this browser tab to pre-fill the private HR form. */
  hrPrefillText?: string;
  /** One-click replies to a clarifying question. Only shown on the latest message. */
  suggestions?: string[];
  route?: string | null;
  /** The chain of agents this turn actually passed through, in order (e.g. ["guard",
   * "supervisor", "it_support"]) — rendered as a routing strip above the answer so the
   * employee can see who handled it, not just the final author. */
  routeChain?: AgentKey[];
  /** Who wrote this when it isn't the route's specialist: The Task Action Agent asking which password, the Ticket Agent
   * when that became a ticket. */
  author?: AgentKey | null;
  /** Staff only: help with their work (a ticket or an employee's problem), from
   * /api/staff-assistant/ask. Its sources are guides and past tickets, each step labelled. */
  work?: { sources: StaffSource[]; dropped: number };
};

/** IT support, HR and admins also get help with their work in this same chat. */
const STAFF_ROLES = ["it_support", "hr", "admin"];
const WORK_STARTERS = ["How do I fix this?", "What has already been tried?", "Have we solved something like this before?"];

/** A saved chat's messages, as the chat shows them (no feedback stars on past answers). */
function fromStored(detail: ConversationDetail): ChatMessage[] {
  return detail.messages
    .filter((m) => m.role === "user" || m.role === "assistant")
    .map((m) => ({
      id: m.id,
      role: m.role as "user" | "assistant",
      content: m.content,
      ...(m.role === "assistant" && m.routed_to?.startsWith("STAFF_")
        ? {
            route: m.routed_to === "STAFF_HR" ? "HR" : m.routed_to === "STAFF_IT" ? "IT" : null,
            work: { sources: (m.sources as unknown as StaffSource[]) ?? [], dropped: 0 },
          }
        : {
            sources: m.role === "assistant" ? m.sources : undefined,
            route: m.role === "assistant" && m.routed_to !== "HR_PRIVATE" ? m.routed_to : null,
          }),
    }));
}

type PulseState = { from: string; to: string; trigger: number };
type ApprovalState = { approvalId: string; approverName: string; system: string };
type PendingGateState = { gate: ConfirmationGate; options?: string[] };

/** This tab's open chat, per person (sessionStorage: gone when the tab closes). */
const openChatKey = (userId: string) => `helpdesk.openChat.${userId}`;

export default function Assistant() {
  const reduceMotion = useUIStore((s) => s.reduceMotion);
  const user = useAuthStore((s) => s.user);
  const role = user?.role ?? "employee";
  const roleConfig = ROLE_ASSISTANT[role];
  const firstName = user?.name.split(" ")[0];
  // Bumped after every finished turn so the role side panel reloads (a new ticket/approval).
  const [refreshKey, setRefreshKey] = useState(0);

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [searchParams, setSearchParams] = useSearchParams();
  const [input, setInput] = useState(() => searchParams.get("q") ?? "");
  // ?c=<id>: reopen one of the person's recent chats (the Overview's "Recent activity" links here).
  // With no ?c / ?q / ?ticket, the chat that was open in this browser tab comes back, so leaving
  // for another page and returning (sidebar or back arrow) carries on where you were. "New chat"
  // forgets it.
  const [openChat] = useState<{ id: string; remembered: boolean } | null>(() => {
    const fromLink = searchParams.get("c");
    if (fromLink) return { id: fromLink, remembered: false };
    if (searchParams.get("q") || searchParams.get("ticket") || !user) return null;
    const saved = window.sessionStorage.getItem(openChatKey(user.id));
    return saved ? { id: saved, remembered: true } : null;
  });
  const openChatId = openChat?.id ?? null;
  const [loadingChat, setLoadingChat] = useState(() => openChat !== null);
  const isStaff = STAFF_ROLES.includes(role);
  // ?ticket=<id> (the ticket page's "Ask the Assistant how to solve this ticket"): staff only.
  const [ticketParam] = useState(() => (isStaff ? searchParams.get("ticket") : null));
  const [attachedTicket, setAttachedTicket] = useState<{ id: string; number: string; title: string } | null>(null);
  // Voice: speech is typed into the box live but only sent on Enter/Send. Sending turns the mic
  // off, and the mic and read-aloud never run at the same time, so the mic can never pick up the
  // assistant's own voice and turn it into a new question.
  const voice = useVoiceInput({ onText: setInput });
  const readAloud = useSpeechOutput({ onStart: voice.stop });
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeAgent, setActiveAgent] = useState<string | null>(null);
  const [pulse, setPulse] = useState<PulseState | null>(null);
  const [captions, setCaptions] = useState<CaptionLogEntry[]>([]);
  const [agentStates, setAgentStates] = useState<Partial<Record<AgentKey, AgentDeskState>>>(emptyAgentStates());
  const [approval, setApproval] = useState<ApprovalState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pendingGate, setPendingGate] = useState<PendingGateState | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  // Steps with one-click answers (which password, leave type / dates / reason, the leave summary).
  const hasOptions = (pendingGate?.options?.length ?? 0) > 0;

  // Announced to screen readers: "working…" while streaming, then the finished answer once.
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant" && !m.pending);
  const announcement = isStreaming ? "The assistant is working on your question." : (lastAssistant?.content ?? "");

  useEffect(() => {
    // Not on the empty welcome screen — scrolling there would push the role greeting out of view.
    if (messages.length === 0) return;
    messagesEndRef.current?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
  }, [messages, reduceMotion]);

  useEffect(() => {
    if (searchParams.get("q") || searchParams.get("c") || searchParams.get("ticket")) setSearchParams({}, { replace: true });
    // Only strip the prefill / open-chat params once, right after reading them above — not on
    // every searchParams change, or this would fight the browser's own URL updates.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!openChatId) return;
    let cancelled = false;
    apiGet<ConversationDetail>(`/conversations/${encodeURIComponent(openChatId)}`)
      .then((detail) => {
        if (cancelled) return;
        // Only the person's own chat is continued here (HR and admins can read others' chats
        // elsewhere, but never add to them).
        if (String(detail.conversation.user_id) !== user?.id) {
          setError("That chat isn't available.");
          return;
        }
        setConversationId(String(detail.conversation.id));
        const restored = fromStored(detail);
        setMessages(restored);
        // A chat about a ticket (staff) continues on that ticket.
        const lastWork = [...restored].reverse().find((m) => m.work);
        const ticket = lastWork?.work?.sources.find((s) => s.kind === "ticket");
        if (isStaff && ticket) setAttachedTicket({ id: ticket.id, number: ticket.title, title: "" });
      })
      .catch(() => {
        if (cancelled) return;
        // A remembered chat that has since gone (only 10 are kept) just starts a new one quietly.
        if (openChat?.remembered) {
          if (user) window.sessionStorage.removeItem(openChatKey(user.id));
        } else {
          setError("That chat is no longer available. Only your 10 most recent chats are kept.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingChat(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The open chat is kept in the address (?c=) and remembered for this tab: the back arrow and the
  // sidebar both bring it back. Cleared by "New chat" (once a reopened chat has loaded).
  useEffect(() => {
    if (!user) return;
    const key = openChatKey(user.id);
    if (conversationId) {
      window.sessionStorage.setItem(key, conversationId);
      if (searchParams.get("c") !== conversationId) setSearchParams({ c: conversationId }, { replace: true });
    } else if (!loadingChat) {
      window.sessionStorage.removeItem(key);
      if (searchParams.get("c")) setSearchParams({}, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId, loadingChat]);

  useEffect(() => {
    if (!ticketParam) return;
    apiGet<TicketDetail>(`/tickets/${encodeURIComponent(ticketParam)}`)
      .then((d) => {
        const title = d.ticket.summary.match(/"([^"]+)"/)?.[1] ?? d.ticket.summary;
        setAttachedTicket({ id: d.ticket.id, number: d.ticket.number, title });
      })
      .catch(() => setError("That ticket couldn't be opened here."));
  }, [ticketParam]);

  function startNewChat() {
    setAttachedTicket(null);
    abortRef.current?.abort();
    voice.stop();
    readAloud.cancel();
    setConversationId(null);
    setMessages([]);
    setInput("");
    setError(null);
    setCaptions([]);
    setPulse(null);
    setApproval(null);
    setActiveAgent(null);
    setPendingGate(null);
    setAgentStates(emptyAgentStates());
    inputRef.current?.focus();
  }

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  async function ensureConversation(): Promise<string> {
    if (conversationId) return conversationId;
    const conv = await apiPost<Conversation>("/conversations", {});
    setConversationId(conv.id);
    return conv.id;
  }

  /** Staff only. Asks the server whether this message is about their work (a ticket, an
   * employee's problem) and, if so, shows its answer. False means "their own question": the
   * normal assistant answers it, exactly as for every employee. */
  async function answerAsWorkHelp(query: string, convId: string, assistantMsgId: string): Promise<boolean> {
    const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant" && !m.pending);
    const workTurns: { q: string; a: string }[] = [];
    for (let i = 1; i < messages.length; i++) {
      if (messages[i].work && messages[i - 1].role === "user") {
        workTurns.push({ q: messages[i - 1].content.slice(0, 1000), a: messages[i].content.slice(0, 3900) });
      }
    }
    let res: StaffAnswer & { route: "own" | "work"; ticket?: { id: string; number: string } | null };
    try {
      res = await apiPost("/staff-assistant/ask", {
        question: query, auto: true, ticket_id: attachedTicket?.id ?? null, conversation_id: convId,
        follow_up: !!lastAssistant?.work, history: workTurns.slice(-3),
      });
    } catch (err) {
      // Working on a ticket: say what went wrong. Otherwise the normal assistant still answers.
      if (attachedTicket || (err instanceof ApiError && err.status === 404)) throw err;
      return false;
    }
    if (res.route !== "work") return false;
    // A ticket named in the message stays attached, so follow-up questions keep its context.
    if (res.ticket && !attachedTicket) {
      const t = res.ticket;
      setAttachedTicket({ id: t.id, number: t.number, title: "" });
    }
    const author: AgentKey | null = res.dept === "HR" ? "hr_policy" : res.dept === "IT" ? "it_support" : null;
    setMessages((m) =>
      m.map((msg) =>
        msg.id === assistantMsgId
          ? { ...msg, content: res.answer, pending: false, author, work: { sources: res.sources, dropped: res.dropped ?? 0 } }
          : msg,
      ),
    );
    readAloud.speak(res.answer);
    return true;
  }

  async function handleSend(override?: string) {
    const query = (override ?? input).trim();
    if (!query || isStreaming) return;
    // The person is answering one of the assistant's own steps (a code, yes/no, leave details):
    // that always belongs to the normal assistant.
    const answeringAStep = pendingGate !== null;
    setInput("");
    voice.stop(); // the message is on its way; the person clicks the mic again for the next one
    readAloud.cancel(); // a new question interrupts any answer being read out
    setError(null);
    setCaptions([]);
    setPulse(null);
    setApproval(null);
    setActiveAgent(null);
    setPendingGate(null);
    setAgentStates(emptyAgentStates());

    const assistantMsgId = crypto.randomUUID();
    setMessages((m) => [
      ...m,
      { id: crypto.randomUUID(), role: "user", content: query },
      { id: assistantMsgId, role: "assistant", content: "", pending: true },
    ]);
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;
    let streamedAnswer = "";
    const routeChain: AgentKey[] = [];
    let lastSpecialist: "it_support" | "hr_policy" | null = null;
    function pushRoute(agent: string | null) {
      if (!isKnownAgent(agent)) return;
      if (agent === "it_support" || agent === "hr_policy") lastSpecialist = agent;
      if (routeChain[routeChain.length - 1] !== agent) routeChain.push(agent);
    }

    try {
      const convId = await ensureConversation();

      if (isStaff && !answeringAStep && (await answerAsWorkHelp(query, convId, assistantMsgId))) {
        return; // the work help answered; their own questions continue below, as for everyone
      }

      await streamSSE<ChatEvent>(
        "/chat/stream",
        { message: query, conversation_id: convId },
        (event) => {
          switch (event.type) {
            case "agent_event": {
              setCaptions((c) => [...c, { id: crypto.randomUUID(), agent: event.agent, caption: event.caption }]);
              pushRoute(event.agent);
              const agentKey = event.agent as AgentKey;
              if (["started", "working", "retrieving", "tool_call"].includes(event.status)) {
                setActiveAgent(event.agent);
                setAgentStates((s) => ({ ...s, [agentKey]: { working: true, done: false, bubble: event.caption } }));
              } else if (event.status === "completed") {
                setActiveAgent((cur) => (cur === event.agent ? null : cur));
                setAgentStates((s) => ({ ...s, [agentKey]: { working: false, done: true, bubble: event.caption } }));
              }
              break;
            }

            case "handoff": {
              setCaptions((c) => [...c, { id: crypto.randomUUID(), agent: event.from, caption: event.caption }]);
              pushRoute(event.from);
              pushRoute(event.to);
              setPulse((p) => ({ from: event.from, to: event.to, trigger: (p?.trigger ?? 0) + 1 }));
              setActiveAgent(event.to);
              const toKey = event.to as AgentKey;
              setAgentStates((s) => ({ ...s, [toKey]: { working: true, done: false, bubble: event.caption } }));
              break;
            }

            case "token":
              streamedAnswer += event.text;
              setMessages((m) => m.map((msg) => (msg.id === assistantMsgId ? { ...msg, content: streamedAnswer } : msg)));
              break;

            case "approval_required":
              setApproval({ approvalId: event.approval_id, approverName: event.approver_name, system: event.system });
              setCaptions((c) => [...c, { id: crypto.randomUUID(), agent: "action", caption: event.caption }]);
              break;

            case "confirmation_required": {
              setPendingGate({ gate: event.gate, options: event.options });
              setCaptions((c) => [...c, { id: crypto.randomUUID(), agent: "feedback", caption: event.caption }]);
              const gateRoute = lastSpecialist === "it_support" ? "IT" : lastSpecialist === "hr_policy" ? "HR" : null;
              setMessages((m) =>
                m.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg, content: event.prompt, sources: event.sources, route: gateRoute, routeChain: [...routeChain],
                        pending: false, author: isKnownAgent(event.agent ?? null) ? (event.agent as AgentKey) : null,
                      }
                    : msg,
                ),
              );
              readAloud.speak(event.prompt);
              break;
            }

            case "final":
              setApproval(null);
              setPendingGate(null);
              setActiveAgent(null);
              pushRoute(event.route ? routeToAgentKey(event.route) : null);
              const finalRouteKey = routeToAgentKey(event.route);
              if (finalRouteKey) {
                setAgentStates((s) => ({ ...s, [finalRouteKey]: { working: false, done: true, bubble: s[finalRouteKey]?.bubble ?? null } }));
              }
              setMessages((m) =>
                m.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg,
                        content: event.answer,
                        sources: event.sources,
                        ticketNumber: event.ticket_number,
                        resolved: event.resolved,
                        runId: event.run_id,
                        route: event.route,
                        routeChain: [...routeChain],
                        pending: false,
                        hrRedirect: event.hr_redirect ?? null,
                        hrPrefillText: event.hr_redirect ? query : undefined,
                        suggestions: event.suggestions,
                        author: isKnownAgent(event.agent ?? null) ? (event.agent as AgentKey) : null,
                      }
                    : msg,
                ),
              );
              readAloud.speak(event.answer); // after the answer is on screen
              break;

            case "error":
              setError(event.message);
              setMessages((m) => m.map((msg) => (msg.id === assistantMsgId ? { ...msg, pending: false } : msg)));
              break;
          }
        },
        controller.signal,
      );
    } catch (err) {
      // The chat was removed (only the 10 most recent are kept): the next message starts a new one.
      if (err instanceof ApiError && err.status === 404) setConversationId(null);
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setError(err instanceof Error ? err.message : "Something went wrong talking to the assistant.");
      }
      setMessages((m) => m.map((msg) => (msg.id === assistantMsgId ? { ...msg, pending: false } : msg)));
    } finally {
      setIsStreaming(false);
      // The backend's last event is the Feedback Agent "started" (waiting for feedback), which would otherwise
      // leave the status line stuck on "Working on it" after the turn has actually finished.
      setActiveAgent(null);
      setRefreshKey((k) => k + 1);
    }
  }

  function toggleMic() {
    if (!voice.supported) {
      setVoiceNote("Voice typing isn't available in this browser. Try Chrome or Edge, or type your message.");
      return;
    }
    setVoiceNote(null);
    if (voice.listening) voice.stop();
    else {
      readAloud.cancel(); // stop any answer being read out before listening
      voice.start(input);
    }
  }

  const silenceSeconds = SILENCE_TIMEOUT_MS / 1000;
  const voiceStatus = voice.error
    ? voice.error
    : voiceNote
      ? voiceNote
      : voice.listening
        ? `Listening. Press Enter to send. The mic turns off when you send, or after ${silenceSeconds} seconds of silence.`
        : voice.timedOut
          ? `Mic turned off after ${silenceSeconds} seconds of silence.`
          : null;

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <div className="assistant-layout">
      <div className="sr-only" role="status" aria-live="polite">{announcement}</div>
      <div style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-3)", marginBottom: "var(--space-1)" }}>
          <h1 style={{ fontSize: "1.375rem" }}>Ask the Assistant</h1>
          {messages.length > 0 && (
            <Button variant="ghost" onClick={startNewChat} disabled={isStreaming}>
              <Plus size={14} aria-hidden="true" /> New chat
            </Button>
          )}
        </div>
        <p style={{ marginBottom: "var(--space-4)" }}>{roleConfig.subtitle}</p>
        <InfoBanner id={`assistant-${role}`}>{roleConfig.banner}</InfoBanner>

        <Panel style={{ flex: 1, display: "flex", flexDirection: "column", padding: "var(--space-4)", overflow: "hidden" }}>
          <div
            aria-label="Conversation"
            role="region"
            tabIndex={0}
            style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: "var(--space-4)", paddingRight: "var(--space-2)" }}
          >
            {loadingChat && <p style={{ fontSize: "0.8125rem" }}>Opening your chat...</p>}
            {attachedTicket && messages.length === 0 && (
              <div style={{ display: "grid", gap: "var(--space-3)", fontSize: "0.875rem" }}>
                <p style={{ margin: 0 }}>
                  Let's work on <strong>{attachedTicket.number}</strong>: “{attachedTicket.title}”. I'll use the ticket, what
                  the assistant already tried, the person's records, the company guides and tickets your team already solved.
                </p>
                <div role="group" aria-label="Suggested questions" style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
                  {WORK_STARTERS.map((q) => (
                    <Button key={q} variant="ghost" disabled={isStreaming} onClick={() => handleSend(q)}>{q}</Button>
                  ))}
                </div>
              </div>
            )}
            {messages.length === 0 && !loadingChat && !attachedTicket && (
              <RoleWelcome config={roleConfig} firstName={firstName} disabled={isStreaming} onAsk={(q) => handleSend(q)} />
            )}
            {messages.map((msg) => (
              <MessageBubble key={msg.id} message={msg} showRoutingChain={roleConfig.showRoutingChain} />
            ))}
            <div ref={messagesEndRef} />
          </div>

          {!isStreaming && !pendingGate && (messages[messages.length - 1]?.suggestions?.length ?? 0) > 0 && (
            <div
              role="group"
              aria-label="Suggested replies"
              style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)", marginTop: "var(--space-3)" }}
            >
              {messages[messages.length - 1].suggestions!.map((option) => (
                <Button key={option} variant="ghost" onClick={() => handleSend(option)}>
                  {option}
                </Button>
              ))}
            </div>
          )}

          {pendingGate && !isStreaming && hasOptions && (
            <div role="group" aria-label="Quick answers" style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)", marginTop: "var(--space-3)" }}>
              {pendingGate.options!.map((option, i) => (
                <Button
                  key={option}
                  variant={pendingGate.gate === "leave_confirm" && i === 0 ? "primary" : "ghost"}
                  onClick={() => handleSend(option)}
                >
                  {option}
                </Button>
              ))}
              {!pendingGate.options!.includes("Cancel") && (
                <Button variant="ghost" onClick={() => handleSend("Cancel")}>
                  Cancel
                </Button>
              )}
            </div>
          )}

          {pendingGate && !isStreaming && !hasOptions && (
            <div style={{ display: "flex", gap: "var(--space-2)", marginTop: "var(--space-3)" }}>
              <Button variant="primary" onClick={() => handleSend("Yes")}>
                Yes
              </Button>
              <Button variant="ghost" onClick={() => handleSend("No")}>
                No
              </Button>
            </div>
          )}

          {approval && (
            <div
              role="status"
              style={{
                display: "flex", alignItems: "center", gap: "var(--space-3)", marginTop: "var(--space-3)",
                padding: "var(--space-3) var(--space-4)", borderRadius: "var(--radius-md)",
                background: "var(--bg-elevated)", border: "1px solid var(--warning)", fontSize: "0.8125rem",
              }}
            >
              <ShieldAlert size={18} color="var(--warning)" style={{ flexShrink: 0 }} aria-hidden="true" />
              <span>
                Waiting for <strong>{approval.approverName}</strong>'s approval to access <strong>{approval.system}</strong>.
                This will continue automatically once decided.
              </span>
              <Clock size={16} color="var(--text-muted)" style={{ marginLeft: "auto", flexShrink: 0 }} aria-hidden="true" />
            </div>
          )}

          {error && (
            <div role="alert" style={{ display: "flex", alignItems: "center", gap: 6, marginTop: "var(--space-3)", fontSize: "0.8125rem", color: "var(--danger)" }}>
              <AlertTriangle size={14} aria-hidden="true" /> {error}
            </div>
          )}

          {voiceStatus && (
            <div
              role="status"
              className={voice.listening ? "voice-status voice-status--live" : "voice-status"}
              style={{ color: voice.error ? "var(--danger)" : undefined }}
            >
              {voice.listening && <span className="voice-status__dot" aria-hidden="true" />}
              {voiceStatus}
            </div>
          )}

          {attachedTicket && (
            <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", marginTop: "var(--space-3)", fontSize: "0.8125rem", color: "var(--text-secondary)" }}>
              <span>
                About ticket{" "}
                <Link to={`/app/tickets?ticket=${attachedTicket.id}`} style={{ color: "var(--accent-primary)", fontWeight: 600 }}>
                  {attachedTicket.number}
                </Link>
              </span>
              <button
                type="button"
                onClick={() => setAttachedTicket(null)}
                aria-label={`Stop asking about ticket ${attachedTicket.number}`}
                style={{ background: "none", border: "none", color: "var(--text-muted)", cursor: "pointer", fontSize: "1rem", lineHeight: 1, padding: "0 4px" }}
              >
                ×
              </button>
            </div>
          )}
          <div style={{ display: "flex", gap: "var(--space-2)", marginTop: "var(--space-3)", alignItems: "flex-end" }}>
            <button
              type="button"
              className={`voice-btn${voice.listening ? " voice-btn--on" : ""}${voice.supported ? "" : " voice-btn--unsupported"}`}
              onClick={toggleMic}
              aria-pressed={voice.listening}
              aria-label={voice.listening ? "Stop voice input" : "Start voice input"}
              title={voice.supported ? (voice.listening ? "Stop voice input" : "Speak your message") : "Voice typing needs Chrome or Edge"}
            >
              <Mic size={20} aria-hidden="true" />
            </button>
            {readAloud.supported && (
              <button
                type="button"
                className={`voice-btn${readAloud.enabled ? " voice-btn--on" : ""}`}
                onClick={() => readAloud.setEnabled(!readAloud.enabled)}
                aria-pressed={readAloud.enabled}
                aria-label="Read answers aloud"
                title={readAloud.enabled ? (readAloud.speaking ? "Stop reading and turn off read-aloud" : "Turn off read-aloud") : "Read answers aloud"}
              >
                {readAloud.enabled ? <Volume2 size={20} aria-hidden="true" /> : <VolumeX size={20} aria-hidden="true" />}
              </button>
            )}
            <textarea
              ref={inputRef}
              aria-label="Your message to the assistant"
              autoComplete="off"
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                if (voice.listening) voice.syncText(e.target.value);
              }}
              onKeyDown={handleKeyDown}
              placeholder={
                isStreaming
                  ? "Waiting for a response..."
                  : voice.listening
                    ? "Listening… start speaking"
                    : "Type or speak a message..."
              }
              disabled={isStreaming}
              rows={voice.listening || input.length > 80 ? 3 : 1}
              style={{
                flex: 1, resize: "none", fontFamily: "var(--font-body)", fontSize: "0.875rem",
                padding: "var(--space-3) var(--space-4)", borderRadius: "var(--radius-md)",
                background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)",
                color: "var(--text-primary)", maxHeight: 120,
              }}
            />
            <Button
              variant="primary"
              onClick={() => handleSend()}
              disabled={isStreaming || !input.trim()}
              style={{ display: "inline-flex", alignItems: "center", gap: 6, flexShrink: 0 }}
            >
              <Send size={16} aria-hidden="true" /> Send
            </Button>
          </div>
        </Panel>
      </div>

      {role === "admin" ? (
        <AgentActivityPanel activeAgent={activeAgent} pulse={pulse} captions={captions} agentStates={agentStates} />
      ) : (
        <RoleSidePanel role={role} activeAgent={activeAgent} refreshKey={refreshKey} />
      )}
    </div>
  );
}

function MessageBubble({ message, showRoutingChain }: { message: ChatMessage; showRoutingChain: boolean }) {
  const isUser = message.role === "user";
  // Who is speaking: the named author (The Task Action Agent / the Ticket Agent) if there is one, else the route's specialist.
  const routeKey = !isUser ? (message.author ?? routeToAgentKey(message.route ?? null)) : null;
  const identity = routeKey ? AGENTS[routeKey] : null;
  const chain = !isUser ? (message.routeChain ?? []).filter((k) => k !== routeKey || (message.routeChain?.length ?? 0) === 1) : [];
  return (
    <div style={{ display: "flex", justifyContent: isUser ? "flex-end" : "flex-start" }}>
      <div
        style={{
          maxWidth: "80%", padding: "var(--space-3) var(--space-4)", borderRadius: "var(--radius-md)",
          background: isUser ? "var(--accent-primary)" : "var(--bg-elevated)",
          color: isUser ? "var(--text-on-accent)" : "var(--text-primary)",
          border: isUser ? "none" : "1px solid var(--border-subtle)",
          fontSize: "0.875rem", lineHeight: 1.5,
        }}
      >
        {!isUser && showRoutingChain && chain.length > 1 && (
          <div
            style={{
              display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap", fontSize: "0.8125rem",
              color: "var(--text-muted)", marginBottom: "var(--space-2)",
            }}
          >
            {chain.map((key, i) => (
              <span key={key} style={{ display: "flex", alignItems: "center", gap: 4 }}>
                <AgentAvatar agent={key} size={20} />
                <span style={{ fontWeight: 600, color: `var(--agent-${key})` }}>
                  {AGENTS[key].name}
                </span>
                {i < chain.length - 1 && <span>→</span>}
              </span>
            ))}
          </div>
        )}
        {identity && (
          <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", marginBottom: "var(--space-2)" }}>
            <AgentAvatar agent={routeKey as AgentKey} size={30} />
            <span style={{ fontSize: "0.8125rem", fontWeight: 700, color: `var(--agent-${identity.key})` }}>
              {identity.name}
              <span style={{ fontWeight: 500, color: "var(--text-muted)" }}> · AI agent</span>
            </span>
          </div>
        )}
        {isUser || message.pending ? (
          message.content || (message.pending ? "..." : "")
        ) : (
          <div className={message.work ? `markdown-answer ${staffStyles.answer}` : "markdown-answer"}>
            <Markdown remarkPlugins={[remarkGfm]}>{message.content}</Markdown>
          </div>
        )}

        {!isUser && message.work && <WorkSources work={message.work} />}

        {!isUser && message.ticketNumber && (
          <div style={{ marginTop: "var(--space-3)" }}>
            <Badge label={`Ticket ${message.ticketNumber}`} tone="warning" />
          </div>
        )}

        {!isUser && message.sources && message.sources.length > 0 && (
          <div style={{ marginTop: "var(--space-3)", display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
            {Array.from(new Set(message.sources.map((s) => s.title))).map((title) => (
              <span
                key={title}
                style={{
                  display: "inline-flex", alignItems: "center", gap: 4, fontSize: "0.8125rem",
                  color: "var(--text-muted)", border: "1px solid var(--border-subtle)",
                  borderRadius: "var(--radius-full)", padding: "2px 8px",
                }}
              >
                <BookOpen size={12} aria-hidden="true" /> Source: {title}
              </span>
            ))}
          </div>
        )}

        {!isUser && !message.pending && message.hrRedirect && (
          <HrRedirectCard redirect={message.hrRedirect} originalText={message.hrPrefillText} />
        )}

        {!isUser && !message.pending && message.runId && !message.suggestions?.length && (
          <div style={{ marginTop: "var(--space-3)" }}>
            <FeedbackWidget runId={message.runId} resolved={message.resolved ?? false} />
          </div>
        )}
      </div>
    </div>
  );
}


/** Under a work-help answer (staff): where it came from, with links, and any AI suggestion that
 * was left out because the server couldn't find it in the company's guides or tickets. */
function WorkSources({ work }: { work: NonNullable<ChatMessage["work"]> }) {
  return (
    <div style={{ marginTop: "var(--space-3)", display: "grid", gap: "var(--space-2)", fontSize: "0.8125rem" }}>
      {work.sources.length > 0 && (
        <ul aria-label="Sources" style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 4 }}>
          {work.sources.map((s) => (
            <li key={s.label} style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--text-muted)" }}>
              <BookOpen size={12} aria-hidden="true" /> [{s.label}]{" "}
              <Link to={s.kind === "guide" ? `/app/kb?article=${s.id}` : `/app/tickets?ticket=${s.id}`} style={{ color: "var(--accent-primary)" }}>
                {s.kind === "guide" ? `Guide: ${s.title}` : s.kind === "ticket" ? `Ticket ${s.title}` : `Solved ticket ${s.title}`}
              </Link>
            </li>
          ))}
        </ul>
      )}
      <span style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>
        Help for your work, only from the company's guides, past tickets and records, never the internet.
        {work.dropped > 0 && ` ${work.dropped} AI suggestion${work.dropped === 1 ? " was" : "s were"} left out because ${work.dropped === 1 ? "it wasn't" : "they weren't"} backed by them.`}
      </span>
    </div>
  );
}
