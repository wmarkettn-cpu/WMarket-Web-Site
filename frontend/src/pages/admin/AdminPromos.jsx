import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Pencil, Plus, Trash2, X } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd, todayTn } from "@/lib/api";

const BLANK = { code: "", type: "percent", value: "", min_subtotal: "", max_discount: "", start: "", end: "", max_uses: "", per_client: 1, active: true };
const number = (v) => (v === "" || v == null ? null : Number(v));

const state = (c) => {
  const today = todayTn();
  if (!c.active) return ["prod-inactive", "Désactivé"];
  if (c.end && today > c.end) return ["prod-archived", "Expiré"];
  if (c.max_uses != null && c.uses >= c.max_uses) return ["prod-archived", "Épuisé"];
  if (c.start && today < c.start) return ["en_attente", "À venir"];
  return ["prod-active", "Actif"];
};

function PromoForm({ code, onClose, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState(() => (code ? Object.fromEntries(Object.keys(BLANK).map((k) => [k, code[k] ?? ""])) : BLANK));
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const body = { code: f.code, type: f.type, value: Number(f.value), min_subtotal: Number(f.min_subtotal) || 0, start: f.start || null, end: f.end || null,
        max_discount: f.type === "percent" ? number(f.max_discount) : null, max_uses: number(f.max_uses), per_client: number(f.per_client), active: f.active };
      await (code ? api("put", `/admin/promos/${code.id}`, body) : api("post", "/admin/promos", body));
      toast.success("Code promo enregistré");
      onSaved();
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  return (
    <div className="modal">
      <form className="modal-box" onSubmit={save} data-testid="promo-form">
        <div className="modal-head"><h3>{code ? `Modifier ${code.code}` : "Nouveau code promo"}</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Code</label><input className="input mono" required minLength={3} maxLength={24} placeholder="ETE10" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} data-testid="promo-code" /></div>
            <div className="field"><label>Type</label><select className="input" value={f.type} onChange={set("type")} data-testid="promo-type"><option value="percent">Pourcentage (%)</option><option value="amount">Montant (DT)</option></select></div>
            <div className="field"><label>Réduction ({f.type === "percent" ? "%" : "DT"})</label><input className="input" type="number" required min={0.001} max={f.type === "percent" ? 100 : undefined} step="0.001" value={f.value} onChange={set("value")} data-testid="promo-value" /></div>
            {f.type === "percent" && <div className="field"><label>Réduction maximum (DT)</label><input className="input" type="number" min={0.001} step="0.001" placeholder="sans limite" value={f.max_discount} onChange={set("max_discount")} /></div>}
            <div className="field"><label>Minimum d'achat (DT)</label><input className="input" type="number" min={0} step="0.001" placeholder="aucun" value={f.min_subtotal} onChange={set("min_subtotal")} data-testid="promo-min" /></div>
            <div className="field"><label>Utilisations au total</label><input className="input" type="number" min={1} step={1} placeholder="sans limite" value={f.max_uses} onChange={set("max_uses")} /></div>
            <div className="field"><label>Utilisations par client</label><input className="input" type="number" min={1} step={1} placeholder="sans limite" value={f.per_client} onChange={set("per_client")} /></div>
            <div className="field"><label>Début</label><input className="input" type="date" value={f.start} onChange={set("start")} /></div>
            <div className="field"><label>Fin (incluse)</label><input className="input" type="date" value={f.end} onChange={set("end")} /></div>
          </div>
          <label className="check mb-4"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> Code actif</label>
          <p className="meta mb-4">La réduction porte sur les articles, jamais sur la livraison. Elle ne se cumule pas avec une réduction fidélité.</p>
          <button className="btn btn-primary w-full" disabled={busy} data-testid="promo-save">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}

/** Admin > Codes promo (rules in backend/promos.py). */
export default function AdminPromos() {
  const api = useAuthedApi();
  const [codes, setCodes] = useState(null);
  const [form, setForm] = useState(null); // {} = new code
  const load = useCallback(() => api("get", "/admin/promos").then(setCodes).catch((e) => toast.error(apiError(e))), [api]);
  useEffect(() => { load(); }, [load]);
  const remove = async (c) => {
    if (!window.confirm(`Supprimer le code ${c.code} ? Les commandes déjà passées gardent leur réduction.`)) return;
    try { await api("delete", `/admin/promos/${c.id}`); toast.success("Code supprimé"); load(); } catch (e) { toast.error(apiError(e)); }
  };
  return (
    <div data-testid="admin-promos">
      <div className="flex justify-between items-center gap-3 flex-wrap mb-4">
        <h3 className="display" style={{ fontSize: 22 }}>Codes promo</h3>
        <button className="btn btn-primary btn-sm" onClick={() => setForm({})} data-testid="promo-new"><Plus size={14} /> Nouveau code</button>
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th>Code</th><th>Réduction</th><th>Période</th><th className="text-right">Utilisations</th><th className="text-right">Réductions données</th><th className="text-right">Ventes avec ce code</th><th></th></tr></thead>
          <tbody>
            {(codes || []).map((c) => {
              const [tone, label] = state(c);
              return (
                <tr key={c.id} data-testid={`promo-${c.code}`}>
                  <td><b className="mono">{c.code}</b><div className="mt-1"><span className={`status ${tone}`}>{label}</span></div></td>
                  <td>{c.type === "percent" ? `${c.value} %` : tnd(c.value)}
                    <div className="meta">{[c.max_discount && `maximum ${tnd(c.max_discount)}`, c.min_subtotal > 0 && `dès ${tnd(c.min_subtotal)}`].filter(Boolean).join(" · ")}</div></td>
                  <td className="meta">{c.start || c.end ? `${c.start ? `du ${fmtDate(c.start)}` : ""} ${c.end ? `jusqu'au ${fmtDate(c.end)}` : ""}` : "Toujours"}</td>
                  <td className="mono text-right">{c.uses}{c.max_uses != null && ` / ${c.max_uses}`}<div className="meta">{c.per_client != null ? `${c.per_client} par client` : ""}</div></td>
                  <td className="mono text-right">{tnd(c.discount_total)}</td>
                  <td className="mono text-right">{tnd(c.sales_total)}</td>
                  <td><div className="flex gap-2 justify-end">
                    <button className="icon-btn sm" onClick={() => setForm(c)} title={`Modifier ${c.code}`}><Pencil size={14} /></button>
                    <button className="icon-btn sm" onClick={() => remove(c)} title={`Supprimer ${c.code}`}><Trash2 size={14} /></button>
                  </div></td>
                </tr>
              );
            })}
            {codes && !codes.length && <tr><td colSpan={7} className="meta text-center" style={{ padding: 24 }}>Aucun code promo.</td></tr>}
          </tbody>
        </table>
      </div>
      {form && <PromoForm code={form.id ? form : null} onClose={() => setForm(null)} onSaved={() => { setForm(null); load(); }} />}
    </div>
  );
}
