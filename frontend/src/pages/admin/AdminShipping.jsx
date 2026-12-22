import { Fragment, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { RefreshCw, Send, Ban, Truck, Printer, Search, PlugZap, Save, Download, AlertTriangle, Check, X, Link2, Phone } from "lucide-react";
import { useAuthedApi, apiError, can, tnd, fmtDateTime, addressLine, GOUVERNORATS, FD_STATES, SHIPMENT_STATUS_LABELS } from "@/lib/api";
import { StateBadge, SendBadge, ShipmentHistory } from "@/pages/admin/ShipmentPanel";

const TABS = [["ship", "À expédier"], ["shipments", "Expéditions"], ["pickups", "Enlèvements"], ["search", "Recherche First Delivery"], ["logs", "Journal"], ["config", "Configuration"]];
const SYNC_STALE_MS = 30 * 60e3;
const retryIn = (e) => Number(e?.response?.headers?.["retry-after"]) || 0;

const Pager = ({ page, pages, onPage }) => pages > 1 && (
  <div className="flex gap-2 items-center justify-center mt-4">
    <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Précédent</button>
    <span className="meta">Page {page} / {pages}</span>
    <button className="btn btn-ghost btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Suivant</button>
  </div>
);

const StateSelect = ({ value, onChange, all = "Tous les statuts FD" }) => (
  <select className="input orders-select" value={value} onChange={(e) => onChange(e.target.value)}>
    <option value="">{all}</option>
    {Object.entries(FD_STATES).map(([k, l]) => <option key={k} value={k}>{k} · {l}</option>)}
  </select>
);

// FD-04 / FD-US-033: confirmed orders not yet at the carrier, sent in batches of 100
function ToShip({ overview, reload }) {
  const api = useAuthedApi();
  const [selected, setSelected] = useState(new Set());
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState(false);
  const [wait, setWait] = useState(0);
  useEffect(() => { if (wait <= 0) return undefined; const t = setTimeout(() => setWait(wait - 1), 1000); return () => clearTimeout(t); }, [wait]);
  const rows = overview.to_ship;
  const ready = rows.filter((o) => !o.problems.length);
  const chosen = rows.filter((o) => selected.has(o.id) && !o.problems.length);
  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const link = async (o) => {
    const barcode = (window.prompt(`Code-barres First Delivery du colis de ${o.number} (12 chiffres) :`, "") || "").replace(/\D/g, "");
    if (!barcode) return;
    try { const s = await api("post", "/admin/shipments/link", { order_id: o.id, barcode }); toast.success(`${o.number} : ${s.barcode} associé · ${s.state_label}`); reload(); }
    catch (e) { toast.error(apiError(e, "Association impossible")); }
  };

  const send = async () => {
    if (!chosen.length) return;
    if (chosen.length > overview.max_batch) return toast.error(`${overview.max_batch} commandes maximum par lot`);
    setBusy(true);
    try {
      const r = await api("post", "/admin/shipments/bulk-create", { order_ids: chosen.map((o) => o.id) });
      setResults(r);
      setSelected(new Set());
      toast.success(`${r.ok} expédition(s) créée(s)${r.failed ? ` · ${r.failed} en échec` : ""}`);
      setWait(10);
      reload();
    } catch (e) {
      if (retryIn(e)) setWait(retryIn(e));
      toast.error(apiError(e, "Création en masse impossible"));
    } finally { setBusy(false); }
  };

  return (
    <div data-testid="fd-to-ship">
      <div className="orders-bar">
        <label className="check">
          <input type="checkbox" checked={ready.length > 0 && chosen.length === Math.min(ready.length, overview.max_batch)}
            onChange={() => setSelected(chosen.length ? new Set() : new Set(ready.slice(0, overview.max_batch).map((o) => o.id)))} />
          {chosen.length ? `${chosen.length} sélectionnée(s)` : `${rows.length} commande(s) confirmée(s) à expédier · ${ready.length} prête(s)`}
        </label>
        <button className="btn btn-primary btn-sm" disabled={busy || !chosen.length || wait > 0} onClick={send} data-testid="fd-bulk-create">
          <Send size={13} /> {wait > 0 ? `Patiente ${wait} s (limite First Delivery)` : `Créer ${chosen.length || ""} expédition(s)`}
        </button>
      </div>
      {results && (
        <div className="panel mb-3" data-testid="fd-bulk-results">
          <div className="flex justify-between items-center"><b>Résultat du lot : {results.ok} succès · {results.failed} échec(s)</b>
            <div className="flex gap-2">{results.link && <a className="btn btn-ghost btn-sm" href={results.link} target="_blank" rel="noreferrer"><Printer size={13} /> Étiquettes du lot</a>}
              <button className="icon-btn sm" onClick={() => setResults(null)}><X size={14} /></button></div>
          </div>
          <ul className="timeline mt-2">
            {results.results.map((r) => (
              <li key={r.order_id}>{r.ok ? <Check size={13} className="inline ok" /> : <X size={13} className="inline ko" />} <span className="mono">{r.number || r.order_id}</span>{" "}
                <span className="meta">{r.ok ? `${r.already ? "déjà expédiée · " : ""}${r.barcode}` : r.error}</span></li>
            ))}
          </ul>
        </div>
      )}
      {rows.length === 0 && <div className="empty">Aucune commande confirmée en attente d'expédition.</div>}
      <div className="grid gap-2">
        {rows.map((o) => (
          <div key={o.id} className={`panel order-row ${selected.has(o.id) ? "selected" : ""}`} onClick={() => !o.problems.length && toggle(o.id)}>
            <input type="checkbox" className="order-check" disabled={!!o.problems.length} checked={selected.has(o.id)} onClick={(e) => e.stopPropagation()} onChange={() => toggle(o.id)} aria-label={`Sélectionner ${o.number}`} />
            <div className="order-main">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="mono y" style={{ fontWeight: 700 }}>{o.number}</span>
                {o.shipment && <SendBadge s={o.shipment} />}
                <span className="meta">{fmtDateTime(o.created_at)}</span>
              </div>
              <div className="text-sm mt-1"><b>{o.customer.full_name}</b> · <span className="mono">{o.customer.phone}</span> · <span className="meta">{o.locality ? `${o.locality.locality}, ${o.locality.gouvernorat}` : addressLine(o.customer)}</span></div>
              {o.problems.length > 0 && <div className="meta mt-1" style={{ color: "#ff7b7b" }}><AlertTriangle size={12} className="inline" /> {o.problems.join(" · ")} <span className="meta">— corrige depuis la fiche commande</span></div>}
            </div>
            <div className="order-side" onClick={(e) => e.stopPropagation()}>
              <div className="display y" style={{ fontSize: 20 }}>{tnd(o.total)}</div><div className="meta">{o.units} article(s)</div>
              <button className="btn btn-ghost btn-sm mt-1" onClick={() => link(o)} title="Le colis existe déjà chez First Delivery" data-testid={`fd-link-${o.number}`}><Link2 size={13} /> Associer un code-barres</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// FD-05 / FD-06 / FD-07 / FD-08: shipments known to WMARKET
function Shipments({ overview, reload }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ status: "", state: "", q: "", date_from: "", date_to: "", pickup: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState(new Set());
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => { setF({ ...f, [k]: typeof v === "string" ? v : v.target.value }); setPage(1); };

  const load = useCallback(() => {
    const params = Object.fromEntries(Object.entries({ ...f, page }).filter(([, v]) => v !== ""));
    return api("get", "/admin/shipments", null, { params }).then(setData).catch((e) => toast.error(apiError(e)));
  }, [api, f, page]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setSelected(new Set()); }, [f, page]);

  const items = data?.items || [];
  const chosen = items.filter((s) => selected.has(s.id));
  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const run = async (fn) => { setBusy(true); try { await fn(); } catch (e) { toast.error(apiError(e, "Opération impossible")); } finally { setBusy(false); load(); reload(); } };

  const sync = () => run(async () => {
    const r = await api("post", "/admin/shipments/sync");
    toast.success(`${r.open} expédition(s) suivie(s) · ${r.changed} statut(s) mis à jour${r.complete ? "" : " · synchronisation partielle, relance-la"}`);
  });
  const cancel = () => {
    const reason = window.prompt(`Annuler ${chosen.length} expédition(s) chez First Delivery ? Seules celles « En attente » le seront ; les commandes WMARKET ne changent pas.\nMotif (facultatif) :`, "");
    if (reason === null) return;
    run(async () => {
      const r = await api("post", "/admin/shipments/cancel", { shipment_ids: chosen.map((s) => s.id), reason });
      r.results.filter((x) => !x.ok).forEach((x) => toast.error(`${x.number} : ${x.error}`));
      toast.success(`${r.ok} expédition(s) annulée(s)`);
    });
  };
  const pickup = () => {
    if (!window.confirm(`Créer une demande d'enlèvement pour ${chosen.length} colis ?`)) return;
    run(async () => {
      const p = await api("post", "/admin/pickups", { shipment_ids: chosen.map((s) => s.id) });
      toast.success(`Enlèvement ${p.pickup_id} créé (${p.count} colis)`);
      if (p.link) window.open(p.link, "_blank", "noopener");
    });
  };
  const refreshOne = (s) => run(async () => { const u = await api("post", `/admin/shipments/${s.id}/refresh`); toast.success(`${u.order_number} : ${u.state_label}`); });
  const openDetail = async (s) => {
    if (open?.id === s.id) return setOpen(null);
    try { setOpen(await api("get", `/admin/shipments/${s.id}`)); } catch (e) { toast.error(apiError(e)); }
  };
  const exportCsv = () => {
    const head = ["Commande", "Client", "Téléphone", "Ville", "Code-barres", "Envoi", "Statut FD", "Synchronisé", "Créée", "Enlèvement"];
    const rows = items.map((s) => [s.order_number, s.customer?.name || "", s.customer?.phone || "", s.customer?.city || "", s.barcode || "", SHIPMENT_STATUS_LABELS[s.status], s.state_label || "", s.synced_at || "", s.created_at, s.pickup_id || ""]);
    const csv = [head, ...rows].map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(";")).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv" }));
    a.download = "expeditions-first-delivery.csv";
    a.click();
  };

  return (
    <div data-testid="fd-shipments">
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Code-barres, n° de commande, client ou téléphone" value={f.q} onChange={set("q")} data-testid="fd-shipments-search" /></div>
        <StateSelect value={f.state} onChange={set("state")} />
        <select className="input orders-select" value={f.pickup} onChange={set("pickup")}><option value="">Enlèvement : tous</option><option value="none">Sans enlèvement</option><option value="any">Avec enlèvement</option></select>
        <input type="date" className="input orders-select" value={f.date_from} onChange={set("date_from")} title="Créées du" aria-label="Du" />
        <input type="date" className="input orders-select" value={f.date_to} onChange={set("date_to")} title="Au" aria-label="Au" />
        <button className="icon-btn" onClick={() => load()} title="Actualiser"><RefreshCw size={15} /></button>
        <button className="icon-btn" onClick={exportCsv} title="Exporter en CSV" disabled={!items.length}><Download size={15} /></button>
      </div>
      <div className="pills mb-3">
        {["", ...Object.keys(SHIPMENT_STATUS_LABELS)].map((s) => (
          <button key={s} className={`pill ${f.status === s ? "active" : ""}`} onClick={() => set("status")(s)}>
            {s ? SHIPMENT_STATUS_LABELS[s] : "Toutes"}<span className="pill-count">{s ? overview.by_status[s] : Object.values(overview.by_status).reduce((a, b) => a + b, 0)}</span>
          </button>
        ))}
      </div>
      <div className="orders-bar">
        <label className="check">
          <input type="checkbox" checked={items.length > 0 && chosen.length === items.length} onChange={() => setSelected(chosen.length ? new Set() : new Set(items.map((s) => s.id)))} />
          {chosen.length ? `${chosen.length} sélectionnée(s)` : `${data?.total ?? 0} expédition(s)`}
        </label>
        <div className="flex gap-2 flex-wrap">
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={sync} data-testid="fd-sync"><RefreshCw size={13} className={busy ? "spin" : ""} /> Synchroniser les statuts</button>
          {chosen.length > 0 && <>
            <button className="btn btn-ghost btn-sm" disabled={busy || chosen.length > 100} onClick={pickup} data-testid="fd-pickup"><Truck size={13} /> Demande d'enlèvement</button>
            <button className="btn btn-ghost btn-sm danger" disabled={busy || chosen.length > 100} onClick={cancel} data-testid="fd-cancel"><Ban size={13} /> Annuler chez First Delivery</button>
          </>}
        </div>
        <span className="meta">Dernière synchro : {fmtDateTime(overview.config.status_synced_at) || "jamais"}</span>
      </div>
      {data && items.length === 0 && <div className="empty">Aucune expédition.</div>}
      <div className="grid gap-2">
        {items.map((s) => (
          <Fragment key={s.id}>
            <div className={`panel order-row ${selected.has(s.id) ? "selected" : ""}`} onClick={() => openDetail(s)} data-testid={`fd-shipment-${s.order_number}`}>
              <input type="checkbox" className="order-check" checked={selected.has(s.id)} onClick={(e) => e.stopPropagation()} onChange={() => toggle(s.id)} aria-label={`Sélectionner ${s.order_number}`} />
              <div className="order-main">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="mono y" style={{ fontWeight: 700 }}>{s.order_number}</span>
                  <SendBadge s={s} /> <StateBadge s={s} />
                  {s.barcode && <span className="ref-chip">{s.barcode}</span>}
                  {s.pickup_id && <span className="tag-note">Enlèvement {s.pickup_id}</span>}
                </div>
                <CustomerLine c={s.customer} />
                <div className="meta mt-1">First Delivery · créée {fmtDateTime(s.created_at)} · synchro {fmtDateTime(s.synced_at) || "—"}{s.last_error && s.status !== "sent" ? ` · ${s.last_error.message}` : ""}</div>
              </div>
              <div className="order-side" onClick={(e) => e.stopPropagation()}>
                {s.barcode && s.status === "sent" && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => refreshOne(s)}><RefreshCw size={13} /> Statut</button>}
                {s.print_link && <a className="btn btn-ghost btn-sm mt-1" href={s.print_link} target="_blank" rel="noreferrer"><Printer size={13} /> Étiquette</a>}
              </div>
            </div>
            {open?.id === s.id && (
              <div className="od-box">
                <ShipmentHistory s={open} />
                {open.logs?.length > 0 && <details className="mt-2"><summary className="meta">Appels API ({open.logs.length})</summary><LogList items={open.logs} /></details>}
              </div>
            )}
          </Fragment>
        ))}
      </div>
      <Pager page={data?.page || 1} pages={data?.pages || 1} onPage={setPage} />
    </div>
  );
}

// Client of a parcel: name, phone (click to call) and place, read from the order
const telHref = (phone) => `tel:${String(phone || "").replace(/[^\d+]/g, "")}`;
function CustomerLine({ c }) {
  if (!c) return <div className="meta mt-1">Client : commande introuvable</div>;
  return (
    <div className="text-sm mt-1" data-testid="fd-customer">
      <b>{c.name || "—"}</b>
      {c.phone && <> · <a className="mono od-link" href={telHref(c.phone)} onClick={(e) => e.stopPropagation()} title="Appeler"><Phone size={12} /> {c.phone}</a></>}
      {c.city && <span className="meta"> · {c.city}</span>}
    </div>
  );
}

function Pickups() {
  const api = useAuthedApi();
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(null);
  useEffect(() => { api("get", "/admin/pickups", null, { params: { page } }).then(setData).catch((e) => toast.error(apiError(e))); }, [api, page]);
  const print = async (p) => {
    setBusy(p.pickup_id);
    try { const r = await api("post", `/admin/pickups/${encodeURIComponent(p.pickup_id)}/print`); window.open(r.link, "_blank", "noopener"); }
    catch (e) { toast.error(apiError(e, "Impression impossible")); } finally { setBusy(null); }
  };
  if (!data) return <div className="empty">Chargement…</div>;
  return (
    <div data-testid="fd-pickups">
      <p className="meta mb-3">Sélectionne les colis dans l'onglet « Expéditions » (filtre « Sans enlèvement ») pour créer une demande d'enlèvement.</p>
      {data.items.length === 0 && <div className="empty">Aucune demande d'enlèvement.</div>}
      <div className="grid gap-2">
        {data.items.map((p) => (
          <div key={p.id} className="panel order-row">
            <div className="order-main">
              <div className="flex items-center gap-2 flex-wrap"><span className="mono y" style={{ fontWeight: 700 }}>Lot {p.pickup_id}</span><span className="meta">{p.count} colis · {fmtDateTime(p.created_at)} · {p.created_by}</span></div>
              <div className="grid gap-1 mt-2">
                {p.order_numbers.map((n, k) => {
                  const c = p.customers?.[k];
                  return (
                    <div key={`${n}-${k}`} className="text-sm">
                      <span className="mono y">{n}</span>{p.barcodes?.[k] && <span className="meta"> · {p.barcodes[k]}</span>}
                      {c && <> · <b>{c.name}</b>{c.phone && <> · <a className="mono od-link" href={telHref(c.phone)}>{c.phone}</a></>}{c.city && <span className="meta"> · {c.city}</span>}</>}
                    </div>
                  );
                })}
              </div>
              {p.prints?.length > 0 && <div className="meta">Décharge imprimée {p.prints.length} fois, dernière le {fmtDateTime(p.prints.at(-1).at)}</div>}
            </div>
            <div className="order-side"><button className="btn btn-ghost btn-sm" disabled={busy === p.pickup_id} onClick={() => print(p)} data-testid={`fd-pickup-print-${p.pickup_id}`}><Printer size={13} /> Imprimer la décharge</button></div>
          </div>
        ))}
      </div>
      <Pager page={data.page} pages={data.pages} onPage={setPage} />
    </div>
  );
}

// FD-06: the carrier's own list (POST /filter), shipments known here are updated on the way
function RemoteSearch() {
  const api = useAuthedApi();
  const [f, setF] = useState({ barcode: "", date_from: "", date_to: "", state: "", limit: 20 });
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [numbers, setNumbers] = useState({});
  const link = async (i) => {
    try {
      const s = await api("post", "/admin/shipments/link", { barcode: i.barcode, order_number: numbers[i.barcode] || "" });
      toast.success(`${s.order_number} : ${s.barcode} associé`);
      setData((d) => ({ ...d, items: d.items.map((x) => (x.barcode === i.barcode ? { ...x, order_number: s.order_number, order_id: s.order_id, shipment_id: s.id } : x)) }));
    } catch (e) { toast.error(apiError(e, "Association impossible")); }
  };
  const search = async (page = 1) => {
    setBusy(true);
    try { setData(await api("post", "/admin/carriers/first-delivery/search", { ...f, state: f.state === "" ? null : Number(f.state), page })); }
    catch (e) { toast.error(apiError(e, "Recherche impossible")); } finally { setBusy(false); }
  };
  return (
    <div data-testid="fd-remote-search">
      <form className="orders-toolbar" onSubmit={(e) => { e.preventDefault(); search(1); }}>
        <div className="search orders-search"><Search size={15} /><input placeholder="Code-barres (12 chiffres)" inputMode="numeric" pattern="\d{12}" maxLength={12} value={f.barcode} onChange={(e) => setF({ ...f, barcode: e.target.value.trim() })} /></div>
        <StateSelect value={f.state} onChange={(v) => setF({ ...f, state: v })} />
        <input type="date" className="input orders-select" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} aria-label="Créées du" />
        <input type="date" className="input orders-select" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} aria-label="Au" />
        <button className="btn btn-primary btn-sm" disabled={busy}><Search size={13} /> Rechercher</button>
      </form>
      <p className="meta mb-3">Interroge directement First Delivery (2 recherches / 10 s). Les statuts des expéditions WMARKET trouvées sont mis à jour.</p>
      {data && <div className="meta mb-2">{data.total} résultat(s)</div>}
      <div className="grid gap-2">
        {(data?.items || []).map((i) => (
          <div key={i.barcode} className="panel order-row">
            <div className="order-main">
              <div className="flex items-center gap-2 flex-wrap"><span className="ref-chip">{i.barcode}</span><StateBadge s={i} />{i.order_number ? <span className="mono y">{i.order_number}</span> : <span className="meta">hors WMARKET</span>}</div>
              <div className="text-sm mt-1"><b>{i.client.name}</b> · <span className="mono">{i.client.telephone}</span> · <span className="meta">{[i.client.address, i.client.city, i.client.state].filter(Boolean).join(", ")}</span></div>
              <div className="meta">{i.product.designation} · créée {fmtDateTime(i.created_at)}{i.pickup_at ? ` · enlevée ${fmtDateTime(i.pickup_at)}` : ""}{i.delivered_at ? ` · livrée ${fmtDateTime(i.delivered_at)}` : ""}</div>
            </div>
            <div className="order-side">
              <div className="display y" style={{ fontSize: 18 }}>{tnd(i.product.price)}</div>
              {!i.order_number && (
                <form className="flex gap-1 mt-1" onSubmit={(e) => { e.preventDefault(); link(i); }}>
                  <input className="input mono" style={{ width: 110, padding: "4px 6px" }} placeholder="WM-123456" required value={numbers[i.barcode] || ""}
                    onChange={(e) => setNumbers({ ...numbers, [i.barcode]: e.target.value.toUpperCase() })} aria-label="Numéro de commande WMARKET" />
                  <button className="btn btn-ghost btn-sm" title="Associer à cette commande"><Link2 size={13} /></button>
                </form>
              )}
            </div>
          </div>
        ))}
      </div>
      {data && <Pager page={data.page} pages={data.pages} onPage={(p) => search(p)} />}
    </div>
  );
}

function LogList({ items }) {
  return (
    <ul className="timeline mt-2">
      {items.map((l) => (
        <li key={l.id}>
          <details>
            <summary><span className={`notif-chip ${l.ok ? "ok" : "ko"}`}>{l.operation} {l.http_status ?? "—"}</span> <span className="meta">{fmtDateTime(l.at)} · {l.method} {l.path} · {l.duration_ms} ms{l.error ? ` · ${l.error}` : ""}</span></summary>
            {l.request && <pre className="log-pre">{l.request}</pre>}
            {l.response && <pre className="log-pre">{l.response}</pre>}
          </details>
        </li>
      ))}
    </ul>
  );
}

// FD-09: every call to the carrier, errors first
function Logs() {
  const api = useAuthedApi();
  const [ok, setOk] = useState("false");
  const [operation, setOperation] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api("get", "/admin/carriers/first-delivery/logs", null, { params: { ok: ok || undefined, operation: operation || undefined, page } })
    .then(setData).catch((e) => toast.error(apiError(e))), [api, ok, operation, page]);
  useEffect(() => { load(); }, [load]);
  const retry = async () => {
    setBusy(true);
    try { const r = await api("post", "/admin/shipments/retry-due"); toast.success(`${r.due} relance(s) due(s) · ${r.sent} envoyée(s) · ${r.failed} en échec`); load(); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <div data-testid="fd-logs">
      <div className="orders-toolbar">
        <select className="input orders-select" value={ok} onChange={(e) => { setOk(e.target.value); setPage(1); }}><option value="false">Erreurs</option><option value="true">Succès</option><option value="">Tous les appels</option></select>
        <select className="input orders-select" value={operation} onChange={(e) => { setOperation(e.target.value); setPage(1); }}>
          <option value="">Toutes les opérations</option>
          {["create", "bulk-create", "etat", "filter", "cancel", "pickup", "print", "localities"].map((o) => <option key={o}>{o}</option>)}
        </select>
        <button className="icon-btn" onClick={() => load()} title="Actualiser"><RefreshCw size={15} /></button>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={retry}><Send size={13} /> Relancer les envois en échec dus</button>
      </div>
      <p className="meta">Journal conservé {90} jours. Le token n'est jamais enregistré.</p>
      {data && data.items.length === 0 && <div className="empty">Aucun appel.</div>}
      {data && <LogList items={data.items} />}
      <Pager page={data?.page || 1} pages={data?.pages || 1} onPage={setPage} />
    </div>
  );
}

// FD-01 / FD-02: token, URL, activation, connection test, localities
function Config({ overview, reload }) {
  const api = useAuthedApi();
  const c = overview.config;
  const [form, setForm] = useState({ api_url: c.api_url, fragile_default: !!c.fragile_default, open_parcel_default: !!c.open_parcel_default, auto_sync: c.auto_sync !== false });
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [gov, setGov] = useState("");
  const [locs, setLocs] = useState(null);
  const run = async (fn) => { setBusy(true); try { await fn(); } catch (e) { toast.error(apiError(e, "Opération impossible")); } finally { setBusy(false); reload(); } };
  const save = (extra = {}) => run(async () => { await api("put", "/admin/carriers/first-delivery/config", { ...form, ...(token ? { token } : {}), ...extra }); setToken(""); toast.success("Configuration enregistrée"); });
  const test = () => run(async () => { const r = await api("post", "/admin/carriers/first-delivery/test"); r.ok ? toast.success(r.message) : toast.error(r.message); });
  const syncLocs = () => run(async () => { const r = await api("post", "/admin/carriers/first-delivery/localities/sync"); toast.success(`${r.count} localités synchronisées · ${r.added} nouvelle(s) · ${r.removed} retirée(s)`); });
  useEffect(() => { if (gov) api("get", "/admin/carriers/first-delivery/localities", null, { params: { gouvernorat: gov, inactive: true } }).then(setLocs).catch(() => setLocs(null)); }, [api, gov, c.localities_synced_at]);

  return (
    <div className="grid lg:grid-cols-2 gap-6" data-testid="fd-config">
      <div className="panel">
        <h3 className="display mb-3" style={{ fontSize: 20 }}>Transporteur First Delivery</h3>
        <label className="check mb-3">
          <input type="checkbox" checked={!!c.enabled} disabled={busy || (!c.token_set && !token)} onChange={(e) => save({ enabled: e.target.checked })} data-testid="fd-enabled" />
          <b>{c.enabled ? "Activé" : "Désactivé"}</b> <span className="meta">— désactivé, aucun appel n'est fait au transporteur</span>
        </label>
        <div className="field"><label>Token (Bearer)</label>
          <input className="input mono" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)}
            placeholder={c.token_set ? `Configuré (${c.token_source === "env" ? "variable FIRST_DELIVERY_TOKEN" : "chiffré en base"}) ${c.token_hint}` : "Colle le token fourni par First Delivery"}
            disabled={c.token_source === "env"} data-testid="fd-token" />
          <div className="meta mt-1">
            {c.token_source === "env" ? "Défini côté serveur : modifie la variable d'environnement FIRST_DELIVERY_TOKEN."
              : c.encryption_available ? "Stocké chiffré côté serveur, jamais renvoyé au navigateur."
              : "SECRETS_ENCRYPTION_KEY manquante côté serveur : le token ne peut pas être enregistré ici (utilise FIRST_DELIVERY_TOKEN)."}
            {c.token_unreadable && <div style={{ color: "#ff7b7b" }}>Le token enregistré ne peut plus être déchiffré (clé changée) : saisis-le à nouveau.</div>}
          </div>
          {c.token_source === "db" && <button type="button" className="btn btn-ghost btn-sm mt-2 danger" disabled={busy} onClick={() => window.confirm("Supprimer le token enregistré ? First Delivery sera désactivé.") && save({ token: "", enabled: false })}>Supprimer le token</button>}
        </div>
        <div className="field"><label>URL de l'API</label><input className="input mono" value={form.api_url} onChange={(e) => setForm({ ...form, api_url: e.target.value })} /></div>
        <label className="check"><input type="checkbox" checked={form.fragile_default} onChange={(e) => setForm({ ...form, fragile_default: e.target.checked })} /> Colis fragiles par défaut</label>
        <label className="check"><input type="checkbox" checked={form.open_parcel_default} onChange={(e) => setForm({ ...form, open_parcel_default: e.target.checked })} /> Ouverture du colis autorisée par défaut</label>
        <label className="check mb-3"><input type="checkbox" checked={form.auto_sync} onChange={(e) => setForm({ ...form, auto_sync: e.target.checked })} /> Synchroniser automatiquement les statuts</label>
        <div className="flex gap-2 flex-wrap">
          <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => save()} data-testid="fd-save"><Save size={13} /> Enregistrer</button>
          <button className="btn btn-ghost btn-sm" disabled={busy || !c.token_set} onClick={test} data-testid="fd-test"><PlugZap size={13} /> Tester la connexion</button>
        </div>
        {c.last_test && <div className="meta mt-2"><span className={`notif-chip ${c.last_test.ok ? "ok" : "ko"}`}>{c.last_test.ok ? "OK" : "Échec"}</span> {fmtDateTime(c.last_test.at)} · {c.last_test.message}</div>}
        <div className="meta mt-3">
          Tâche planifiée (statuts, relances, localités) : {c.cron_configured ? "CRON_SECRET configuré" : "CRON_SECRET absent : la synchronisation automatique ne tourne qu'à l'ouverture de cette page"}.
          {c.updated_at && <> Modifié le {fmtDateTime(c.updated_at)} par {c.updated_by}.</>}
        </div>
      </div>
      <div className="panel">
        <h3 className="display mb-3" style={{ fontSize: 20 }}>Localités</h3>
        <div className="meta mb-3">{c.localities_count ? `${c.localities_count} localités · synchronisées le ${fmtDateTime(c.localities_synced_at)}` : "Jamais synchronisées : les clients ne peuvent pas encore choisir leur localité."}</div>
        <button className="btn btn-ghost btn-sm mb-3" disabled={busy || !c.token_set} onClick={syncLocs} data-testid="fd-sync-localities"><RefreshCw size={13} /> Synchroniser depuis First Delivery</button>
        <select className="input" value={gov} onChange={(e) => setGov(e.target.value)}>
          <option value="">Consulter un gouvernorat…</option>
          {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
        </select>
        {locs && (
          <div className="mt-3" style={{ maxHeight: 360, overflow: "auto" }}>
            <div className="meta mb-1">{locs.count} localité(s)</div>
            {locs.items.map((l) => <div key={l.locality_id} className="line"><span>{l.locality} <span className="meta">· {l.delegation}</span></span><span className="mono meta">#{l.locality_id}{!l.active && " · retirée"}</span></div>)}
          </div>
        )}
      </div>
    </div>
  );
}

export default function AdminShipping({ me }) {
  const api = useAuthedApi();
  const [tab, setTab] = useState("ship");
  const [overview, setOverview] = useState(null);
  const reload = useCallback(() => api("get", "/admin/carriers/first-delivery/overview").then(setOverview).catch((e) => toast.error(apiError(e))), [api]);
  useEffect(() => { reload(); }, [reload]);

  // FD-US-016: statuses are refreshed when this page opens if the last sync is old (in addition to the cron)
  const c = overview?.config;
  useEffect(() => {
    if (!c?.enabled || c.auto_sync === false) return;
    if (c.status_synced_at && Date.now() - new Date(c.status_synced_at).getTime() < SYNC_STALE_MS) return;
    api("post", "/admin/shipments/sync").then(reload).catch(() => {});
  }, [c?.enabled, c?.auto_sync, c?.status_synced_at]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!overview) return <div className="empty">Chargement…</div>;
  const issues = overview.by_status.failed + overview.by_status.unknown;
  return (
    <div data-testid="admin-shipping">
      {!c.enabled && (
        <div className="od-note mb-4"><AlertTriangle size={13} className="inline" /> First Delivery est désactivé{c.token_set ? "" : " (token non configuré)"} : {can(me, "carrier.config") ? "configure-le dans l'onglet « Configuration »." : "demande à un super admin de le configurer."}</div>
      )}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-4">
        {[["À expédier", overview.to_ship.length], ["En attente FD", overview.by_state["0"] || 0], ["Envoyées", overview.by_status.sent], ["Échecs / incertaines", issues], ["Erreurs API 24 h", overview.errors_24h]].map(([k, v]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v">{v}</div></div>
        ))}
      </div>
      <div className="pills mb-4">
        {TABS.filter(([k]) => k !== "config" || can(me, "carrier.config")).map(([k, l]) => <button key={k} className={`pill ${tab === k ? "active" : ""}`} onClick={() => setTab(k)} data-testid={`fd-tab-${k}`}>{l}</button>)}
      </div>
      {tab === "ship" && <ToShip overview={overview} reload={reload} />}
      {tab === "shipments" && <Shipments overview={overview} reload={reload} />}
      {tab === "pickups" && <Pickups />}
      {tab === "search" && <RemoteSearch />}
      {tab === "logs" && <Logs />}
      {tab === "config" && can(me, "carrier.config") && <Config overview={overview} reload={reload} />}
    </div>
  );
}
