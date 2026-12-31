import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, Check, ChevronDown, ChevronUp, ClipboardPaste, Download, Settings2, Trash2, Undo2 } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd, todayTn, PAYMENT_LABELS } from "@/lib/api";
import OrderLink from "@/pages/admin/OrderLink";
import { downloadCsv } from "@/pages/admin/orderUtils";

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

const KIND = { livre: "Livré", retour: "Retour" };

/** The parcels of a payment received. */
function SettlementParcels({ s, me, onChanged }) {
  const sum = (key) => round(s.parcels.reduce((n, p) => n + p[key], 0));
  const exportCsv = () => downloadCsv(`versement-${s.date}${s.reference ? `-${s.reference.replace(/[^\w-]+/g, "-")}` : ""}.csv`, [
    ["Versement du", s.date, s.reference], ["Reçu", s.amount], ["Attendu", s.expected], ["Écart", s.gap], ["Note", s.note], [],
    ["Commande", "Client", "Code-barres", "Date", "Type", "Montant", "Frais", "Net"],
    ...s.parcels.map((p) => [p.order_number, p.client, p.barcode, p.date, KIND[p.kind], p.amount, p.fee, round(p.amount - p.fee)]),
    ["Total", "", "", "", "", sum("amount"), sum("fee"), round(sum("amount") - sum("fee"))],
  ]);
  return (
    <div data-testid="settlement-detail">
      <div className="flex justify-between items-center gap-3 flex-wrap mb-2">
        <span className="meta">{s.parcels.filter((p) => p.kind !== "retour").length} livré(s) · {s.parcels.filter((p) => p.kind === "retour").length} retour(s){s.created_by && ` · enregistré par ${s.created_by}`}</span>
        <button type="button" className="btn btn-ghost btn-sm" onClick={exportCsv} data-testid="settlement-export"><Download size={13} /> CSV</button>
      </div>
      <div style={{ maxHeight: 420, overflow: "auto" }}>
        <table className="table">
          <thead><tr><th>Commande</th><th>Client</th><th>Code-barres</th><th>Date</th><th>Type</th><th className="text-right">Montant</th><th className="text-right">Frais</th><th className="text-right">Net</th></tr></thead>
          <tbody>
            {s.parcels.map((p) => (
              <tr key={p.id}><td><OrderLink id={p.order_id} number={p.order_number} me={me} onChanged={onChanged} /></td><td>{p.client}</td><td className="mono">{p.barcode}</td><td className="whitespace-nowrap">{fmtDate(p.date)}</td>
                <td><span className={`status ${p.kind === "retour" ? "annulee" : "livree"}`}>{KIND[p.kind]}</span></td><td className="mono text-right whitespace-nowrap">{tnd(p.amount)}</td><td className="mono text-right whitespace-nowrap">{tnd(p.fee)}</td><td className="mono text-right whitespace-nowrap">{tnd(round(p.amount - p.fee))}</td></tr>
            ))}
            <tr><td colSpan={5}><b>Total</b></td><td className="mono text-right whitespace-nowrap"><b>{tnd(sum("amount"))}</b></td><td className="mono text-right whitespace-nowrap"><b>{tnd(sum("fee"))}</b></td><td className="mono text-right whitespace-nowrap"><b>{tnd(round(sum("amount") - sum("fee")))}</b></td></tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}

const round = (n) => Math.round(n * 1000) / 1000;

/** The orders collected by hand, those of a lot together: [{ lot, orders }]. */
const byLot = (orders) => {
  const groups = [], lots = {};
  orders.forEach((o) => {
    if (o.lot && lots[o.lot]) lots[o.lot].orders.push(o);
    else { const g = { lot: o.lot, orders: [o] }; groups.push(g); if (o.lot) lots[o.lot] = g; }
  });
  return groups;
};

/** Admin > Finances > Encaissements: what the carrier owes, and what it has paid. */
export default function AdminSettlements({ me }) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [rates, setRates] = useState(false);
  const [paste, setPaste] = useState(null); // null = closed
  const [problems, setProblems] = useState([]);
  const [f, setF] = useState({ date: todayTn(), reference: "", amount: "", note: "", fees: "" }); // fees: "" = the rates of the settings
  const [handPicked, setHandPicked] = useState(new Set());
  const [h, setH] = useState({ date: todayTn(), fees: "", note: "" }); // lot of orders without carrier
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState(null);
  const [method, setMethod] = useState("especes"); // of the orders collected by hand
  const load = useCallback(() => api("get", URL).then(setData).catch((e) => toast.error(apiError(e))), [api]);
  useEffect(() => { load(); }, [load]);
  if (!data) return <div className="empty">Chargement…</div>;

  const { settings, parcels, totals, by_hand: hand, collected, settlements } = data;
  const chosen = parcels.filter((p) => picked.has(p.id));
  const autoFees = round(chosen.reduce((s, p) => s + p.fee, 0));
  const expected = round(chosen.reduce((s, p) => s + p.amount, 0) - (f.fees === "" ? autoFees : Number(f.fees)));
  const handChosen = hand.filter((o) => handPicked.has(o.order_id));
  const handTotal = round(handChosen.reduce((s, o) => s + o.amount, 0));
  const gap = Math.round((Number(f.amount) - expected) * 1000) / 1000;
  const flip = (id) => (s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; };
  const toggle = (id) => setPicked(flip(id));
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
      const s = await api("post", URL, { ...f, amount: Number(f.amount), fees: f.fees === "" ? null : Number(f.fees), shipment_ids: chosen.map((p) => p.id) });
      toast.success(`Versement enregistré${s.gap ? ` · écart de ${tnd(s.gap)}` : ""}`);
      setPicked(new Set()); setProblems([]); setF({ date: todayTn(), reference: "", amount: "", note: "", fees: "" });
      await load();
    });
  };
  const collectLot = (e) => {
    e.preventDefault();
    run(async () => {
      const lot = await api("post", "/admin/finance/collections", { order_ids: handChosen.map((o) => o.order_id), date: h.date, method, note: h.note, fees: Number(h.fees || 0) });
      toast.success(`${lot.count} commande(s) encaissée(s) · ${tnd(lot.net)} après frais`);
      setHandPicked(new Set()); setH({ date: todayTn(), fees: "", note: "" });
      await load();
    });
  };
  const undoLot = (g) => window.confirm(`Annuler l'encaissement de ce lot (${g.orders.length} commande(s)) ? Ses frais sont retirés aussi.`)
    && run(async () => { await api("delete", `/admin/finance/collections/${g.lot}`); toast.success("Encaissement du lot annulé"); await load(); });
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
                <td><OrderLink id={p.order_id} number={p.order_number} me={me} onChanged={load} /><div className="meta">{p.client}</div></td>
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
          <div className="line"><span>{chosen.length} colis coché(s) · attendu après {tnd(f.fees === "" ? autoFees : Number(f.fees))} de frais</span><b data-testid="settlement-expected">{tnd(expected)}</b></div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-x-4 mt-3">
            <div className="field"><label>Frais du lot (DT)</label><input className="input" type="number" min={0} step="0.001" placeholder={`Automatique : ${autoFees}`} value={f.fees} onChange={(e) => setF({ ...f, fees: e.target.value })} data-testid="settlement-fees" />
              <div className="meta mt-1">Total retenu par le transporteur pour ces colis. Vide : frais des réglages.</div></div>
            <div className="field"><label>Date du versement</label><input className="input" type="date" required value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></div>
            <div className="field"><label>Montant reçu (DT)</label><input className="input" type="number" step="0.001" required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} data-testid="settlement-amount" />
              <button type="button" className="meta underline mt-1" onClick={() => setF({ ...f, amount: String(expected) })} data-testid="settlement-amount-expected">Mettre le montant attendu : {tnd(expected)}</button></div>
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
            <table className="table">
              <thead><tr><th><input type="checkbox" className="order-check" checked={handChosen.length === hand.length} aria-label="Tout cocher"
                onChange={() => setHandPicked(handChosen.length === hand.length ? new Set() : new Set(hand.map((o) => o.order_id)))} data-testid="collect-lot-all" /></th>
                <th>Commande</th><th>Livrée le</th><th className="text-right">Montant</th><th></th></tr></thead>
              <tbody>
              {hand.map((o) => (
                <tr key={o.order_id}><td><input type="checkbox" className="order-check" checked={handPicked.has(o.order_id)} onChange={() => setHandPicked(flip(o.order_id))} aria-label={`Cocher ${o.order_number}`} data-testid={`collect-lot-${o.order_number}`} /></td><td><OrderLink id={o.order_id} number={o.order_number} me={me} onChanged={load} /><div className="meta">{o.client}</div></td><td className="meta">{fmtDate(o.date)}</td><td className="mono text-right">{tnd(o.amount)}</td>
                  <td className="text-right"><button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => collect(o)} data-testid={`settlement-collect-${o.order_number}`}><Check size={13} /> Encaissée</button></td></tr>
              ))}
            </tbody></table>
          </div>
          {handChosen.length > 0 && (
            <form className="od-box mb-6" onSubmit={collectLot} data-testid="collect-lot-form">
              <div className="line"><span>{handChosen.length} commande(s) cochée(s) · montant encaissé</span><b data-testid="collect-lot-total">{tnd(handTotal)}</b></div>
              <div className="line"><span>Reste après frais</span><b data-testid="collect-lot-net">{tnd(round(handTotal - Number(h.fees || 0)))}</b></div>
              <div className="grid sm:grid-cols-3 gap-x-4 mt-3">
                <div className="field"><label>Frais du lot (DT)</label><input className="input" type="number" min={0} step="0.001" placeholder="0" value={h.fees} onChange={(e) => setH({ ...h, fees: e.target.value })} data-testid="collect-lot-fees" />
                  <div className="meta mt-1">Livreur, essence… pour tout le lot. Déduits du bénéfice.</div></div>
                <div className="field"><label>Date</label><input className="input" type="date" required max={todayTn()} value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></div>
                <div className="field"><label>Note</label><input className="input" maxLength={300} value={h.note} onChange={(e) => setH({ ...h, note: e.target.value })} placeholder="Facultatif" data-testid="collect-lot-note" /></div>
              </div>
              <button className="btn btn-primary btn-sm" disabled={busy} data-testid="collect-lot-save"><Check size={14} /> Encaisser le lot</button>
            </form>
          )}
        </>
      )}

      {collected.length > 0 && (
        <>
          <h4 className="od-title">Encaissées sans transporteur <span className="meta">(les 100 dernières)</span></h4>
          <div className="panel overflow-x-auto mb-4" style={{ padding: 0, maxHeight: 360, overflowY: "auto" }} data-testid="settlement-collected">
            <table className="table"><tbody>
              {byLot(collected).map((g) => [g.lot && (
                <tr key={g.lot} data-testid={`collected-lot-${g.lot}`}><td colSpan={3}><span className="status livree">Lot de {g.orders.length}</span> <span className="meta">frais {tnd(round(g.orders.reduce((s, o) => s + o.fee, 0)))}</span></td>
                  <td className="mono text-right"><b>{tnd(round(g.orders.reduce((s, o) => s + o.amount - o.fee, 0)))}</b><div className="meta">après frais</div></td>
                  <td className="text-right"><button className="icon-btn sm" disabled={busy} onClick={() => undoLot(g)} title="Annuler l'encaissement du lot" data-testid="collected-lot-undo"><Undo2 size={14} /></button></td></tr>
              ), ...g.orders.map((o) => (
                <tr key={o.order_id}><td style={g.lot ? { paddingLeft: 32 } : undefined}><OrderLink id={o.order_id} number={o.order_number} me={me} onChanged={load} /><div className="meta">{o.client}</div></td>
                  <td className="whitespace-nowrap">{fmtDate(o.date)}<div className="meta">{o.by}</div></td>
                  <td>{PAYMENT_LABELS[o.method] || "—"}<div className="meta">{o.note}</div></td><td className="mono text-right">{tnd(o.amount)}</td>
                  <td className="text-right">{!g.lot && <button className="icon-btn sm" disabled={busy} onClick={() => uncollect(o)} title="Annuler cet encaissement"><Undo2 size={14} /></button>}</td></tr>
              ))])}
            </tbody></table>
          </div>
        </>
      )}

      <h4 className="od-title">Versements reçus</h4>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th>Date</th><th>Référence</th><th className="text-right">Colis</th><th className="text-right">Frais</th><th className="text-right">Attendu</th><th className="text-right">Reçu</th><th className="text-right">Écart</th><th></th></tr></thead>
          <tbody>
            {settlements.map((s) => [
              <tr key={s.id}>
                <td className="whitespace-nowrap">{fmtDate(s.date)}</td><td>{s.reference || "—"}<div className="meta">{s.note}</div></td>
                <td className="mono text-right">{s.count}</td>
                <td className="mono text-right">{tnd(s.fees)}</td><td className="mono text-right">{tnd(s.expected)}</td><td className="mono text-right">{tnd(s.amount)}</td>
                <td className="mono text-right">{s.gap ? <span className={`status ${s.gap < 0 ? "risk-high" : "risk-warn"}`}>{s.gap > 0 ? "+" : "−"}{tnd(Math.abs(s.gap))}</span> : "0 DT"}</td>
                <td className="text-right whitespace-nowrap"><button className="btn btn-ghost btn-sm" aria-expanded={detail?.id === s.id} onClick={() => open(s)} title="Voir les colis de ce versement" data-testid={`settlement-open-${s.id}`}>{detail?.id === s.id ? <ChevronUp size={13} /> : <ChevronDown size={13} />} Détails</button>{" "}
                  <button className="icon-btn sm" disabled={busy} onClick={() => remove(s)} title="Supprimer ce versement"><Trash2 size={14} /></button></td>
              </tr>,
              detail?.id === s.id && <tr key={`${s.id}-detail`}><td colSpan={8}><SettlementParcels s={detail} me={me} onChanged={load} /></td></tr>,
            ])}
            {!settlements.length && <tr><td colSpan={8} className="meta text-center" style={{ padding: 24 }}>Aucun versement enregistré.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
