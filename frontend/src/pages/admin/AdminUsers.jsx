import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { X, Search, RefreshCw, Download, ChevronLeft, ChevronRight, Ban, CheckCircle2, StickyNote, ShieldCheck, Award, Plus, Minus } from "lucide-react";
import { useAuthedApi, apiError, tnd, pts, fmtDate, fmtDateTime, can, ROLE_LABELS, AUDIT_LABELS, STATUS_LABELS, LOYALTY_TX_LABELS, PRODUCT_STATUS_LABELS } from "@/lib/api";
import { viewsOf } from "@/pages/admin/views";
import ProductLink from "@/pages/admin/ProductLink";

const SORTS = [["new", "Inscription récente"], ["old", "Inscription ancienne"], ["active", "Activité récente"], ["spent", "Montant dépensé"], ["orders", "Nombre de commandes"], ["name", "Nom (A-Z)"]];
const ROLE_FILTERS = [["", "Tous"], ["member", "Clients"], ["staff", "Équipe"], ["admin", "Admins"], ["preparateur", "Préparateurs"], ["service_client", "Service client"], ["superadmin", "Super admins"]];
const PAGE_SIZES = [25, 50, 100];

const RoleBadge = ({ role }) => <span className={`status role-${role}`}>{ROLE_LABELS[role] || role}</span>;

function auditText(e) {
  const d = e.details || {};
  if (e.action === "user.role" || e.action === "user.superadmin_bootstrap") return `${ROLE_LABELS[d.from] || d.from} → ${ROLE_LABELS[d.to] || d.to}`;
  if (e.action === "user.block" || e.action === "user.unblock") return d.reason || "";
  if (e.action === "loyalty.adjust") return `${d.points > 0 ? "+" : ""}${d.points} pts · ${d.reason} · solde ${d.balance_after}`;
  if (e.action === "loyalty.account_create") return d.card_number || "";
  if (e.action === "order.delete") return [d.number, d.reason, d.forced && "forcée"].filter(Boolean).join(" · ");
  if (e.action === "user.note") return d.length ? `${d.length} caractères` : "Note effacée";
  if (e.action === "order.status") return `${d.number || ""} · ${STATUS_LABELS[d.from] || d.from} → ${STATUS_LABELS[d.to] || d.to}`;
  if (e.action === "order.create") return [d.number, d.customer, STATUS_LABELS[d.status]].filter(Boolean).join(" · ");
  if (e.action === "whatsapp.command_denied") return `${d.command} ${d.number}`;
  if (e.action === "order.items") return [d.number, ...(d.changes || []), d.reason].filter(Boolean).join(" · ");
  if (e.action.startsWith("order.")) return d.number || "";
  if (e.action === "product.status") return [d.label, PRODUCT_STATUS_LABELS[d.status] || d.status].filter(Boolean).join(" · ");
  if (e.action === "product.announce") return [d.label, `${d.sent} client(s) notifié(s)`].filter(Boolean).join(" · ");
  if (d.label) return d.label;
  if (d.fields) return `Champs : ${d.fields.join(", ")}`;
  return "";
}

const newOpId = () => (crypto.randomUUID ? crypto.randomUUID() : `op-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
const QUICK_POINTS = [50, 100, -50, -100];

// The client's loyalty account, managed from their user record: open it, correct the balance, see the history
function LoyaltySection({ userId, self, onChanged }) {
  const api = useAuthedApi();
  const [acc, setAcc] = useState(undefined); // undefined = loading, null = no account
  const [form, setForm] = useState({ points: "", reason: "", op_id: newOpId() });
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  useEffect(() => {
    api("get", `/admin/loyalty/accounts/${userId}`).then(setAcc)
      .catch((e) => (e.response?.status === 404 ? setAcc(null) : toast.error(apiError(e))));
  }, [api, userId]);
  const run = async (fn, ok) => {
    setBusy(true);
    try { setAcc(await fn()); toast.success(ok); onChanged(); return true; }
    catch (e) { toast.error(apiError(e, "Action refusée")); return false; }
    finally { setBusy(false); }
  };
  const create = () => run(() => api("post", `/admin/loyalty/accounts/${userId}`), "Compte fidélité créé");
  const adjust = async (e) => {
    e.preventDefault();
    const points = parseInt(form.points, 10);
    if (!points) return toast.error("Indique un nombre de points (positif ou négatif)");
    if (await run(() => api("post", `/admin/loyalty/accounts/${userId}/adjust`, { ...form, points }), points > 0 ? `+${points} points crédités` : `${points} points retirés`))
      setForm({ points: "", reason: "", op_id: newOpId() });
  };

  if (acc === undefined) return <div className="od-box meta">Chargement…</div>;
  if (acc === null) return (
    <div className="od-box grid gap-2" data-testid="admin-user-loyalty">
      <p className="meta">Pas encore de compte fidélité (il se crée à la première commande ou visite de l'onglet Fidélité du client).</p>
      <button className="btn btn-ghost btn-sm w-fit" disabled={busy} onClick={create} data-testid="admin-user-loyalty-create"><Award size={13} /> Ouvrir le compte (bonus de bienvenue inclus)</button>
    </div>
  );
  const history = all ? acc.history : acc.history.slice(0, 8);
  return (
    <div className="od-box grid gap-3" data-testid="admin-user-loyalty">
      <div className="flex justify-between items-center flex-wrap gap-2">
        <span className="mono y">{acc.card_number}</span>
        <span className={`status ${acc.can_redeem ? "livree" : ""}`}>{acc.can_redeem ? "Points utilisables" : `Utilisables dès ${acc.min_balance} pts`}</span>
      </div>
      <div className="grid grid-cols-4 gap-2">
        {[["Solde", acc.balance], ["Gagnés", acc.earned_total], ["Utilisés", acc.used_total], ["À venir", acc.pending_points]].map(([k, v]) => (
          <div className="stat" key={k} style={{ padding: 12 }}><div className="k">{k}</div><div className="v" style={{ fontSize: 18 }}>{v}</div></div>
        ))}
      </div>
      {self ? <p className="meta">Vous ne pouvez pas corriger vos propres points.</p> : (
        <form className="grid gap-2" onSubmit={adjust} data-testid="admin-user-loyalty-adjust">
          <div className="flex gap-2 flex-wrap items-center">
            {QUICK_POINTS.map((n) => (
              <button type="button" key={n} className={`pill pill-sm ${Number(form.points) === n ? "active" : ""}`} onClick={() => setForm({ ...form, points: String(n) })}>
                {n > 0 ? <Plus size={11} className="inline" /> : <Minus size={11} className="inline" />} {Math.abs(n)}
              </button>
            ))}
            <input className="input" type="number" step={1} required placeholder="+20 ou −20" value={form.points} onChange={(e) => setForm({ ...form, points: e.target.value })} style={{ width: 120 }} data-testid="admin-user-loyalty-points" />
          </div>
          <div className="flex gap-2 flex-wrap">
            <input className="input flex-1" required minLength={3} maxLength={300} placeholder="Motif (obligatoire, visible dans l'historique)" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} data-testid="admin-user-loyalty-reason" />
            <button className="btn btn-ghost btn-sm" disabled={busy} data-testid="admin-user-loyalty-save">Appliquer</button>
          </div>
          <p className="meta">Une correction ne peut pas rendre le solde négatif.</p>
        </form>
      )}
      {acc.history.length > 0 && (
        <table className="table">
          <tbody>
            {history.map((t) => (
              <tr key={t.id}>
                <td className="meta whitespace-nowrap">{fmtDateTime(t.at)}</td>
                <td>{LOYALTY_TX_LABELS[t.type] || t.type}{t.order_number && <span className="mono meta"> · {t.order_number}</span>}
                  <div className="meta">{[t.reason, t.by !== "system" && t.by].filter(Boolean).join(" · ")}</div></td>
                <td className={`mono text-right ${t.points > 0 ? "y" : ""}`}>{t.points > 0 ? "+" : ""}{pts(t.points)}</td>
                <td className="mono meta text-right">{t.balance_after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {acc.history.length > 8 && <button className="meta w-fit" onClick={() => setAll(!all)}>{all ? "Voir moins" : `Voir tout l'historique (${acc.history.length})`}</button>}
    </div>
  );
}

// One account: figures, recent orders, role, suspension, internal note and history
function UserDrawer({ userId, onClose, onChanged }) {
  const api = useAuthedApi();
  const [u, setU] = useState(null);
  const [role, setRole] = useState("");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const show = (d) => { setU(d); setRole(d.role); setNote(d.admin_note || ""); };
  useEffect(() => { api("get", `/users/${userId}`).then(show).catch((e) => toast.error(apiError(e))); }, [api, userId]);

  const run = async (fn, ok) => {
    setBusy(true);
    try { show(await fn()); toast.success(ok); onChanged(); return true; }
    catch (e) { toast.error(apiError(e, "Action refusée")); return false; }
    finally { setBusy(false); }
  };
  const saveRole = () => {
    if (role === u.role) return;
    const warn = role === "superadmin" ? "\n\nUn super admin gère l'équipe, la configuration du site et voit le journal d'activité." : "";
    if (!window.confirm(`Passer ${u.email || u.user_id} de « ${ROLE_LABELS[u.role]} » à « ${ROLE_LABELS[role]} » ?${warn}`)) return setRole(u.role);
    run(async () => { await api("patch", `/users/${userId}/role`, { role }); return api("get", `/users/${userId}`); }, "Rôle mis à jour");
  };
  const block = (e) => {
    e.preventDefault();
    run(() => api("patch", `/users/${userId}/block`, { blocked: true, reason }), "Compte suspendu").then((ok) => ok && setReason(""));
  };
  const unblock = () => run(() => api("patch", `/users/${userId}/block`, { blocked: false }), "Compte réactivé");
  const saveNote = () => run(() => api("patch", `/users/${userId}/note`, { note }), "Note enregistrée");
  const sync = () => run(() => api("post", `/users/${userId}/sync`), "Profil synchronisé");

  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer order-drawer" data-testid="admin-user-drawer">
        <div className="drawer-head">
          <div className="min-w-0">
            <h3 className="truncate">{u?.name || u?.email || "…"}</h3>
            <div className="meta truncate">{u?.email}{u?.phone && <> · <a href={`tel:${u.phone}`} data-testid="admin-user-phone">{u.phone}</a></>}</div>
            {u && <div className="flex gap-2 mt-2"><RoleBadge role={u.role} />{u.blocked && <span className="status user-blocked">Suspendu</span>}{u.can.self && <span className="status">Vous</span>}</div>}
          </div>
          <button className="icon-btn" onClick={onClose} title="Fermer"><X size={16} /></button>
        </div>
        {u && (
          <div className="drawer-body">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {[["Commandes", u.orders], ["Dépensé", tnd(u.spent)], ["Points", u.loyalty_balance ?? "—"], ["Annulées", u.cancelled]].map(([k, v]) => (
                <div className="stat" key={k}><div className="k">{k}</div><div className="v" style={{ fontSize: 20 }}>{v}</div></div>
              ))}
            </div>

            <h4 className="od-title">Compte</h4>
            <div className="od-box grid gap-1 text-sm">
              <div className="line"><span>Inscrit le</span><span>{fmtDate(u.created_at) || "—"}</span></div>
              <div className="line"><span>Dernière activité</span><span>{fmtDateTime(u.last_seen_at) || "—"}</span></div>
              <div className="line"><span>Dernière commande</span><span>{fmtDateTime(u.last_order_at) || "—"}</span></div>
              <div className="line"><span>Adresses · favoris · avis</span><span>{u.addresses} · {u.wishlist} · {u.reviews}</span></div>
              {u.loyalty && <div className="line"><span>Carte fidélité</span><span className="y">{u.loyalty.card_number}</span></div>}
              <div className="line"><span>Identifiant</span><span className="truncate" style={{ maxWidth: 260 }}>{u.user_id}</span></div>
              <button className="btn btn-ghost btn-sm w-fit mt-2" disabled={busy} onClick={sync} data-testid="admin-user-sync"><RefreshCw size={13} /> Synchroniser depuis Clerk</button>
            </div>

            <h4 className="od-title">Rôle et permissions</h4>
            <div className="od-box grid gap-3">
              {u.can.roles.length > 0 ? (
                <div className="flex gap-2 flex-wrap">
                  <select className="input orders-select" value={role} onChange={(e) => setRole(e.target.value)} data-testid="admin-user-role-select">
                    {u.can.roles.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
                  </select>
                  <button className="btn btn-primary btn-sm" disabled={busy || role === u.role} onClick={saveRole} data-testid="admin-user-role-save">Appliquer</button>
                </div>
              ) : (
                <p className="meta">{u.can.self ? "Vous ne pouvez pas modifier votre propre rôle." : "Seul un super admin peut modifier les rôles."}</p>
              )}
              <div className="meta">{u.permissions.length ? `${u.permissions.length} permission(s) : ${u.permissions.join(", ")}` : "Aucun accès au back-office."}</div>
            </div>

            <h4 className="od-title">Suspension</h4>
            <div className="od-box grid gap-2" data-testid="admin-user-block">
              {u.blocked ? (
                <>
                  <div className="od-note">Suspendu le {fmtDateTime(u.blocked_at)}{u.blocked_by && ` par ${u.blocked_by}`} · motif : {u.blocked_reason}</div>
                  {u.can.block && <button className="btn btn-ghost btn-sm w-fit" disabled={busy} onClick={unblock} data-testid="admin-user-unblock"><CheckCircle2 size={13} /> Réactiver le compte</button>}
                </>
              ) : u.can.block ? (
                <form className="flex gap-2 flex-wrap" onSubmit={block}>
                  <input className="input flex-1" required minLength={3} maxLength={300} placeholder="Motif de la suspension (historisé)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="admin-user-block-reason" />
                  <button className="btn btn-ghost btn-sm" disabled={busy} data-testid="admin-user-block-save"><Ban size={13} /> Suspendre</button>
                </form>
              ) : <p className="meta">Compte actif.</p>}
              <p className="meta">Un compte suspendu ne peut plus commander ni accéder à son espace client (ni au back-office).</p>
            </div>

            <h4 className="od-title">Note interne</h4>
            <div className="od-box grid gap-2">
              <textarea className="input" rows={3} maxLength={2000} value={note} disabled={!u.can.note} onChange={(e) => setNote(e.target.value)} placeholder="Visible uniquement par l'équipe" data-testid="admin-user-note" />
              <div className="flex justify-between items-center gap-2 flex-wrap">
                <span className="meta">{u.note_updated_at ? `Modifiée le ${fmtDateTime(u.note_updated_at)} par ${u.note_updated_by}` : ""}</span>
                {u.can.note && <button className="btn btn-ghost btn-sm" disabled={busy || note.trim() === (u.admin_note || "")} onClick={saveNote} data-testid="admin-user-note-save"><StickyNote size={13} /> Enregistrer</button>}
              </div>
            </div>

            <h4 className="od-title">Fidélité</h4>
            <LoyaltySection userId={userId} self={u.can.self} onChanged={() => { api("get", `/users/${userId}`).then(show).catch(() => {}); onChanged(); }} />

            <h4 className="od-title">Dernières commandes</h4>
            {u.recent_orders.length ? (
              <table className="table">
                <tbody>
                  {u.recent_orders.map((o) => (
                    <tr key={o.id}>
                      <td className="mono y">{o.number}</td>
                      <td className="meta">{fmtDate(o.created_at)}</td>
                      <td><span className={`status ${o.status}`}>{STATUS_LABELS[o.status] || o.status}</span></td>
                      <td className="meta text-right">{o.items} art.</td>
                      <td className="mono text-right">{tnd(o.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="meta">Aucune commande.</p>}

            <h4 className="od-title">Historique administratif</h4>
            {u.history.length ? (
              <table className="table">
                <tbody>
                  {u.history.map((e) => (
                    <tr key={e.id}>
                      <td className="meta whitespace-nowrap">{fmtDateTime(e.at)}</td>
                      <td>{AUDIT_LABELS[e.action] || e.action}<div className="meta">{[auditText(e), e.actor_email].filter(Boolean).join(" · ")}</div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="meta">Aucune action enregistrée.</p>}
          </div>
        )}
      </aside>
    </>
  );
}

// Super admin: every administrative action (roles, suspensions, notes, configuration)
function AuditLog() {
  const api = useAuthedApi();
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  useEffect(() => {
    api("get", "/admin/audit", undefined, { params: { action: action || undefined, page } }).then(setData).catch((e) => toast.error(apiError(e)));
  }, [api, action, page]);
  return (
    <div className="panel" style={{ padding: 0 }} data-testid="admin-audit">
      <div className="orders-toolbar" style={{ padding: "16px 20px 0" }}>
        <h3 className="display" style={{ fontSize: 18, marginRight: "auto" }}>Journal d'activité</h3>
        <select className="input orders-select" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} aria-label="Type d'action">
          <option value="">Toutes les actions</option>
          {(data?.actions || []).map((a) => <option key={a} value={a}>{AUDIT_LABELS[a] || a}</option>)}
        </select>
      </div>
      <div className="overflow-x-auto">
        <table className="table">
          <thead><tr><th>Date</th><th>Action</th><th>Par</th><th>Compte concerné</th><th>Détail</th></tr></thead>
          <tbody>
            {(data?.items || []).map((e) => (
              <tr key={e.id}>
                <td className="meta whitespace-nowrap">{fmtDateTime(e.at)}</td>
                <td>{AUDIT_LABELS[e.action] || e.action}</td>
                <td>{e.actor_email}{e.actor_role !== "system" && <div><RoleBadge role={e.actor_role} /></div>}</td>
                <td>{e.target_email || e.target_id || "—"}</td>
                <td className="meta"><ProductLink id={e.action === "product.delete" ? "" : e.details?.product_id}>{auditText(e)}</ProductLink></td>
              </tr>
            ))}
            {data && !data.items.length && <tr><td colSpan={5} className="meta text-center">Aucune action.</td></tr>}
          </tbody>
        </table>
      </div>
      {data && data.pages > 1 && (
        <div className="pager" style={{ padding: "0 20px 16px" }}>
          <span className="meta">{data.total} action(s)</span>
          <div className="flex items-center gap-2">
            <button className="icon-btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)} title="Page précédente"><ChevronLeft size={15} /></button>
            <span className="mono text-sm">{page} / {data.pages}</span>
            <button className="icon-btn sm" disabled={page >= data.pages} onClick={() => setPage(page + 1)} title="Page suivante"><ChevronRight size={15} /></button>
          </div>
        </div>
      )}
    </div>
  );
}

// What each role may do
function RolesMatrix({ roles, permissions, labels }) {
  return (
    <div className="panel overflow-x-auto" data-testid="admin-roles-matrix">
      <h3 className="display mb-1" style={{ fontSize: 18 }}>Rôles et permissions</h3>
      <p className="meta mb-4">Le préparateur et le service client ne voient ni les prix d'achat ni les bénéfices. Le super admin a toutes les permissions de l'admin, plus la gestion de l'équipe, la configuration et le journal. Les adresses de SUPERADMIN_EMAIL (par défaut ADMIN_EMAIL) deviennent super admin à leur connexion.</p>
      <table className="table perm-table">
        <thead><tr><th>Permission</th>{roles.map((r) => <th key={r}><RoleBadge role={r} /></th>)}</tr></thead>
        <tbody>
          {Object.entries(labels).map(([p, label]) => (
            <tr key={p}>
              <td>{label}<div className="meta">{p}</div></td>
              {roles.map((r) => <td key={r} className={permissions[r]?.includes(p) ? "y" : "meta"}>{permissions[r]?.includes(p) ? "✓" : "—"}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function toCsv(users) {
  const head = ["Email", "Nom", "Téléphone", "Rôle", "Statut", "Inscrit le", "Dernière activité", "Commandes", "Annulées", "Dépensé (DT)", "Dernière commande", "Points fidélité"];
  const rows = users.map((u) => [u.email, u.name, u.phone, ROLE_LABELS[u.role], u.blocked ? "Suspendu" : "Actif", u.created_at || "", u.last_seen_at || "",
    u.orders, u.cancelled, u.spent, u.last_order_at || "", u.loyalty_balance ?? ""]);
  return [head, ...rows].map((r) => r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(";")).join("\n");
}

export default function AdminUsers({ me, view, onView }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ q: "", role: "", status: "", sort: "new" });
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(25);
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);

  const params = { q: f.q || undefined, role: f.role || undefined, status: f.status || undefined, sort: f.sort };
  const load = useCallback(() => api("get", "/users", undefined, { params: { ...params, page, limit } })
    .then(setData).catch((e) => toast.error(apiError(e))), [api, f, page, limit]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const set = (k) => (e) => { setF({ ...f, [k]: e.target ? e.target.value : e }); setPage(1); };

  const exportCsv = async () => {
    try {
      const { users } = await api("get", "/users/export", undefined, { params });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["﻿" + toCsv(users)], { type: "text/csv" }));
      a.download = `utilisateurs-wmarket-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
    } catch (e) { toast.error(apiError(e, "Export impossible")); }
  };

  const s = data?.summary;
  const from = data?.total ? (data.page - 1) * data.limit + 1 : 0;

  return (
    <div className="grid gap-6" data-testid="admin-users">
      {s && (
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
          {[["Comptes", s.total], ["Clients", s.by_role.member], ["Admins", s.by_role.admin + s.by_role.superadmin], ["Employés", s.by_role.preparateur + s.by_role.service_client],
            ["Suspendus", s.blocked], ["Nouveaux (30 j)", s.new_30d]].map(([k, v]) => (
            <div className="stat" key={k}><div className="k">{k}</div><div className="v">{v}</div></div>
          ))}
        </div>
      )}
      <div className="pills">
        {viewsOf("users", me).map(([k, l]) => <button key={k} className={`pill ${view === k ? "active" : ""}`} onClick={() => onView(k)} data-testid={`admin-users-view-${k}`}>{l}</button>)}
      </div>

      {view === "roles" && data && <RolesMatrix roles={data.all_roles} permissions={data.permissions} labels={data.permission_labels} />}
      {view === "audit" && <AuditLog />}
      {view === "list" && (
        <div className="panel" style={{ padding: 0 }}>
          <div className="orders-toolbar" style={{ padding: "16px 20px 0" }}>
            <div className="search orders-search"><Search size={15} /><input placeholder="E-mail, nom, téléphone ou identifiant" value={f.q} onChange={set("q")} data-testid="admin-users-search" /></div>
            <select className="input orders-select" value={f.status} onChange={set("status")} aria-label="Statut" data-testid="admin-users-status">
              <option value="">Statut : tous</option><option value="active">Actifs</option><option value="blocked">Suspendus</option>
            </select>
            <select className="input orders-select" value={f.sort} onChange={set("sort")} aria-label="Tri" data-testid="admin-users-sort">
              {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <button className="icon-btn" onClick={load} title="Actualiser"><RefreshCw size={15} /></button>
            <button className="btn btn-ghost btn-sm" onClick={exportCsv} data-testid="admin-users-export"><Download size={13} /> CSV</button>
          </div>
          <div className="pills" style={{ padding: "4px 20px 12px" }}>
            {ROLE_FILTERS.map(([k, l]) => <button key={k} className={`pill pill-sm ${f.role === k ? "active" : ""}`} onClick={() => set("role")(k)} data-testid={`admin-users-role-${k || "all"}`}>{l}</button>)}
          </div>
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Utilisateur</th><th>Rôle</th><th>Inscrit le</th><th>Dernière activité</th><th className="text-right">Commandes</th><th className="text-right">Dépensé</th><th className="text-right">Points</th></tr></thead>
              <tbody>
                {(data?.users || []).map((u) => (
                  <tr key={u.user_id} className={`user-row ${u.blocked ? "blocked" : ""}`} onClick={() => setOpen(u.user_id)} data-testid={`admin-user-row-${u.user_id}`}>
                    <td>
                      <div className="flex items-center gap-2">{u.email || u.user_id}{u.has_note && <StickyNote size={12} className="y" title="Note interne" />}</div>
                      <div className="meta">{u.name || "—"}{u.phone && ` · ${u.phone}`}</div>
                    </td>
                    <td><div className="flex gap-1 flex-wrap"><RoleBadge role={u.role} />{u.blocked && <span className="status user-blocked">Suspendu</span>}{u.can.self && <ShieldCheck size={14} className="y" title="Vous" />}</div></td>
                    <td className="meta">{fmtDate(u.created_at) || "—"}</td>
                    <td className="meta">{fmtDateTime(u.last_seen_at) || "—"}</td>
                    <td className="mono text-right">{u.orders}{u.cancelled > 0 && <span className="meta"> ({u.cancelled} ann.)</span>}</td>
                    <td className="mono text-right">{tnd(u.spent)}</td>
                    <td className="mono text-right meta">{u.loyalty_balance ?? "—"}</td>
                  </tr>
                ))}
                {data && !data.users.length && <tr><td colSpan={7} className="meta text-center">Aucun utilisateur.</td></tr>}
              </tbody>
            </table>
          </div>
          {data && (
            <div className="pager" style={{ padding: "0 20px 16px" }}>
              <span className="meta">{from}–{Math.min(data.page * data.limit, data.total)} sur {data.total}</span>
              <div className="flex items-center gap-2">
                <select className="input orders-select" value={limit} onChange={(e) => { setLimit(Number(e.target.value)); setPage(1); }} aria-label="Utilisateurs par page">
                  {PAGE_SIZES.map((n) => <option key={n} value={n}>{n} / page</option>)}
                </select>
                <button className="icon-btn sm" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)} title="Page précédente"><ChevronLeft size={15} /></button>
                <span className="mono text-sm">{data.page} / {data.pages}</span>
                <button className="icon-btn sm" disabled={data.page >= data.pages} onClick={() => setPage(data.page + 1)} title="Page suivante"><ChevronRight size={15} /></button>
              </div>
            </div>
          )}
        </div>
      )}
      {open && <UserDrawer userId={open} onClose={() => setOpen(null)} onChanged={load} />}
    </div>
  );
}
