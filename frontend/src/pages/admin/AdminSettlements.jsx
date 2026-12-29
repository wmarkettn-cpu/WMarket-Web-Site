import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, Check, ClipboardPaste, Settings2, Trash2, Undo2 } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd, todayTn, PAYMENT_LABELS } from "@/lib/api";

const URL = "/admin/finance/settlements";

function Rates({ settings, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ ...settings, start_date: settings.start_date || "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      onSaved(await api("put", `${URL}/settings`, { fee_delivered: Number(f.fee_delivered), fee_returned: Number(f.fee_returned), alert_days: Number(f.alert_days), start_date: f.start_date || null }));
      toast.success("Réglages enregistrés");
    } catch (err) { toast.error(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <form className="panel mb-4" onSubmit={save} data-testid="settlement-settings">
      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-x-4">
        <div className="field"><label>Frais par colis livré (DT)</label><input className="input" type="number" min={0} step="0.001" required value={f.fee_delivered} onChange={set("fee_delivered")} data-testid="settlement-fee-delivered" /></div>
        <div className="field"><label>Frais par retour (DT)</label><input className="input" type="number" min={0} step="0.001" required value={f.fee_returned} onChange={set("fee_returned")} data-testid="settlement-fee-returned" /></div>
        <div className="field"><label>Alerte après (jours)</label><input className="input" type="number" min={1} max={90} step={1} required value={f.alert_days} onChange={set("alert_days")} /></div>
        <div className="field"><label>Début du suivi</label><input className="input" type="date" value={f.start_date} onChange={set("start_date")} data-testid="settlement-start" /></div>
      </div>
      <p className="meta mb-3">Les livraisons d'avant le début du suivi sont considérées comme déjà payées. Les versements déjà enregistrés gardent leurs frais.</p>
      <button className="btn btn-primary btn-sm" disabled={busy} data-testid="settlement-settings-save">Enregistrer</button>
    </form>
  );
}

/** Admin > Finances > Encaissements: what the carrier owes, and what it has paid. */
export default function AdminSettlements() {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [rates, setRates] = useState(false);
  const [paste, setPaste] = useState(null); // null = closed
  const [problems, setProblems] = useState([]);
  const [f, setF] = useState({ date: todayTn(), reference: "", amount: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState(null);
  const [method, setMethod] = useState("especes"); // of the orders collected by hand
  const load = useCallback(() => api("get", URL).then(setData).catch((e) => toast.error(apiError(e))), [api]);
  useEffect(() => { load(); }, [load]);
  if (!data) return <div className="empty">Chargement…</div>;

  const { settings, parcels, totals, by_hand: hand, collected, settlements } = data;
  const chosen = parcels.filter((p) => picked.has(p.id));
  const expected = chosen.reduce((s, p) => s + p.amount - p.fee, 0);
  const gap = Math.round((Number(f.amount) - expected) * 1000) / 1000;
  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const run = async (fn) => { setBusy(true); try { await fn(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); } };

  const findCodes = () => run(async () => {
    const r = await api("post", `${URL}/barcodes`, { text: paste });
    // A parcel older than the start date is not in the list: it is added, since the statement names it
    setData((d) => ({ ...d, parcels: [...d.parcels, ...r.parcels.filter((p) => !d.parcels.some((x) => x.id === p.id))] }));
    setPicked((s) => new Set([...s, ...r.parcels.map((p) => p.id)]));
    setProblems(r.problems);
    toast.success(`${r.parcels.length} colis coché(s)`);
    setPaste(null);
  });
  const save = (e) => {
    e.preventDefault();
    run(async () => {
      const s = await api("post", URL, { ...f, amount: Number(f.amount), shipment_ids: chosen.map((p) => p.id) });
      toast.success(`Versement enregistré${s.gap ? ` · écart de ${tnd(s.gap)}` : ""}`);
      setPicked(new Set()); setProblems([]); setF({ date: todayTn(), reference: "", amount: "", note: "" });
      await load();
    });
  };
  const uncollect = (o) => window.confirm(`Annuler l'encaissement de ${o.order_number} ?`)
    && run(async () => { await api("post", `/admin/finance/orders/${o.order_id}/collected`, { collected: false }); toast.success("Encaissement annulé"); await load(); });
  const collect = (o) => run(async () => { await api("post", `/admin/finance/orders/${o.order_id}/collected`, { collected: true, method }); toast.success(`${o.order_number} : encaissée`); await load(); });
  const open = (s) => (detail?.id === s.id ? setDetail(null) : run(async () => setDetail(await api("get", `${URL}/${s.id}`))));
  const remove = (s) => {
    if (!window.confirm(`Supprimer le versement du ${fmtDate(s.date)} (${tnd(s.amount)}) ? Ses ${s.count} colis redeviennent « à recevoir ».`)) return;
    run(async () => { await api("delete", `${URL}/${s.id}`); toast.success("Versement supprimé"); setDetail(null); await load(); });
  };

  return (
    <div data-testid="admin-settlements">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
        {[["À recevoir du transporteur", tnd(totals.due), "frais déduits"], ["Colis livrés non versés", totals.parcels, `${totals.returns} retour(s) à facturer`],
          [`En retard (+ ${settings.alert_days} jours)`, tnd(totals.late), `${totals.late_count} colis`], ["À encaisser en main propre", tnd(totals.by_hand), `${hand.length} commande(s)`]].map(([k, v, sub]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>
        ))}
      </div>
      {!settings.fee_delivered && <div className="od-note mb-4">Les frais du transporteur sont à 0 DT : l'attendu et les bénéfices sont trop hauts. Indique-les dans « Frais et début du suivi ».</div>}
      {totals.to_mark > 0 && <div className="od-note mb-4">{totals.to_mark} colis livré(s) selon le transporteur, mais dont la commande n'est pas « Livrée » sur le site : ils manquent dans les bénéfices.</div>}
      <div className="flex gap-2 flex-wrap mb-4">
        <button className="btn btn-ghost btn-sm" onClick={() => setPaste(paste === null ? "" : null)} data-testid="settlement-paste-open"><ClipboardPaste size={14} /> Coller des codes-barres</button>
        <button className="btn btn-ghost btn-sm" onClick={() => setRates(!rates)} data-testid="settlement-settings-open"><Settings2 size={14} /> Frais et début du suivi</button>
      </div>
      {rates && <Rates settings={settings} onSaved={(d) => { setData(d); setRates(false); }} />}
      {paste !== null && (
        <div className="panel mb-4">
          <div className="field"><label>Codes-barres du relevé (12 chiffres)</label><textarea className="input" rows={4} value={paste} onChange={(e) => setPaste(e.target.value)} data-testid="settlement-paste" /></div>
          <button className="btn btn-primary btn-sm" disabled={busy || !paste.trim()} onClick={findCodes} data-testid="settlement-paste-apply">Cocher ces colis</button>
        </div>
      )}
      {problems.length > 0 && <div className="od-note mb-4" data-testid="settlement-problems">{problems.length} code(s) non coché(s) :<ul>{problems.map((p) => <li key={p.barcode}><span className="mono">{p.barcode}</span> : {p.problem}</li>)}</ul></div>}

      <h4 className="od-title">Colis à recevoir</h4>
      <div className="panel overflow-x-auto mb-4" style={{ padding: 0, maxHeight: 460, overflowY: "auto" }}>
        <table className="table">
          <thead><tr><th><input type="checkbox" className="order-check" checked={parcels.length > 0 && chosen.length === parcels.length} aria-label="Tout cocher"
            onChange={() => setPicked(chosen.length === parcels.length ? new Set() : new Set(parcels.map((p) => p.id)))} data-testid="settlement-all" /></th>
            <th>Commande</th><th>Code-barres</th><th>Date</th><th className="text-right">Montant</th><th className="text-right">Frais</th></tr></thead>
          <tbody>
            {parcels.map((p) => (
              <tr key={p.id}>
                <td><input type="checkbox" className="order-check" checked={picked.has(p.id)} onChange={() => toggle(p.id)} aria-label={`Cocher ${p.order_number}`} /></td>
                <td><b className="mono">{p.order_number}</b><div className="meta">{p.client}</div></td>
                <td className="mono">{p.barcode}</td>
                <td className="whitespace-nowrap">{fmtDate(p.date)}{p.kind === "retour" && <div><span className="status annulee">Retour</span></div>}{p.late && <div><span className="status risk-warn"><AlertTriangle size={11} className="inline" /> En retard</span></div>}</td>
                <td className="mono text-right">{tnd(p.amount)}</td><td className="mono text-right">{tnd(p.fee)}</td>
              </tr>
            ))}
            {!parcels.length && <tr><td colSpan={6} className="meta text-center" style={{ padding: 24 }}>Rien à recevoir.</td></tr>}
          </tbody>
        </table>
      </div>
      {chosen.length > 0 && (
        <form className="od-box mb-6" onSubmit={save} data-testid="settlement-form">
          <div className="line"><span>{chosen.length} colis coché(s) · attendu après frais</span><b data-testid="settlement-expected">{tnd(expected)}</b></div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-x-4 mt-3">
            <div className="field"><label>Date du versement</label><input className="input" type="date" required value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></div>
            <div className="field"><label>Montant reçu (DT)</label><input className="input" type="number" step="0.001" required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} data-testid="settlement-amount" /></div>
            <div className="field"><label>Référence</label><input className="input" maxLength={120} value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></div>
            <div className="field"><label>Note</label><input className="input" maxLength={500} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></div>
          </div>
          {f.amount !== "" && <div className={`mb-3 ${gap ? "od-note" : "meta"}`} data-testid="settlement-gap">{gap ? `Écart : ${tnd(Math.abs(gap))} ${gap > 0 ? "de trop" : "manquants"}` : "Le compte est bon."}</div>}
          <button className="btn btn-primary btn-sm" disabled={busy} data-testid="settlement-save"><Check size={14} /> Enregistrer le versement</button>
        </form>
      )}

      {hand.length > 0 && (
        <>
          <h4 className="od-title">Livrées sans transporteur <span className="meta">(argent reçu en main propre)</span></h4>
          <label className="meta flex items-center gap-2 mb-2">Moyen de paiement
            <select className="input orders-select" value={method} onChange={(e) => setMethod(e.target.value)} data-testid="settlement-collect-method">{Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <div className="panel overflow-x-auto mb-4" style={{ padding: 0, maxHeight: 360, overflowY: "auto" }}>
            <table className="table"><tbody>
              {hand.map((o) => (
                <tr key={o.order_id}><td><b className="mono">{o.order_number}</b><div className="meta">{o.client}</div></td><td className="meta">{fmtDate(o.date)}</td><td className="mono text-right">{tnd(o.amount)}</td>
                  <td className="text-right"><button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => collect(o)} data-testid={`settlement-collect-${o.order_number}`}><Check size={13} /> Encaissée</button></td></tr>
              ))}
            </tbody></table>
          </div>
        </>
      )}

      {collected.length > 0 && (
        <>
          <h4 className="od-title">Encaissées sans transporteur <span className="meta">(les 100 dernières)</span></h4>
          <div className="panel overflow-x-auto mb-4" style={{ padding: 0, maxHeight: 360, overflowY: "auto" }} data-testid="settlement-collected">
            <table className="table"><tbody>
              {collected.map((o) => (
                <tr key={o.order_id}><td><b className="mono">{o.order_number}</b><div className="meta">{o.client}</div></td>
                  <td className="whitespace-nowrap">{fmtDate(o.date)}<div className="meta">{o.by}</div></td>
                  <td>{PAYMENT_LABELS[o.method] || "—"}<div className="meta">{o.note}</div></td><td className="mono text-right">{tnd(o.amount)}</td>
                  <td className="text-right"><button className="icon-btn sm" disabled={busy} onClick={() => uncollect(o)} title="Annuler cet encaissement"><Undo2 size={14} /></button></td></tr>
              ))}
            </tbody></table>
          </div>
        </>
      )}

      <h4 className="od-title">Versements reçus</h4>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th>Date</th><th>Référence</th><th className="text-right">Colis</th><th className="text-right">Attendu</th><th className="text-right">Reçu</th><th className="text-right">Écart</th><th></th></tr></thead>
          <tbody>
            {settlements.map((s) => [
              <tr key={s.id}>
                <td className="whitespace-nowrap">{fmtDate(s.date)}</td><td>{s.reference || "—"}<div className="meta">{s.note}</div></td>
                <td className="mono text-right"><button className="y" onClick={() => open(s)} title="Voir les colis">{s.count}</button></td>
                <td className="mono text-right">{tnd(s.expected)}</td><td className="mono text-right">{tnd(s.amount)}</td>
                <td className="mono text-right">{s.gap ? <span className={`status ${s.gap < 0 ? "risk-high" : "risk-warn"}`}>{s.gap > 0 ? "+" : "−"}{tnd(Math.abs(s.gap))}</span> : "0 DT"}</td>
                <td className="text-right"><button className="icon-btn sm" disabled={busy} onClick={() => remove(s)} title="Supprimer ce versement"><Trash2 size={14} /></button></td>
              </tr>,
              detail?.id === s.id && <tr key={`${s.id}-detail`}><td colSpan={7}>{detail.parcels.map((p) => <div className="line" key={p.id}><span>{p.order_number} · {p.client} · {p.barcode}{p.kind === "retour" ? " · retour" : ""}</span><span>{tnd(p.amount)} − {tnd(p.fee)}</span></div>)}</td></tr>,
            ])}
            {!settlements.length && <tr><td colSpan={7} className="meta text-center" style={{ padding: 24 }}>Aucun versement enregistré.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
