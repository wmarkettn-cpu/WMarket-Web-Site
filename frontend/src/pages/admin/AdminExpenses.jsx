import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Check, Download, FileText, History, Paperclip, Pencil, Plus, Search, Settings, Trash2, X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import PeriodPicker, { tick } from "@/pages/admin/PeriodPicker";
import { useAuthedApi, apiError, fmtDate, fmtDateTime, tnd, todayTn, EXPENSE_LABELS, EXPENSE_STATUS_LABELS, PAYMENT_LABELS } from "@/lib/api";

const URL = "/admin/finance/expenses";
const FILE_TYPES = "application/pdf,image/jpeg,image/png,image/webp,image/gif,image/avif";
const MAX_FILE = 4 * 1024 * 1024;
const FIELD_LABELS = { date: "Date", category: "Catégorie", amount: "Montant", payment_method: "Moyen de paiement", payee: "Bénéficiaire", note: "Commentaire" };
const ACTION_LABELS = { creation: "Dépense saisie", modification: "Modifiée", validee: "Validée", refusee: "Refusée", fichier_ajoute: "Justificatif ajouté", fichier_retire: "Justificatif retiré" };
const NO_FILTERS = { category: "", user: "", payment: "", status: "", q: "" };
const statusClass = { validee: "livree", en_attente: "en_attente", refusee: "annulee" };

const shown = (field, v) => {
  if (v === "" || v === null || v === undefined) return "vide";
  return { amount: tnd, date: fmtDate, category: (x) => EXPENSE_LABELS[x] || x, payment_method: (x) => PAYMENT_LABELS[x] || x }[field]?.(v) ?? v;
};
const byName = (labels, empty) => (k) => labels[k] || k || empty;

function Tip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const x = payload[0].payload;
  return <div className="chart-tip"><b>{tick(x.month)}</b><div className="line"><span>Dépenses</span><b>{tnd(x.amount)}</b></div></div>;
}

const Breakdown = ({ title, rows, name, total }) => (
  <div className="panel viz">
    <h4 className="display mb-3" style={{ fontSize: 16 }}>{title}</h4>
    {rows.map((g) => (
      <div key={g.key} className="mb-3">
        <div className="flex justify-between gap-3 text-sm"><span style={{ overflowWrap: "anywhere" }}>{name(g.key)} <span className="meta">· {g.count}</span></span><span className="mono whitespace-nowrap">{tnd(g.amount)}</span></div>
        <div style={{ height: 6, marginTop: 4, borderRadius: 4, background: "var(--ligne)" }}><div style={{ height: 6, borderRadius: 4, width: `${total ? (g.amount / total) * 100 : 0}%`, background: "var(--viz-1)" }} /></div>
      </div>
    ))}
    {!rows.length && <div className="meta">Aucune dépense.</div>}
  </div>
);

function Stats({ s }) {
  return (
    <>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
        <div className="stat"><div className="k">Total des dépenses</div><div className="v po-v" data-testid="expense-total">{tnd(s.total)}</div><div className="meta mt-1">{s.count} dépense(s) validée(s)</div></div>
        <div className="stat"><div className="k">Moyenne</div><div className="v po-v">{tnd(s.average)}</div><div className="meta mt-1">la plus élevée : {tnd(s.largest)}</div></div>
        <div className="stat"><div className="k">En attente de validation</div><div className="v po-v">{tnd(s.waiting.amount)}</div><div className="meta mt-1">{s.waiting.count} dépense(s), hors total et bénéfice</div></div>
        <div className="stat"><div className="k">Sans justificatif</div><div className="v po-v">{s.without_receipt}</div><div className="meta mt-1">sur {s.count} dépense(s)</div></div>
      </div>
      <div className="grid lg:grid-cols-3 gap-4 mb-4">
        <Breakdown title="Par catégorie" rows={s.by_category} name={byName(EXPENSE_LABELS, "Sans catégorie")} total={s.total} />
        <Breakdown title="Par utilisateur" rows={s.by_user} name={byName({}, "Inconnu")} total={s.total} />
        <Breakdown title="Par moyen de paiement" rows={s.by_payment} name={byName(PAYMENT_LABELS, "Non précisé")} total={s.total} />
      </div>
      {s.by_month.length > 1 && (
        <div className="panel mb-4">
          <h4 className="display mb-3" style={{ fontSize: 16 }}>Dépenses par mois (DT)</h4>
          <div className="viz" role="img" aria-label={`Dépenses par mois, ${tnd(s.total)} au total`}>
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={s.by_month} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--ligne)" />
                <XAxis dataKey="month" tickFormatter={tick} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "var(--ligne)" }} minTickGap={18} />
                <YAxis tickFormatter={(n) => Number(n).toLocaleString("fr-TN")} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={false} width={56} />
                <Tooltip content={<Tip />} cursor={{ fill: "var(--ligne)", fillOpacity: 0.35 }} />
                <Bar dataKey="amount" fill="var(--viz-1)" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Voir les chiffres</summary>
            <table className="table"><tbody>{s.by_month.map((m) => <tr key={m.month}><td>{tick(m.month)}</td><td className="mono text-right">{tnd(m.amount)}</td></tr>)}</tbody></table></details>
        </div>
      )}
    </>
  );
}

/** Creates or changes an expense. New receipts are sent once the expense is saved. */
function ExpenseForm({ expense, payees, onClose, onSaved }) {
  const api = useAuthedApi();
  const [saved, setSaved] = useState(expense); // set once created: a second try after a failed receipt must not create it again
  const [f, setF] = useState({ date: expense?.date || todayTn(), category: expense?.category || "publicite", amount: expense?.amount ?? "", payment_method: expense ? expense.payment_method : "especes", payee: expense?.payee || "", note: expense?.note || "" });
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const pick = (e) => {
    const list = [...e.target.files];
    e.target.value = "";
    const big = list.filter((x) => x.size > MAX_FILE);
    if (big.length) toast.error(`Trop lourd (max 4 Mo) : ${big.map((x) => x.name).join(", ")}`);
    setFiles((all) => [...all, ...list.filter((x) => x.size <= MAX_FILE)]);
  };
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    let doc;
    try {
      const body = { ...f, amount: Number(f.amount) };
      doc = await (saved ? api("put", `${URL}/${saved.id}`, body) : api("post", URL, body));
      setSaved(doc);
    } catch (err) { toast.error(apiError(err)); setBusy(false); return; }
    const failed = [];
    for (const file of files) {
      const fd = new FormData();
      fd.append("file", file);
      try { doc = await api("post", `${URL}/${doc.id}/files`, fd); } catch (err) { failed.push(file); toast.error(`${file.name} : ${apiError(err, "envoi impossible")}`); }
    }
    setSaved(doc);
    setFiles(failed);
    setBusy(false);
    if (failed.length) return;
    toast.success(doc.status === "en_attente" ? "Dépense enregistrée, en attente de validation" : "Dépense enregistrée");
    onSaved();
  };
  const removeFile = async (a) => {
    if (!window.confirm(`Retirer « ${a.name} » ?`)) return;
    try { setSaved(await api("delete", `${URL}/${saved.id}/files/${a.id}`)); } catch (err) { toast.error(apiError(err)); }
  };
  const close = () => (saved === expense ? onClose() : onSaved()); // something was saved meanwhile: refresh the list

  return (
    <div className="modal">
      <form className="modal-box" onSubmit={save} data-testid="expense-form">
        <div className="modal-head"><h3>{expense ? "Modifier la dépense" : "Nouvelle dépense"}</h3><button type="button" onClick={close} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <p className="meta mb-3">N'ajoute ici ni l'achat des produits ni les frais du transporteur : ils sont déjà comptés.</p>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Montant (DT)</label><input className="input" type="number" required min={0.001} step="0.001" value={f.amount} onChange={set("amount")} data-testid="expense-amount" /></div>
            <div className="field"><label>Date</label><input className="input" type="date" required value={f.date} onChange={set("date")} /></div>
            <div className="field"><label>Catégorie</label><select className="input" value={f.category} onChange={set("category")}>{Object.entries(EXPENSE_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
            <div className="field"><label>Moyen de paiement</label><select className="input" value={f.payment_method} onChange={set("payment_method")} data-testid="expense-payment"><option value="">Non précisé</option>{Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
          </div>
          <div className="field"><label>Bénéficiaire ou fournisseur</label><input className="input" list="expense-payees" maxLength={120} value={f.payee} onChange={set("payee")} data-testid="expense-payee" />
            <datalist id="expense-payees">{payees.map((p) => <option key={p} value={p} />)}</datalist></div>
          <div className="field"><label>Commentaire</label><textarea className="input" rows={3} maxLength={1000} value={f.note} onChange={set("note")} /></div>
          <div className="field"><label>Justificatifs (PDF ou photo, 4 Mo chacun, 10 au maximum)</label>
            {(saved?.attachments || []).map((a) => <div key={a.id} className="line"><span style={{ overflowWrap: "anywhere" }}>{a.name}</span><button type="button" className="icon-btn sm" onClick={() => removeFile(a)} title={`Retirer ${a.name}`}><Trash2 size={13} /></button></div>)}
            {files.map((x, i) => <div key={`${x.name}-${i}`} className="line"><span style={{ overflowWrap: "anywhere" }}>{x.name} <span className="meta">à envoyer</span></span><button type="button" className="icon-btn sm" onClick={() => setFiles(files.filter((_, j) => j !== i))} title={`Ne pas envoyer ${x.name}`}><X size={13} /></button></div>)}
            <label className="btn btn-ghost btn-sm cursor-pointer mt-2" style={{ alignSelf: "flex-start" }}><Paperclip size={14} /> Ajouter un fichier<input type="file" hidden multiple accept={FILE_TYPES} onChange={pick} data-testid="expense-files" /></label>
          </div>
          <button className="btn btn-primary w-full" disabled={busy} data-testid="expense-save">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}

function HistoryModal({ e, onClose }) {
  return (
    <div className="modal">
      <div className="modal-box" data-testid="expense-history">
        <div className="modal-head"><h3>Historique</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <div className="od-box mb-4">{EXPENSE_LABELS[e.category]} · <b>{tnd(e.amount)}</b> · {fmtDate(e.date)}</div>
          {[...e.history].reverse().map((h, i) => (
            <div key={i} className="mb-4">
              <b>{ACTION_LABELS[h.action] || h.action}</b> <span className="meta">par {h.by} · {fmtDateTime(h.at)}</span>
              {(h.changes || []).map((c) => <div key={c.field} className="text-sm">{FIELD_LABELS[c.field]} : <span className="meta">{shown(c.field, c.from)}</span> → {shown(c.field, c.to)}</div>)}
              {h.note && <div className="text-sm">{h.note}</div>}
            </div>
          ))}
          {!e.history.length && <div className="meta">Saisie par {e.created_by || "un utilisateur inconnu"} le {fmtDateTime(e.created_at)}, avant la mise en place de l'historique.</div>}
        </div>
      </div>
    </div>
  );
}

function ApprovalSettings({ settings, onClose, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState(settings);
  const save = async (e) => {
    e.preventDefault();
    try { await api("put", `${URL}/settings`, { approval: f.approval, approval_from: Number(f.approval_from) || 0 }); toast.success("Réglage enregistré"); onSaved(); } catch (err) { toast.error(apiError(err)); }
  };
  return (
    <form className="od-box mb-4 flex gap-3 items-center flex-wrap" onSubmit={save} data-testid="expense-settings">
      <label className="check"><input type="checkbox" checked={f.approval} onChange={(e) => setF({ ...f, approval: e.target.checked })} /> Faire valider par un super admin les dépenses à partir de</label>
      <input className="input po-input" type="number" min={0} step="0.001" disabled={!f.approval} value={f.approval_from} onChange={(e) => setF({ ...f, approval_from: e.target.value })} aria-label="Montant à partir duquel valider" /> DT
      <button className="btn btn-primary btn-sm">Enregistrer</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Fermer</button>
    </form>
  );
}

/** Admin > Finances > Dépenses. */
export default function AdminExpenses({ range, setRange }) {
  const api = useAuthedApi();
  const [f, setF] = useState(NO_FILTERS);
  const [data, setData] = useState(null);
  const [modal, setModal] = useState(null); // { kind: "form" | "history", expense }
  const [settings, setSettings] = useState(false);
  const [start, end] = range;
  const last = useRef(0);
  const params = useCallback(() => Object.fromEntries(Object.entries({ ...f, start, end }).filter(([, v]) => v)), [f, start, end]);
  const load = useCallback(async () => {
    const n = ++last.current; // only the latest answer is shown
    try { const r = await api("get", URL, undefined, { params: params() }); if (n === last.current) setData(r); } catch (e) { if (n === last.current) toast.error(apiError(e)); }
  }, [api, params]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const save = (blob, name) => {
    const a = document.createElement("a");
    a.href = window.URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => window.URL.revokeObjectURL(a.href), 60000);
  };
  const exportFile = async () => {
    try { save(await api("get", `${URL}/export`, undefined, { params: params(), responseType: "blob" }), `depenses-${todayTn()}.xlsx`); } catch { toast.error("Export impossible, réessaie"); }
  };
  const openFile = async (e, a) => {
    try { save(await api("get", `${URL}/${e.id}/files/${a.id}`, undefined, { responseType: "blob" }), a.name); } catch { toast.error("Justificatif indisponible"); }
  };
  const remove = async (e) => {
    if (!window.confirm(`Supprimer définitivement cette dépense de ${tnd(e.amount)}${e.attachments.length ? ` et ses ${e.attachments.length} justificatif(s)` : ""} ?`)) return;
    try { await api("delete", `${URL}/${e.id}`); toast.success("Dépense supprimée"); load(); } catch (err) { toast.error(apiError(err)); }
  };
  const decide = async (e, status) => {
    const note = status === "refusee" ? window.prompt("Motif du refus (facultatif)") : "";
    if (note === null) return;
    try { await api("post", `${URL}/${e.id}/decision`, { status, note: note.slice(0, 300) }); toast.success(status === "validee" ? "Dépense validée" : "Dépense refusée"); load(); } catch (err) { toast.error(apiError(err)); load(); }
  };
  const done = () => { setModal(null); setSettings(false); load(); };
  const filtered = Object.values(f).some(Boolean);

  return (
    <div data-testid="admin-expenses">
      <PeriodPicker range={range} setRange={setRange} all />
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Bénéficiaire, commentaire, justificatif…" maxLength={80} value={f.q} onChange={set("q")} data-testid="expense-search" /></div>
        <select className="input orders-select" value={f.category} onChange={set("category")} aria-label="Catégorie" data-testid="expense-filter-category"><option value="">Toutes catégories</option>{Object.entries(EXPENSE_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select className="input orders-select" value={f.user} onChange={set("user")} aria-label="Utilisateur" data-testid="expense-filter-user"><option value="">Tous les utilisateurs</option>{(data?.users || []).map((u) => <option key={u} value={u}>{u}</option>)}</select>
        <select className="input orders-select" value={f.payment} onChange={set("payment")} aria-label="Moyen de paiement"><option value="">Tous les paiements</option>{Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select className="input orders-select" value={f.status} onChange={set("status")} aria-label="État"><option value="">Tous les états</option>{Object.entries(EXPENSE_STATUS_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        {filtered && <button className="icon-btn" onClick={() => setF(NO_FILTERS)} title="Effacer les filtres"><X size={15} /></button>}
        <button className="btn btn-primary btn-sm" onClick={() => setModal({ kind: "form" })} data-testid="expense-new"><Plus size={14} /> Nouvelle dépense</button>
        <button className="btn btn-ghost btn-sm" onClick={exportFile} disabled={!data?.total} data-testid="expense-export"><Download size={14} /> Excel</button>
        {data?.can_approve && <button className="icon-btn" onClick={() => setSettings(!settings)} title="Circuit de validation" data-testid="expense-settings-button"><Settings size={15} /></button>}
      </div>
      {settings && data && <ApprovalSettings settings={data.settings} onClose={() => setSettings(false)} onSaved={done} />}
      {!data ? <div className="empty">Chargement…</div> : (
        <>
          {data.waiting > 0 && <div className="od-note mb-4">{data.waiting} dépense(s) en attente de validation, toutes périodes confondues. <button className="underline" onClick={() => { setF({ ...NO_FILTERS, status: "en_attente" }); setRange(["", ""]); }}>Les afficher</button></div>}
          <Stats s={data.stats} />
          <div className="panel overflow-x-auto" style={{ padding: 0 }}>
            <table className="table">
              <thead><tr><th>Date</th><th>Dépense</th><th>Bénéficiaire</th><th>Paiement</th><th>Saisie par</th><th>État</th><th className="text-right">Montant</th><th></th></tr></thead>
              <tbody>
                {data.items.map((e) => (
                  <tr key={e.id} data-testid={`expense-row-${e.id}`}>
                    <td className="whitespace-nowrap">{fmtDate(e.date)}</td>
                    <td>{EXPENSE_LABELS[e.category] || e.category}{e.note && <div className="meta" style={{ whiteSpace: "pre-line" }}>{e.note}</div>}
                      {e.attachments.map((a) => <button key={a.id} className="meta underline flex items-center gap-1" onClick={() => openFile(e, a)} title="Télécharger le justificatif"><FileText size={12} /> {a.name}</button>)}</td>
                    <td>{e.payee || <span className="meta">—</span>}</td>
                    <td>{PAYMENT_LABELS[e.payment_method] || <span className="meta">—</span>}</td>
                    <td className="meta">{e.created_by}<div>{fmtDateTime(e.created_at)}</div></td>
                    <td><span className={`status ${statusClass[e.status]}`}>{EXPENSE_STATUS_LABELS[e.status]}</span></td>
                    <td className="mono text-right whitespace-nowrap">{tnd(e.amount)}</td>
                    <td className="text-right whitespace-nowrap">
                      {data.can_approve && e.status === "en_attente" && <>
                        <button className="icon-btn sm mr-1" onClick={() => decide(e, "validee")} title="Valider" data-testid={`expense-approve-${e.id}`}><Check size={14} /></button>
                        <button className="icon-btn sm mr-1" onClick={() => decide(e, "refusee")} title="Refuser" data-testid={`expense-refuse-${e.id}`}><X size={14} /></button></>}
                      <button className="icon-btn sm mr-1" onClick={() => setModal({ kind: "history", expense: e })} title="Historique"><History size={14} /></button>
                      <button className="icon-btn sm mr-1" onClick={() => setModal({ kind: "form", expense: e })} title="Modifier" data-testid={`expense-edit-${e.id}`}><Pencil size={14} /></button>
                      <button className="icon-btn sm" onClick={() => remove(e)} title="Supprimer"><Trash2 size={14} /></button>
                    </td>
                  </tr>
                ))}
                {!data.items.length && <tr><td colSpan={8} className="meta text-center" style={{ padding: 24 }}>Aucune dépense ne correspond.</td></tr>}
              </tbody>
            </table>
          </div>
          {data.total > data.items.length && <div className="meta mt-3">{data.items.length} dépenses affichées sur {data.total} : réduis la période, ou exporte la liste complète.</div>}
        </>
      )}
      {modal?.kind === "form" && <ExpenseForm expense={modal.expense} payees={data?.payees || []} onClose={() => setModal(null)} onSaved={done} />}
      {modal?.kind === "history" && <HistoryModal e={modal.expense} onClose={() => setModal(null)} />}
    </div>
  );
}
