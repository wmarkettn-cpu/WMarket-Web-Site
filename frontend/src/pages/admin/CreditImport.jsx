import { useState } from "react";
import { toast } from "sonner";
import { Check, Upload } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd } from "@/lib/api";

const STATES = { nouveau: ["À importer", ""], existe: ["Déjà importé", ""], erreur: ["Non importé", "risk-high"] };

/** The shop's former Excel file of credits: checked first, saved only once confirmed. */
export default function CreditImport({ onDone }) {
  const api = useAuthedApi();
  const [file, setFile] = useState(null);
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const send = async (x, dry) => {
    const fd = new FormData();
    fd.append("file", x);
    setBusy(true);
    try { return await api("post", `/admin/credits/import?dry_run=${dry}`, fd); } catch (e) { toast.error(apiError(e, "Import impossible")); return null; } finally { setBusy(false); }
  };
  const choose = async (e) => {
    const x = e.target.files[0];
    e.target.value = "";
    if (!x) return;
    setPlan(null); setFile(x);
    setPlan(await send(x, true));
  };
  const save = async () => {
    const r = await send(file, false);
    if (r) { toast.success(`${r.imported} crédit(s) importé(s)`); onDone(); }
  };
  return (
    <>
      <p className="meta mb-3">Fichier Excel avec les feuilles « Crédits », « Avances » et « Clients ». Rien n'est enregistré avant ta confirmation, et aucun client n'est prévenu.</p>
      <label className="btn btn-ghost btn-sm cursor-pointer mb-3"><Upload size={13} /> {file ? file.name : "Choisir le fichier"}<input type="file" hidden accept=".xlsx" disabled={busy} onChange={choose} data-testid="credit-import-file" /></label>
      {busy && <div className="meta">Un instant…</div>}
      {plan && <>
        <div className="od-box mb-3" data-testid="credit-import-summary">
          <div className="line"><span>Crédits à importer</span><b>{plan.new}</b></div>
          <div className="line"><span>Montant total</span><span className="mono">{tnd(plan.amount)}</span></div>
          <div className="line"><span>Déjà payé ({plan.payments} paiement(s))</span><span className="mono">{tnd(plan.paid)}</span></div>
          <div className="line"><span>Reste à recevoir</span><b className="mono">{tnd(plan.balance)}</b></div>
          <div className="line"><span>Nouvelles fiches clients</span><span>{plan.new_clients}</span></div>
          {plan.existing > 0 && <div className="line"><span>Déjà importés, laissés tels quels</span><span>{plan.existing}</span></div>}
          {plan.errors > 0 && <div className="line"><span>Lignes en erreur, non importées</span><b>{plan.errors}</b></div>}
        </div>
        {plan.warnings.map((w) => <div key={w} className="od-note mb-2">{w}</div>)}
        <div className="overflow-auto mb-4" style={{ maxHeight: 320 }}>
          <table className="table">
            <thead><tr><th>Client</th><th>Article</th><th className="text-right">Prix</th><th className="text-right">Reste</th><th>État</th></tr></thead>
            <tbody>{plan.rows.map((r) => (
              <tr key={r.line}>
                <td>{r.client}<div className="meta mono">{r.phone || "sans téléphone"}</div>{r.joins && <div className="meta">Fiche existante : {r.joins}{r.owes > 0 && `, doit déjà ${tnd(r.owes)}`}</div>}</td>
                <td>{r.article}<div className="meta">{r.date && fmtDate(r.date)}</div></td>
                <td className="mono text-right whitespace-nowrap">{tnd(r.amount)}</td><td className="mono text-right whitespace-nowrap">{tnd(r.balance)}</td>
                <td><span className={`status ${STATES[r.state][1]}`}>{STATES[r.state][0]}</span>{r.error && <div className="meta">Ligne {r.line} : {r.error}</div>}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <button className="btn btn-primary w-full" disabled={busy || (!plan.new && !plan.new_clients)} onClick={save} data-testid="credit-import-save"><Check size={14} /> Importer {plan.new} crédit(s)</button>
      </>}
    </>
  );
}
