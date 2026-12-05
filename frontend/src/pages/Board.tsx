// Task board (project management for the on-call team). Real endpoints: GET/POST /tasks, PATCH /tasks/{id}; every
// change is an event in the shared store (board:tasks), with who and when. Drag a card between columns, or use the
// status menu (keyboard and screen-reader friendly). Linked incidents get a note in their war-room channel.
import { useState, type DragEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, INCIDENTS, patchJson, type ApiError, type InboxItem, type Rec } from "../api";
import { useSession } from "../session";
import { ago, ApiState, PageHead, useSend } from "../ui";
import { Avatar, nameOf } from "./Chat";

const COLS: [string, string][] = [["todo", "To do"], ["doing", "In progress"], ["blocked", "Blocked"], ["done", "Done"]];
const PRIO_RANK: Record<string, number> = { urgent: 0, high: 1, normal: 2, low: 3 };

export function Board() {
  const { t, identity } = useSession();
  const me = identity["X-Demo-User"];
  const q = useQuery({ queryKey: ["/tasks"], queryFn: () => getJson<{ tasks: Rec[]; users: Rec[]; priorities: string[] }>("/tasks"), refetchInterval: 4000 });
  const inc = useQuery({ queryKey: [INCIDENTS], queryFn: () => getJson<{ items: InboxItem[] }>(INCIDENTS), refetchInterval: 5000 });
  const [who, setWho] = useState<"all" | "mine" | "none">("all");
  const [incident, setIncident] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const users = q.data?.data.users ?? [];
  const openIncidents = (inc.data?.data.items ?? []).filter((i) => i.status !== "RESOLVED");
  const tasks = (q.data?.data.tasks ?? []).filter((x) => (who === "mine" ? x.assignee === me : who === "none" ? !x.assignee : true)
    && (!incident || x.incident_id === incident));
  const openCount = (q.data?.data.tasks ?? []).filter((x) => x.status !== "done").length;
  return (
    <>
      <PageHead title={t("Board")} sub={`${openCount} ${t("open tasks")} · ${t("drag cards between columns, or use the status menu")}`}>
        <div className="seg" role="group" aria-label={t("Assignee filter")}>
          {([["all", t("All")], ["mine", t("Mine")], ["none", t("Unassigned")]] as const).map(([k, l]) =>
            <button key={k} aria-pressed={who === k} onClick={() => setWho(k)}>{l}</button>)}
        </div>
        <select value={incident} onChange={(e) => setIncident(e.target.value)} aria-label={t("Incident filter")}>
          <option value="">{t("All incidents")}</option>{openIncidents.map((i) => <option key={i.incident_id} value={i.incident_id}>{i.incident_id} · {i.status}</option>)}</select>
      </PageHead>
      <NewTask users={users} incidents={openIncidents} />
      <ApiState error={q.error} what={t("Tasks")} />
      <div className="board">
        {COLS.map(([status, label]) => (
          <Column key={status} status={status} label={t(label)} users={users} open={open} setOpen={setOpen}
            tasks={tasks.filter((x) => x.status === status).sort((a, b) => (PRIO_RANK[a.priority] - PRIO_RANK[b.priority]) || b.updated_at.localeCompare(a.updated_at))} />))}
      </div>
    </>
  );
}

function NewTask({ users, incidents }: { users: Rec[]; incidents: InboxItem[] }) {
  const { t } = useSession();
  const create = useSend("/tasks", ["/tasks"]);
  const [f, setF] = useState({ title: "", assignee: "", incident_id: "", priority: "normal" });
  const add = () => {
    if (f.title.trim().length < 2) return;
    create.mutate({ body: { ...f, title: f.title.trim(), assignee: f.assignee || null, incident_id: f.incident_id || null } },
      { onSuccess: () => setF({ ...f, title: "" }) });
  };
  return (
    <div className="panel new-task">
      <input className="nt-title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} onKeyDown={(e) => e.key === "Enter" && add()}
        placeholder={t("Add a task… e.g. Check ledger connection pool after rollback")} aria-label={t("Task title")} />
      <select value={f.assignee} onChange={(e) => setF({ ...f, assignee: e.target.value })} aria-label={t("Assignee")}>
        <option value="">{t("Unassigned")}</option>{users.map((u) => <option key={u.user} value={u.user}>{u.name} · {u.role}</option>)}</select>
      <select value={f.incident_id} onChange={(e) => setF({ ...f, incident_id: e.target.value })} aria-label={t("Incident")}>
        <option value="">{t("No incident")}</option>{incidents.map((i) => <option key={i.incident_id} value={i.incident_id}>{i.incident_id}</option>)}</select>
      <select value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })} aria-label={t("Priority")}>
        {["low", "normal", "high", "urgent"].map((p) => <option key={p} value={p}>{t(p)}</option>)}</select>
      <button className="primary" onClick={add} disabled={f.title.trim().length < 2 || create.isPending}>{t("Add task")}</button>
      <ApiState error={create.error} what={t("Task")} />
    </div>
  );
}

function Column({ status, label, tasks, users, open, setOpen }: { status: string; label: string; tasks: Rec[]; users: Rec[]; open: string | null; setOpen: (k: string | null) => void }) {
  const { t, identity } = useSession();
  const qc = useQueryClient();
  const [over, setOver] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const drop = async (e: DragEvent) => {
    e.preventDefault(); setOver(false); setErr(null);
    const id = e.dataTransfer.getData("text/task");
    if (!id || e.dataTransfer.getData("text/status") === status) return;
    try { await patchJson(`/tasks/${id}`, { status }, identity); } catch (x) { setErr(x as ApiError); }
    qc.invalidateQueries({ queryKey: ["/tasks"] });
  };
  return (
    <section className={`col ${over ? "over" : ""} c-${status}`} aria-label={label}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
      <header className="col-head"><span className={`cdot s-${status}`} />{label}<span className="count">{tasks.length}</span></header>
      <div className="col-body">
        {tasks.map((x) => <Card key={x.task_id} task={x} users={users} open={open === x.task_id} toggle={() => setOpen(open === x.task_id ? null : x.task_id)} />)}
        {tasks.length === 0 && <p className="col-empty muted">{status === "done" ? t("Nothing finished yet") : t("Drop a card here")}</p>}
        <ApiState error={err} what={t("Move")} />
      </div>
    </section>
  );
}

function Card({ task, users, open, toggle }: { task: Rec; users: Rec[]; open: boolean; toggle: () => void }) {
  const { t } = useSession();
  const patch = useSend(`/tasks/${task.task_id}`, ["/tasks"], "PATCH");
  const [notes, setNotes] = useState<string>(task.notes ?? "");
  return (
    <article className={`tcard p-${task.priority} ${open ? "open" : ""}`} draggable
      onDragStart={(e) => { e.dataTransfer.setData("text/task", task.task_id); e.dataTransfer.setData("text/status", task.status); e.dataTransfer.effectAllowed = "move"; }}>
      <button className="tcard-main" onClick={toggle} aria-expanded={open}>
        <span className="tcard-title">{task.title}</span>
        <span className="tcard-meta">
          {task.priority !== "normal" && <span className={`tprio p-${task.priority}`}>{task.priority}</span>}
          {task.incident_id && <span className="tinc">{task.incident_id}</span>}
          <span className="muted">{ago(task.updated_at)}</span>
          <span className="spacer" />
          {task.assignee ? <span title={task.assignee}><Avatar who={task.assignee} role={users.find((u) => u.user === task.assignee)?.role ?? ""} /></span>
            : <span className="av empty" title={t("Unassigned")}>?</span>}
        </span>
      </button>
      {open && <div className="tcard-detail">
        <div className="form-grid">
          <label>{t("Status")}<select value={task.status} onChange={(e) => patch.mutate({ body: { status: e.target.value } })}>
            {COLS.map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select></label>
          <label>{t("Assignee")}<select value={task.assignee ?? ""} onChange={(e) => patch.mutate({ body: { assignee: e.target.value || null } })}>
            <option value="">{t("Unassigned")}</option>{users.map((u) => <option key={u.user} value={u.user}>{u.name}</option>)}</select></label>
          <label>{t("Priority")}<select value={task.priority} onChange={(e) => patch.mutate({ body: { priority: e.target.value } })}>
            {["low", "normal", "high", "urgent"].map((p) => <option key={p} value={p}>{t(p)}</option>)}</select></label>
        </div>
        <label className="rationale"><span>{t("Notes")}</span>
          <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== (task.notes ?? "") && patch.mutate({ body: { notes } })} /></label>
        <div className="tcard-links">
          <code>{task.task_id}</code>
          {task.incident_id && <><a href={`#incidents/${task.incident_id}`}>{t("Incident")}</a><a href={`#chat/${task.incident_id}`}>{t("War room")}</a></>}
          <span className="muted">{t("by")} {nameOf(task.created_by)}</span>
        </div>
        <ol className="thist">{(task.history ?? []).slice(-6).reverse().map((h: Rec, i: number) => (
          <li key={i}><span className="muted">{ago(h.at)}</span> {nameOf(h.by)} {h.change === "created" ? t("created it") : Object.entries(h.change).map(([k, v]) => `${k} → ${v ?? "—"}`).join(", ")}</li>))}</ol>
        <ApiState error={patch.error} what={t("Task")} />
      </div>}
    </article>
  );
}
