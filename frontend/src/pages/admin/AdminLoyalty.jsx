import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2, X, Search } from "lucide-react";
import { useAuthedApi, pts, apiError, fmtDateTime, can, LOYALTY_TX_LABELS } from "@/lib/api";

const newOpId = () => (crypto.randomUUID ? crypto.randomUUID() : `op-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);

// US-05.4: conversion tiers configured by the admin
function Tiers({ editable }) {
  const api = useAuthedApi();
  const [tiers, setTiers] = useState(null);
  const [minBalance, setMinBalance] = useState(500);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", "/admin/loyalty/settings").then((s) => { setTiers(s.tiers); setMinBalance(s.min_balance); }); }, [api]);
  if (!tiers) return null;
  const set = (k, field, value) => setTiers(tiers.map((t, j) => (j === k ? { ...t, [field]: value } : t)));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const s = await api("put", "/admin/loyalty/settings", {
        tiers: tiers.map((t) => ({ ...t, points: Number(t.points), value: Number(t.value) })), min_balance: Number(minBalance) || 0 });
      setTiers(s.tiers);
      setMinBalance(s.min_balance);
      toast.success("Paliers enregistrés");
    } catch (err) { toast.error(apiError(err, "Échec de l'enregistrement")); }
    finally { setBusy(false); }
  };
  return (
    <form className="panel" onSubmit={save} data-testid="admin-loyalty-tiers">
      <h3 className="display mb-1" style={{ fontSize: 18 }}>Paliers de conversion</h3>
      {!editable && <div className="od-note mb-3">Lecture seule : seul un super admin modifie les règles du programme.</div>}
      <fieldset disabled={!editable} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <div className="flex gap-3 items-center flex-wrap mb-3">
        <span className="meta">Points utilisables à partir de</span>
        <input className="input" type="number" min={0} step={1} required value={minBalance} onChange={(e) => setMinBalance(e.target.value)} style={{ width: 110 }} aria-label="Seuil minimum" data-testid="admin-loyalty-min-balance" />
        <span className="meta">points cumulés (solde du client)</span>
      </div>
      <p className="meta mb-4">Règle de gain : 1 DT dépensé sur les produits éligibles (hors livraison) = 1 point, crédité à la livraison · 50 points de bienvenue.</p>
      {tiers.map((t, k) => (
        <div key={t.id || k} className="flex gap-3 items-center flex-wrap mb-2" data-testid={`admin-loyalty-tier-${k}`}>
          <input className="input" type="number" min={1} required value={t.points} onChange={(e) => set(k, "points", e.target.value)} style={{ width: 110 }} aria-label="Points" />
          <span className="meta">points =</span>
          <input className="input" type="number" min={0.001} step="0.001" required value={t.value} onChange={(e) => set(k, "value", e.target.value)} style={{ width: 110 }} aria-label="Valeur en DT" />
          <span className="meta">DT de réduction</span>
          <label className="check"><input type="checkbox" checked={t.active} onChange={(e) => set(k, "active", e.target.checked)} /> Actif</label>
          <button type="button" className="icon-btn" onClick={() => setTiers(tiers.filter((_, j) => j !== k))} title="Supprimer"><Trash2 size={14} /></button>
        </div>
      ))}
      <div className="flex gap-3 mt-3">
        <button type="button" className="btn btn-ghost btn-sm" disabled={tiers.length >= 10} onClick={() => setTiers([...tiers, { points: 100, value: 5, active: true }])}><Plus size={13} /> Ajouter un palier</button>
        <button className="btn btn-primary btn-sm" disabled={busy} data-testid="admin-loyalty-tiers-save">Enregistrer</button>
      </div>
      </fieldset>
    </form>
  );
}

// US-05.6: account history and administrative correction
function AccountDrawer({ userId, editable, onClose, onChanged }) {
  const api = useAuthedApi();
  const [acc, setAcc] = useState(null);
  const [form, setForm] = useState({ points: "", reason: "", op_id: newOpId() });
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", `/admin/loyalty/accounts/${userId}`).then(setAcc).catch((e) => toast.error(apiError(e))); }, [api, userId]);
  const submit = async (e) => {
    e.preventDefault();
    const points = parseInt(form.points, 10);
    if (!points) return toast.error("Indique un nombre de points (positif ou négatif)");
    setBusy(true);
    try {
      setAcc(await api("post", `/admin/loyalty/accounts/${userId}/adjust`, { ...form, points }));
      setForm({ points: "", reason: "", op_id: newOpId() });
      toast.success("Solde corrigé");
      onChanged();
    } catch (err) { toast.error(apiError(err, "Correction refusée")); }
    finally { setBusy(false); }
  };
  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer order-drawer" data-testid="admin-loyalty-account">
        <div className="drawer-head">
          <div><h3 className="mono y">{acc?.card_number || "…"}</h3><div className="meta">{acc?.email} {acc?.name && `· ${acc.name}`}</div></div>
          <button className="icon-btn" onClick={onClose} title="Fermer"><X size={16} /></button>
        </div>
        {acc && (
          <div className="drawer-body">
            <div className="grid grid-cols-4 gap-3">
              {[["Solde", acc.balance], ["Gagnés", acc.earned_total], ["Utilisés", acc.used_total], ["À venir", acc.pending_points]].map(([k, v]) => (
                <div className="stat" key={k}><div className="k">{k}</div><div className="v">{v}</div></div>
              ))}
            </div>
            {editable && <><h4 className="od-title">Correction administrative</h4>
            <form className="od-box grid gap-2" onSubmit={submit} data-testid="admin-loyalty-adjust">
              <div className="flex gap-2 flex-wrap">
                <input className="input" type="number" step={1} required placeholder="+20 ou −20" value={form.points} onChange={(e) => setForm({ ...form, points: e.target.value })} style={{ width: 130 }} data-testid="admin-loyalty-adjust-points" />
                <input className="input flex-1" required minLength={3} maxLength={300} placeholder="Motif (obligatoire, historisé)" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} data-testid="admin-loyalty-adjust-reason" />
              </div>
              <button className="btn btn-ghost btn-sm w-fit" disabled={busy} data-testid="admin-loyalty-adjust-save">Appliquer la correction</button>
            </form></>}
            <h4 className="od-title">Historique</h4>
            <table className="table">
              <tbody>
                {acc.history.map((t) => (
                  <tr key={t.id} className={t.regularisation ? "regul" : ""}>
                    <td className="meta whitespace-nowrap">{fmtDateTime(t.at)}</td>
                    <td>{LOYALTY_TX_LABELS[t.type] || t.type}{t.order_number && <span className="mono meta"> · {t.order_number}</span>}
                      <div className="meta">{[t.reason, t.by !== "system" && t.by].filter(Boolean).join(" · ")}</div></td>
                    <td className={`mono text-right ${t.points > 0 ? "y" : ""}`}>{t.points > 0 ? "+" : ""}{t.points}</td>
                    <td className="mono meta text-right">{t.balance_after}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </aside>
    </>
  );
}

export default function AdminLoyalty({ me }) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(null);
  const load = useCallback(() => api("get", "/admin/loyalty/accounts", undefined, { params: { q: q || undefined } }).then(setData), [api, q]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

  return (
    <div className="grid gap-6" data-testid="admin-loyalty">
      {data && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[["Comptes fidélité", data.summary.accounts], ["Points en circulation", data.summary.balance],
            ["Points gagnés", data.summary.earned], ["Points utilisés", data.summary.used]].map(([k, v]) => (
            <div className="stat" key={k}><div className="k">{k}</div><div className="v">{Number(v).toLocaleString("fr-TN")}</div></div>
          ))}
        </div>
      )}
      <Tiers editable={can(me, "loyalty.settings")} />
      <div className="panel" style={{ padding: 0 }}>
        <div className="flex justify-between items-center gap-3 flex-wrap" style={{ padding: "16px 20px" }}>
          <h3 className="display" style={{ fontSize: 18 }}>Comptes clients</h3>
          <div className="search" style={{ maxWidth: 320, flex: 1 }}>
            <Search size={15} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="E-mail, nom ou n° de carte" data-testid="admin-loyalty-search" />
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="table">
            <thead><tr><th>Carte</th><th>Client</th><th className="text-right">Solde</th><th className="text-right">Gagnés</th><th className="text-right">Utilisés</th><th>Dernière opération</th></tr></thead>
            <tbody>
              {(data?.accounts || []).map((a) => (
                <tr key={a.user_id} onClick={() => setOpen(a.user_id)} style={{ cursor: "pointer" }} data-testid={`admin-loyalty-row-${a.card_number}`}>
                  <td className="mono y">{a.card_number}</td>
                  <td>{a.email || a.user_id}{a.name && <div className="meta">{a.name}</div>}</td>
                  <td className="mono text-right">{pts(a.balance)}</td>
                  <td className="mono text-right meta">{a.earned_total}</td>
                  <td className="mono text-right meta">{a.used_total}</td>
                  <td className="meta">{fmtDateTime(a.updated_at)}</td>
                </tr>
              ))}
              {data && !data.accounts.length && <tr><td colSpan={6} className="meta text-center">Aucun compte.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
      {open && <AccountDrawer userId={open} editable={can(me, "loyalty.manage")} onClose={() => setOpen(null)} onChanged={load} />}
    </div>
  );
}
