// Demo Slack channel (roadmap #2). The messages are Slack Block Kit built by GET /integrations/slack/demo/channel from
// the event log; a button sends POST /integrations/slack/demo/click, which signs a real Slack interaction payload as
// your demo identity's mapped Slack user and runs it through the same verified handler as real Slack. Rendering uses
// React text nodes only (never HTML), so message text can't inject markup.
import { useState, type ReactNode } from "react";
import type { Rec } from "../api";
import { useSession } from "../session";
import { Pending, Time, useSend } from "../ui";

const EMOJI: Record<string, string> = {
  red_circle: "🔴", robot_face: "🤖", white_check_mark: "✅", thumbsup: "👍", gear: "⚙️", warning: "⚠️",
  rotating_light: "🚨", checkered_flag: "🏁", raised_hand: "✋",
};

/** Slack mrkdwn subset: *bold*, `code`, _italic_, :emoji:, &lt; entities, newlines. */
function Mrkdwn({ text }: { text: string }) {
  const unescape = (s: string) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  const parts: ReactNode[] = [];
  text.split("\n").forEach((line, li) => {
    if (li) parts.push(<br key={`br${li}`} />);
    line.split(/(\*[^*]+\*|`[^`]+`|_[^_]+_|:[a-z_]+:)/g).forEach((tok, i) => {
      const k = `${li}-${i}`;
      if (/^\*[^*]+\*$/.test(tok)) parts.push(<strong key={k}>{unescape(tok.slice(1, -1))}</strong>);
      else if (/^`[^`]+`$/.test(tok)) parts.push(<code key={k}>{unescape(tok.slice(1, -1))}</code>);
      else if (/^_[^_]+_$/.test(tok)) parts.push(<em key={k}>{unescape(tok.slice(1, -1))}</em>);
      else if (/^:[a-z_]+:$/.test(tok)) parts.push(<span key={k}>{EMOJI[tok.slice(1, -1)] ?? tok}</span>);
      else if (tok) parts.push(<span key={k}>{unescape(tok)}</span>);
    });
  });
  return <>{parts}</>;
}

function Buttons({ block }: { block: Rec }) {
  const { t } = useSession();
  const send = useSend("/integrations/slack/demo/click", ["/integrations/slack/demo/channel"]);
  const [reply, setReply] = useState<string | null>(null);
  return (
    <div className="chat-actions">
      {(block.elements ?? []).map((el: Rec) => (
        <button key={el.action_id} className={el.style === "primary" ? "primary" : el.style === "danger" ? "danger" : ""}
          disabled={send.isPending}
          onClick={() => send.mutate({ body: { action_id: el.action_id, value: el.value } },
            { onSuccess: (r) => setReply(String((r.data as Rec).text)), onError: (e) => setReply(String((e as Rec).message ?? e)) })}>
          {el.text?.text}
        </button>))}
      {reply && <p className="muted"><small>{t("Slack replied")}: {reply}</small></p>}
    </div>
  );
}

export function ChatPage() {
  const { t, identity } = useSession();
  return (
    <Pending<Rec> path="/integrations/slack/demo/channel" what={t("Chat channel")} every={5000}>
      {(ch) => (
        <section className="panel">
          <h2>{ch.channel} <small className="muted">· {ch.label}</small></h2>
          <p className="muted"><small>{t("You click as")} <code>{identity["X-Demo-User"]}</code>; {t("the click is signed like a real Slack request (v0 HMAC) and verified before the approval command runs. Role rules still apply.")}</small></p>
          {(ch.messages ?? []).length === 0 && <p className="muted">{t("No incidents yet. Run a replay or fire scripts/demo-alert.sh.")}</p>}
          <ol className="chat">
            {(ch.messages ?? []).map((m: Rec, i: number) => (
              <li key={i}>
                <div className="chat-meta"><strong>CHA-BAGAN</strong> <small className="muted"><Time iso={m.ts} /> · <a href={`#incidents/${m.incident_id}`}>{m.incident_id}</a></small></div>
                {(m.blocks ?? []).map((b: Rec, j: number) =>
                  b.type === "section" ? <div key={j}><Mrkdwn text={b.text.text} /></div>
                  : b.type === "actions" ? <Buttons key={j} block={b} />
                  : b.type === "context" ? <div key={j} className="muted"><small><Mrkdwn text={b.elements?.[0]?.text ?? ""} /></small></div>
                  : null)}
              </li>))}
          </ol>
        </section>)}
    </Pending>
  );
}
