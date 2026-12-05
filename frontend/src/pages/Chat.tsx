// Team chat (Slack-style): channels, incident war rooms, direct messages and Cha, the AI assistant.
// Everything is a real endpoint: messages, tasks and cards live in the shared event store (GET/POST /chat/*, /tasks).
// Cha answers with a real model; its suggestions arrive as action cards whose exact parameters the server resolved.
// A card does nothing until a human with the right role clicks it; the click is the same command the UI sends.
// Rendering uses React text nodes only (never HTML), so no message can inject markup.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, INCIDENTS, postJson, type ApiError, type Rec } from "../api";
import { store, useSession } from "../session";
import { ApiState, Badge, Sprout, useSend } from "../ui";

export type Dir = { me: { user: string; role: string }; bot: { id: string; name: string; ai: boolean };
  users: { user: string; role: string; name: string }[];
  channels: { key: string; topic: string; feed?: string; activity: number }[];
  warrooms: { key: string; status: string; severity: string | null; service: string; activity: number }[];
  dms: { key: string; with: string; name: string; role: string; activity: number }[];
  commands: { name: string; usage: string; help: string }[] };
type Msg = Rec & { id: number; ts: string; author: string; role: string; kind: "user" | "bot" | "event"; text: string };

const EMOJI: Record<string, string> = {
  red_circle: "🔴", robot_face: "🤖", white_check_mark: "✅", thumbsup: "👍", gear: "⚙️", warning: "⚠️",
  rotating_light: "🚨", checkered_flag: "🏁", raised_hand: "✋", clipboard: "📋", octagonal_sign: "🛑",
};
export const DIR = "/chat/directory";
export const msgPath = (k: string) => `/chat/${encodeURIComponent(k)}/messages`;
const seenKey = (me: string, k: string) => `seen:${me}:${k}`;
export const nameOf = (u: string) => (u === "cha" ? "Cha" : u === "platform" ? "Platform" : u.split(".")[0].replace(/^./, (c) => c.toUpperCase()));
const talksToCha = (key: string, text: string) => key.includes("+cha") || /(^|\s)@cha\b/.test(text) || /^\/(ask|brief)\b/.test(text.trim());
const timeOf = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka", hour: "2-digit", minute: "2-digit" });

/** Slack mrkdwn subset + @mentions + incident links. Text nodes only. */
export function Mrkdwn({ text, me }: { text: string; me?: string }) {
  const unescape = (s: string) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  const out: ReactNode[] = [];
  text.split("\n").forEach((line, li) => {
    if (li) out.push(<br key={`br${li}`} />);
    // emphasis only at word boundaries, like Slack: snake_case identifiers stay intact
    line.split(/((?<![\w*])\*[^*\n]+\*(?![\w*])|`[^`\n]+`|(?<!\w)_[^_\n]+_(?!\w)|(?<!\w):[a-z_]+:|@[a-z0-9][a-z0-9._-]*[a-z0-9]|\bINC-[0-9a-f]{8}\b)/g).forEach((tok, i) => {
      const k = `${li}-${i}`;
      if (!tok) return;
      if (/^\*[^*]+\*$/.test(tok)) out.push(<strong key={k}>{unescape(tok.slice(1, -1))}</strong>);
      else if (/^`[^`]+`$/.test(tok)) out.push(<code key={k}>{unescape(tok.slice(1, -1))}</code>);
      else if (/^_[^_]+_$/.test(tok)) out.push(<em key={k}>{unescape(tok.slice(1, -1))}</em>);
      else if (/^:[a-z_]+:$/.test(tok)) out.push(<span key={k}>{EMOJI[tok.slice(1, -1)] ?? tok}</span>);
      else if (tok.startsWith("@")) out.push(<span key={k} className={`mention ${tok.slice(1) === me ? "me" : ""}`}>{tok}</span>);
      else if (tok.startsWith("INC-")) out.push(<a key={k} href={`#incidents/${tok}`}>{tok}</a>);
      else out.push(<span key={k}>{unescape(tok)}</span>);
    });
  });
  return <>{out}</>;
}

export function Avatar({ who, role }: { who: string; role: string }) {
  if (who === "cha") return <span className="av bot" aria-hidden="true"><Sprout size={18} /></span>;
  if (who === "platform") return <span className="av sys" aria-hidden="true">⚙</span>;
  return <span className={`av r-${role}`} aria-hidden="true">{nameOf(who).slice(0, 1)}</span>;
}

export function ChatPage({ initial }: { initial?: string }) {
  const { t, identity } = useSession();
  const me = identity["X-Demo-User"];
  const dir = useQuery({ queryKey: [DIR, me], queryFn: () => getJson<Dir>(DIR), refetchInterval: 5000 });
  const d = dir.data?.data;
  const [key, setKeyState] = useState(initial || store.get(`chat:last:${me}`) || "general");
  const [side, setSide] = useState(() => store.get("chat:side") !== "0");
  const [showAll, setShowAll] = useState(false);
  const setKey = (k: string) => { setKeyState(k); store.set(`chat:last:${me}`, k); history.replaceState(null, "", `#chat/${k}`); };
  useEffect(() => { if (initial) setKeyState(initial); }, [initial]);
  // a role switch changes who "me" is: the previous identity's DM is not ours any more
  useEffect(() => { if (key.startsWith("dm:") && !key.split(/[:+]/).includes(me)) setKey("general"); }, [me]); // eslint-disable-line react-hooks/exhaustive-deps

  const all = useMemo(() => (d ? [...d.channels, ...d.warrooms, ...d.dms] : []), [d]);
  // unread: `activity` is a monotonic counter per conversation; the first sighting is the baseline (nothing starts unread)
  const seen = (k: string, a: number) => { const v = store.get(seenKey(me, k)); if (v === null) { store.set(seenKey(me, k), String(a)); return a; } return Number(v); };
  const unread = (k: string, a: number) => k !== key && a > seen(k, a);
  const current = all.find((c) => c.key === key);
  useEffect(() => { if (current) store.set(seenKey(me, key), String(current.activity)); }, [current?.activity, key, me]); // eslint-disable-line react-hooks/exhaustive-deps

  if (dir.error) return <ApiState error={dir.error} what={t("Chat")} />;
  const wr = d?.warrooms.find((w) => w.key === key);
  const dm = d?.dms.find((x) => x.key === key);
  const ch = d?.channels.find((c) => c.key === key);
  const title = ch ? `# ${ch.key}` : wr ? wr.key : dm ? dm.name : key;
  const topic = ch?.topic ?? (wr ? `${wr.severity ?? ""} · ${wr.status.toLowerCase().replace(/_/g, " ")} · ${wr.service} · ${t("war room")}`
    : dm?.with === "cha" ? t("Your AI ops assistant. Ask anything, or type / for commands.") : dm ? `${t("Direct message")} · ${dm.role}` : "");
  return (
    <div className={`chat-app ${side ? "with-side" : ""}`}>
      <nav className="chat-rail" aria-label={t("Conversations")}>
        <RailSection title={t("Channels")}>
          {d?.channels.map((c) => <RailItem key={c.key} on={key === c.key} unread={unread(c.key, c.activity)} onClick={() => setKey(c.key)}
            icon={<span className="hash">#</span>} label={c.key} />)}
        </RailSection>
        <RailSection title={t("Direct messages")}>
          {d?.dms.map((x) => <RailItem key={x.key} on={key === x.key} unread={unread(x.key, x.activity)} onClick={() => setKey(x.key)}
            icon={<Avatar who={x.with} role={x.role} />} label={x.name} sub={x.with === "cha" ? (d.bot.ai ? "AI" : t("AI off")) : x.role} />)}
        </RailSection>
        <RailSection title={t("War rooms")} count={d?.warrooms.length}>
          {(showAll ? d?.warrooms ?? [] : (d?.warrooms ?? []).filter((w, i) => i < 8 || w.key === key)).map((w) => <RailItem key={w.key} on={key === w.key} unread={unread(w.key, w.activity)} onClick={() => setKey(w.key)}
            icon={<span className={`sevdot s-${(w.severity ?? "").replace("SEV-", "")}`} />} label={w.key} sub={w.status.toLowerCase().replace(/_/g, " ")} />)}
          {d && d.warrooms.length > 8 && <button className="rail-more" onClick={() => setShowAll(!showAll)}>{showAll ? t("Show fewer") : `${t("Show all")} ${d.warrooms.length}`}</button>}
          {d && d.warrooms.length === 0 && <p className="muted small rail-empty">{t("No open incidents.")}</p>}
        </RailSection>
      </nav>
      <section className="chat-main" aria-label={title}>
        <header className="chat-head">
          <div className="chat-title"><h1>{title}</h1>{topic && <span className="muted">{topic}</span>}</div>
          <div className="chat-tools">
            {wr && <a className="btn-link" href={`#incidents/${wr.key}`}>{t("Open incident")} →</a>}
            <ClearHistory key={key} chan={key} cha={dm?.with === "cha"} />
            <button className={side ? "on" : ""} aria-pressed={side} onClick={() => { setSide(!side); store.set("chat:side", side ? "0" : "1"); }}>{t("Tasks")}</button>
          </div>
        </header>
        {d && <Conversation key={`${key}|${me}`} chan={key} dir={d} />}
      </section>
      {side && d && <TaskPanel chan={key} dir={d} incident={wr?.key} />}
    </div>
  );
}

/** Clear this conversation for me only. Two steps; nothing is deleted server-side (kept in the audit log). */
function ClearHistory({ chan, cha }: { chan: string; cha: boolean }) {
  const { t } = useSession();
  const [arm, setArm] = useState(false);
  const clear = useSend(`/chat/${encodeURIComponent(chan)}/clear`, [msgPath(chan)]);
  if (!arm) return <button onClick={() => setArm(true)} title={t("Hide this conversation's history for you only. It stays in the audit log.")}>{cha ? t("New chat") : t("Clear history")}</button>;
  return (
    <span className="clear-confirm" role="alertdialog" aria-label={t("Confirm clear history")}>
      <span className="muted small">{cha ? t("Start fresh? Cha forgets this conversation.") : t("Clear for you? Others still see it.")}</span>
      <button className="danger small" disabled={clear.isPending} onClick={() => clear.mutate({ body: {} }, { onSettled: () => setArm(false) })}>{t("Clear")}</button>
      <button className="small" onClick={() => setArm(false)}>{t("Cancel")}</button>
    </span>
  );
}

function RailSection({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  const [open, setOpen] = useState(true);
  return (
    <div className="rail-sec">
      <button className="rail-head" aria-expanded={open} onClick={() => setOpen(!open)}><span className="caret">▾</span>{title}{count ? <span className="count">{count}</span> : null}</button>
      {open && <div className="rail-items">{children}</div>}
    </div>
  );
}

function RailItem({ on, unread, onClick, icon, label, sub }: { on: boolean; unread: boolean; onClick: () => void; icon: ReactNode; label: string; sub?: string }) {
  return (
    <button className={`rail-item ${on ? "on" : ""} ${unread ? "unread" : ""}`} aria-current={on ? "true" : undefined} onClick={onClick}>
      {icon}<span className="rail-label">{label}</span>{sub && <span className="rail-sub">{sub}</span>}{unread && <span className="udot" aria-label="unread" />}
    </button>
  );
}

// ---- one conversation ----------------------------------------------------------------------------------------------

function Conversation({ chan, dir }: { chan: string; dir: Dir }) {
  const { t, identity } = useSession();
  const me = identity["X-Demo-User"];
  const qc = useQueryClient();
  const path = msgPath(chan);
  const q = useQuery({ queryKey: [path, me], queryFn: () => getJson<{ messages: Msg[]; cleared_upto?: number | null }>(path), refetchInterval: 2500 });
  const msgs = q.data?.data.messages ?? [];
  const [pending, setPending] = useState<{ text: string; cha: boolean } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useEffect(() => { const el = scroller.current; if (el && stick.current) el.scrollTop = el.scrollHeight; }, [msgs.length, pending]);
  const send = async (text: string) => {
    setErr(null); setPending({ text, cha: talksToCha(chan, text) }); stick.current = true;
    try { await postJson(path, { text }, identity); } catch (e) { setErr(e); }
    await qc.invalidateQueries({ queryKey: [path] }); qc.invalidateQueries({ queryKey: [DIR] }); qc.invalidateQueries({ queryKey: ["/tasks"] });
    setPending(null);
  };
  // a question handed over from "Ask Cha" on the Command center: send it once, here, where the answer will appear
  useEffect(() => {
    const queued = store.get(`chat:queue:${chan}`);
    if (queued) { store.set(`chat:queue:${chan}`, ""); try { localStorage.removeItem(`chat:queue:${chan}`); } catch { /* fine */ } void send(queued); }
  }, [chan]); // eslint-disable-line react-hooks/exhaustive-deps
  let lastDay = "";
  let prev: Msg | null = null;
  return (
    <>
      <div className="chat-scroll" ref={scroller} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
        {q.isLoading && <p className="muted chat-empty">{t("Loading")}…</p>}
        <ApiState error={q.error} what={t("Messages")} />
        {q.data?.data.cleared_upto ? <div className="day cleared"><span>{t("Earlier messages cleared for you · kept in the audit log")}</span></div> : null}
        {q.data && msgs.length === 0 && !pending && <Empty chan={chan} dir={dir} onPick={send} />}
        {msgs.map((m) => {
          // platform events carry the incident's replay clock, chat the wall clock: only chat messages draw day lines
          const day = m.kind === "event" ? lastDay : new Date(m.ts).toLocaleDateString("en-GB", { timeZone: "Asia/Dhaka", weekday: "long", day: "numeric", month: "short" });
          const showDay = m.kind !== "event" && day !== lastDay;
          lastDay = day;
          const grouped = !showDay && !!prev && prev.author === m.author && m.kind !== "event" && prev.kind !== "event" && !m.card && !prev.card
            && new Date(m.ts).getTime() - new Date(prev.ts).getTime() < 5 * 60_000;
          prev = m;
          return (
            <div key={`${m.kind}-${m.id}`}>
              {showDay && <div className="day"><span>{day}</span></div>}
              <Message m={m} grouped={grouped} chan={chan} me={me} />
            </div>);
        })}
        {pending && <div className="msg pending"><Avatar who={me} role={identity["X-Demo-Role"]} /><div className="msg-body"><div className="msg-meta"><strong>{nameOf(me)}</strong> <small className="muted">{t("sending…")}</small></div><div className="msg-text"><Mrkdwn text={pending.text} me={me} /></div></div></div>}
        {pending?.cha && <div className="msg typing"><Avatar who="cha" role="agent" /><div className="msg-body"><div className="msg-meta"><strong>Cha</strong> <small className="muted">{t("is thinking…")}</small></div><div className="dots" aria-label={t("Cha is thinking")}><i /><i /><i /></div></div></div>}
      </div>
      {err ? <div className="chat-err"><ApiState error={err} what={t("Send")} /></div> : null}
      <Composer chan={chan} dir={dir} onSend={send} busy={!!pending} />
    </>
  );
}

function Empty({ chan, dir, onPick }: { chan: string; dir: Dir; onPick: (s: string) => void }) {
  const { t } = useSession();
  if (!chan.includes("+cha")) return <div className="chat-empty"><h2>{t("Start the conversation")}</h2><p className="muted">{t("Type a message, @mention someone, or / for commands.")}</p></div>;
  return (
    <div className="chat-empty">
      <span className="hello"><Sprout size={44} /></span>
      <h2>{t("Hi, I'm Cha")}</h2>
      <p className="muted">{dir.bot.ai ? t("I read incidents, tasks and allowlisted tools, and suggest the next step as a card. I never approve, execute or close anything myself.")
        : t("The AI model is not configured on this server, so I can only run slash commands.")}</p>
      <div className="starter">{["What is waiting on me?", "/brief", "/mine", "/status"].map((s) => <button key={s} className="chip-s" onClick={() => onPick(s)}>{s}</button>)}</div>
    </div>
  );
}

function Message({ m, grouped, chan, me }: { m: Msg; grouped: boolean; chan: string; me: string }) {
  const { t } = useSession();
  const time = timeOf(m.ts);
  if (m.kind === "event") {
    return (
      <div className="msg event">
        <span className="ev-time" title={`${t("Replay time (incident clock), not wall clock")}: UTC ${m.ts}`}>{time}</span>
        <div className="msg-body">
          {chan === "incidents" && m.incident_id && <a className="ev-inc" href={`#chat/${m.incident_id}`}>{m.incident_id}</a>}
          {(m.blocks ?? []).map((b: Rec, j: number) =>
            b.type === "section" ? <div key={j} className="msg-text"><Mrkdwn text={b.text.text} me={me} /></div>
            : b.type === "actions" ? <SlackButtons key={j} block={b} />
            : b.type === "context" ? <div key={j} className="muted small"><Mrkdwn text={b.elements?.[0]?.text ?? ""} /></div> : null)}
        </div>
      </div>);
  }
  const mentioned = (m.mentions ?? []).includes(me) && m.author !== me;
  return (
    <div className={`msg ${grouped ? "grouped" : ""} ${m.kind === "bot" ? "bot" : ""} ${mentioned ? "mentioned" : ""} ${m.result === "refused" ? "refused" : ""}`}>
      {grouped ? <span className="ev-time hover">{time}</span> : <Avatar who={m.author} role={m.role} />}
      <div className="msg-body">
        {!grouped && <div className="msg-meta">
          <strong>{nameOf(m.author)}</strong>
          {m.author === "cha"
            ? m.ai?.model ? <Badge kind="AI">AI · {String(m.ai.model).split("/").pop()}</Badge> : <Badge kind="none">{m.note ? t("notification") : t("command")}</Badge>
            : <span className="role-tag">{m.role}</span>}
          <time dateTime={m.ts} title={`UTC ${m.ts}`}>{time}</time>
        </div>}
        <div className="msg-text"><Mrkdwn text={m.text} me={me} /></div>
        {m.data?.mcp && <pre className="mcp-out">{String(m.data.mcp)}</pre>}
        {(m.tools_used ?? []).length > 0 && <div className="tools-used">{t("looked up")} {m.tools_used.map((x: string) => <code key={x}>{x}</code>)}</div>}
        {m.card && <ActionCard card={m.card} chan={chan} />}
        {m.ai && <div className="ai-meta">{[m.ai.latency_ms != null && `${m.ai.latency_ms} ms`, m.ai.tokens != null && `${m.ai.tokens} tokens`,
          `${m.ai.model_calls} model call${m.ai.model_calls === 1 ? "" : "s"}`, m.ai.provider_host].filter(Boolean).join(" · ")}</div>}
      </div>
    </div>
  );
}

/** Server-resolved action card. Nothing happens until a human clicks; the server re-checks role and state. */
function ActionCard({ card, chan }: { card: Rec; chan: string }) {
  const { t } = useSession();
  const [why, setWhy] = useState<string>(card.rationale_hint ?? "");
  const act = useSend(`/chat/${encodeURIComponent(chan)}/cards/${card.card_id}`, [msgPath(chan), INCIDENTS]);
  const res = act.data?.data as Rec | undefined;
  const done = card.done;
  return (
    <div className={`card-act ${done ? "used" : ""}`}>
      <div className="card-top">
        <span className="card-kind">{card.suggested_by ? <>✦ {t("Suggested by Cha")}</> : t("Action card")}</span>
        {card.approver_role && <Badge kind="NEEDS_APPROVAL">{t("needs")} {card.approver_role}</Badge>}
      </div>
      <div className="card-summary"><Mrkdwn text={String(card.summary)} /></div>
      <div className="card-params">
        {card.incident_id && <a href={`#incidents/${card.incident_id}`}>{card.incident_id}</a>}
        {card.plan_digest && <span>{t("digest")} <code>{String(card.plan_digest).slice(0, 12)}</code></span>}
        {card.candidate_id && <span>{t("candidate")} <code>{card.candidate_id}</code></span>}
        {card.dataset && <span>{t("dataset")} <code>{card.dataset}</code></span>}
      </div>
      {done ? <p className={`card-done ${done.outcome}`}>{done.outcome === "accepted" ? "✔" : "✘"} {t("Used by")} <strong>{done.by}</strong> · {done.detail}</p>
        : <div className="card-form">
          {card.needs_rationale && <input value={why} onChange={(e) => setWhy(e.target.value)} placeholder={t("Rationale (required)")} aria-label={t("Rationale")} />}
          <button className={card.action === "reject" ? "" : "primary"} disabled={act.isPending || (card.needs_rationale && why.trim().length < 3)}
            onClick={() => act.mutate({ body: { rationale: why } })}>{act.isPending ? t("Sending…") : card.label}</button>
        </div>}
      {res && !done && <p className={`card-done ${res.outcome}`}>{res.outcome === "accepted" ? "✔" : "✘"} {res.detail}</p>}
      <ApiState error={act.error} what={t("Action")} />
    </div>
  );
}

function SlackButtons({ block }: { block: Rec }) {
  const { t } = useSession();
  const send = useSend("/integrations/slack/demo/click", []);
  const [reply, setReply] = useState<string | null>(null);
  return (
    <div className="chat-actions">
      {(block.elements ?? []).map((el: Rec) => (
        <button key={el.action_id} className={el.style === "primary" ? "primary small" : el.style === "danger" ? "danger small" : "small"} disabled={send.isPending}
          onClick={() => send.mutate({ body: { action_id: el.action_id, value: el.value } },
            { onSuccess: (r) => setReply(String((r.data as Rec).text)), onError: (e) => setReply(String((e as unknown as ApiError).message ?? e)) })}>
          {el.text?.text}</button>))}
      {reply && <small className="muted">{t("Slack replied")}: {reply}</small>}
    </div>
  );
}

// ---- composer: slash commands and @mentions --------------------------------------------------------------------------

function Composer({ chan, dir, onSend, busy }: { chan: string; dir: Dir; onSend: (t: string) => void; busy: boolean }) {
  const { t } = useSession();
  const [text, setText] = useState("");
  const [sel, setSel] = useState(0);
  const ta = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { ta.current?.focus(); }, [chan]);
  const word = text.split(/\s/).pop() ?? "";
  const slashing = /^\/[a-z-]*$/.test(text);
  const options: { label: string; insert: string; help: string }[] = slashing
    ? dir.commands.filter((c) => `/${c.name}`.startsWith(text)).map((c) => ({ label: c.usage, insert: `/${c.name} `, help: c.help }))
    : word.startsWith("@")
      ? [{ user: "cha", role: "AI assistant", name: "Cha" }, ...dir.users].filter((u) => u.user.startsWith(word.slice(1)) && u.user !== dir.me.user)
        .map((u) => ({ label: `@${u.user}`, insert: `@${u.user} `, help: `${u.name} · ${u.role}` }))
      : [];
  const pick = (o: { insert: string }) => {
    setText(slashing ? o.insert : text.slice(0, text.length - word.length) + o.insert);
    setSel(0); requestAnimationFrame(() => ta.current?.focus());
  };
  const submit = () => {
    const v = text.trim();
    if (!v || busy) return;
    onSend(v); setText("");
    if (ta.current) ta.current.style.height = "auto";
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (options.length) {
      const i = Math.min(sel, options.length - 1);
      if (e.key === "ArrowDown") { e.preventDefault(); setSel((i + 1) % options.length); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setSel((i - 1 + options.length) % options.length); return; }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) { e.preventDefault(); pick(options[i]); return; }
    }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
  };
  const where = chan.startsWith("dm:") ? "" : chan.startsWith("INC-") ? chan : `#${chan}`;
  const ph = chan.includes("+cha") ? t("Ask Cha anything, or / for commands") : `${t("Message")} ${where}`.trim();
  return (
    <div className="composer">
      {options.length > 0 && (
        <ul className="suggest" role="listbox" aria-label={t("Suggestions")}>
          {options.slice(0, 9).map((o, i) => (
            <li key={o.label} role="option" aria-selected={i === Math.min(sel, options.length - 1)} className={i === Math.min(sel, options.length - 1) ? "on" : ""}
              onMouseDown={(e) => { e.preventDefault(); pick(o); }}><code>{o.label}</code><span className="muted">{o.help}</span></li>))}
        </ul>)}
      <div className="composer-box">
        <textarea ref={ta} rows={1} value={text} placeholder={ph} aria-label={t("Message")}
          onChange={(e) => { setText(e.target.value); setSel(0); e.target.style.height = "auto"; e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`; }}
          onKeyDown={onKey} />
        <button className="primary send" onClick={submit} disabled={!text.trim() || busy} aria-label={t("Send")}>
          <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 21 3l-8 18-2-8-8-2z" fill="currentColor" /></svg></button>
      </div>
      <div className="composer-hint muted"><kbd>/</kbd> {t("commands")} · <kbd>@</kbd> {t("mention")} · <kbd>Enter</kbd> {t("send")} · <kbd>Shift</kbd>+<kbd>Enter</kbd> {t("new line")}</div>
    </div>
  );
}

// ---- side panel: tasks for this conversation -------------------------------------------------------------------------

function TaskPanel({ chan, dir, incident }: { chan: string; dir: Dir; incident?: string }) {
  const { t } = useSession();
  const tasks = useQuery({ queryKey: ["/tasks"], queryFn: () => getJson<{ tasks: Rec[] }>("/tasks"), refetchInterval: 5000 });
  const create = useSend("/tasks", ["/tasks", DIR]);
  const [title, setTitle] = useState("");
  const [who, setWho] = useState("");
  const all = tasks.data?.data.tasks ?? [];
  const mine = dir.me.user;
  const shown = all.filter((x) => x.status !== "done" && (incident ? x.incident_id === incident : x.assignee === mine || (!x.assignee && x.created_by === mine)));
  const add = () => {
    if (title.trim().length < 2) return;
    create.mutate({ body: { title: title.trim(), assignee: who || null, incident_id: incident ?? null } }, { onSuccess: () => { setTitle(""); setWho(""); } });
  };
  return (
    <aside className="chat-side" aria-label={t("Tasks")}>
      <div className="side-head"><h2>{incident ? t("Incident tasks") : t("My tasks")}</h2><a href="#board">{t("Board")} →</a></div>
      <div className="side-new">
        <input value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} placeholder={incident ? `${t("New task for")} ${incident}` : t("New task…")} aria-label={t("New task")} />
        <div className="row">
          <select value={who} onChange={(e) => setWho(e.target.value)} aria-label={t("Assignee")}><option value="">{t("Unassigned")}</option>
            {dir.users.map((u) => <option key={u.user} value={u.user}>{u.name} · {u.role}</option>)}</select>
          <button className="primary small" onClick={add} disabled={title.trim().length < 2 || create.isPending}>{t("Add")}</button>
        </div>
        <ApiState error={create.error} what={t("Task")} />
      </div>
      <ul className="side-tasks">
        {shown.map((x) => <TaskRow key={x.task_id} task={x} users={dir.users} />)}
        {tasks.data && shown.length === 0 && <li className="muted small">{incident ? t("No open tasks for this incident.") : t("Nothing assigned to you.")}</li>}
      </ul>
      <p className="muted small side-tip"><code>/task title @user !high</code> {t("works in any channel")}{chan.startsWith("INC-") ? ` ${t("and links this incident")}` : ""}.</p>
    </aside>
  );
}

const NEXT: Record<string, string> = { todo: "doing", doing: "done", blocked: "doing", done: "todo" };

export function TaskRow({ task, users }: { task: Rec; users: Dir["users"] }) {
  const { t } = useSession();
  const patch = useSend(`/tasks/${task.task_id}`, ["/tasks"], "PATCH");
  const next = NEXT[task.status] ?? "todo";
  return (
    <li className={`trow p-${task.priority}`}>
      <button className={`tcheck s-${task.status}`} title={`${t("Move to")} ${next}`} aria-label={`${task.title}: ${task.status}. ${t("Move to")} ${next}`}
        onClick={() => patch.mutate({ body: { status: next } })} disabled={patch.isPending} />
      <div className="tbody">
        <div className="ttitle">{task.title}</div>
        <div className="tmeta">
          <span className={`tstat s-${task.status}`}>{task.status}</span>
          {task.priority !== "normal" && <span className={`tprio p-${task.priority}`}>{task.priority}</span>}
          <select value={task.assignee ?? ""} onChange={(e) => patch.mutate({ body: { assignee: e.target.value || null } })} aria-label={t("Assignee")}>
            <option value="">{t("Unassigned")}</option>{users.map((u) => <option key={u.user} value={u.user}>@{u.user}</option>)}</select>
        </div>
      </div>
    </li>
  );
}
