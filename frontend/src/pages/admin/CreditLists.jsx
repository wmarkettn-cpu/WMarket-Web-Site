import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, FileText, Plus, RotateCcw, Search, Upload } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd, todayTn, CREDIT_STATUS_LABELS, CREDIT_TONES, STATUS_LABELS } from "@/lib/api";
import OrderLink from "@/pages/admin/OrderLink";
import SortTh from "@/pages/admin/SortTh";
import { CREDITS_URL as URL, saveBlob } from "@/pages/admin/CreditDetail";
import { timeAgo } from "@/pages/admin/orderUtils";

export const AGES = { "1-30": "1 à 30 jours", "31-60": "31 à 60 jours", "61-90": "61 à 90 jours", "90+": "Plus de 90 jours" };
/** The list as it opens: what is settled, refused or cancelled is left out, the most urgent comes first. */
export const CREDIT_FILTERS = { status: "ouvert", q: "", due: "", age: "", kind: "", start: "", end: "", least: "", sort: "due" };
const DUES = { venue: "Échéance venue", aujourdhui: "Aujourd'hui", 7: "Sous 7 jours", 30: "Sous 30 jours", sans_date: "Sans date fixée" };
const SITUATIONS = { doit: "Doivent de l'argent", venue: "Échéance venue", retard: "En retard", semaine: "Échéance venue ou sous 7 jours", sans_date: "Doivent sans date fixée", plafond: "Plafond dépassé", bloque: "Crédit bloqué", zero: "Ne doivent rien" };

/** The order of a credit, in a list: its number opens it. */
export const CreditOrder = ({ c, me, onChanged }) => (!c.order_number ? <span className="meta">{c.article || "—"}</span> : <>
  <OrderLink id={c.order?.id} number={c.order_number} me={me} onChanged={onChanged} />{" "}
  {c.order ? <span className={`status ${c.order.status}`}>{STATUS_LABELS[c.order.status]}</span> : <span className="meta">supprimée</span>}
  {c.order && <div className="meta">{tnd(c.order.total)} · {c.order.units} article{c.order.units > 1 ? "s" : ""}</div>}
  {c.order && <div className="meta truncate" style={{ maxWidth: 230 }} title={c.order.names.join(", ")}>{c.order.names.join(", ")}</div>}
</>);

/** Only the filters in use go to the server. */
export const given = (f) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ""));

/** Saves a file made by the server. */
export const useExport = () => {
  const api = useAuthedApi();
  return async (path, params, name) => {
    try { saveBlob(await api("get", `${URL}/${path}`, undefined, { params, responseType: "blob" }), name); } catch { toast.error("Export impossible, réessaie"); }
  };
};

const daysTo = (day) => Math.round((Date.parse(day) - Date.parse(todayTn())) / 86400e3);
const when = (day) => { const n = daysTo(day); return n === 0 ? "aujourd'hui" : n === 1 ? "demain" : `dans ${n} jours`; };

/** Of a credit or of a client: what is late, else the next date. */
export function Due({ x, none = "—" }) {
  if (x.late_amount > 0) return <><span className="status risk-high">{tnd(x.late_amount)} en retard</span><div className="meta mt-1">depuis {x.late_days} jour{x.late_days > 1 ? "s" : ""} ({fmtDate(x.late_since)})</div></>;
  if (!x.next_due) return <span className="meta">{none}</span>;
  return <>{fmtDate(x.next_due.due)} <span className={daysTo(x.next_due.due) <= 7 ? "y" : "meta"}>{when(x.next_due.due)}</span><div className="meta">{tnd(x.next_due.amount)}</div></>;
}

/** How much of the debt is paid. */
export const Paid = ({ paid, total }) => {
  const share = total > 0 ? Math.min(100, Math.round((100 * paid) / total)) : 0;
  return <>{tnd(paid)}<div className="credit-bar" title={`${share} % réglé`}><i style={{ width: `${share}%` }} /></div></>;
};

const Select = ({ value, onChange, label, options, testid }) => (
  <select className={`input orders-select ${value ? "filter-on" : ""}`} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} data-testid={testid}>
    <option value="">{label}</option>{Object.entries(options).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
  </select>
);

const Hidden = ({ n, what, onShow }) => n > 0 && <div className="meta mt-3" data-testid="credit-hidden">{n} {what} <button type="button" className="y" style={{ textDecoration: "underline" }} onClick={onShow}>Tout afficher</button></div>;

/** `data`: credits.overview for the filters `f`. */
export function CreditsView({ data, f, setF, onOpen, onNew, onImport, me, onChanged }) {
  const save = useExport();
  const { counts, items, totals } = data;
  const set = (k) => (v) => setF({ ...f, [k]: v });
  const file = (format) => save("export", { ...given(f), format }, `credits-${todayTn()}.${format}`);
  const changed = Object.keys(CREDIT_FILTERS).some((k) => k !== "sort" && f[k] !== CREDIT_FILTERS[k]);
  const th = { sort: f.sort, onSort: set("sort") };
  return (
    <>
      <div className="flex gap-2 flex-wrap mb-3" role="group" aria-label="État">
        {[["ouvert", "À suivre", counts.ouvert], ["retard", "En retard", counts.retard], ...Object.entries(CREDIT_STATUS_LABELS).map(([k, l]) => [k, l, counts[k]]), ["", "Tous"]].map(([k, l, n]) => (
          <button key={k} type="button" className={`pill pill-sm ${f.status === k ? "active" : ""}`} aria-pressed={f.status === k} onClick={() => set("status")(k)} data-testid={`credit-status-${k || "tous"}`}>{l}{n !== undefined && <span className="pill-count">{n}</span>}</button>
        ))}
      </div>
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Client, téléphone, crédit, commande, article…" maxLength={80} value={f.q} onChange={(e) => set("q")(e.target.value)} data-testid="credit-search" /></div>
        <button className="btn btn-primary btn-sm" onClick={onNew} data-testid="credit-new"><Plus size={14} /> Nouveau crédit</button>
        <button className="btn btn-ghost btn-sm" onClick={onImport} data-testid="credit-import"><Upload size={14} /> Importer</button>
        <button className="btn btn-ghost btn-sm" disabled={!data.total} onClick={() => file("xlsx")} data-testid="credit-export-xlsx"><Download size={14} /> Excel</button>
        <button className="btn btn-ghost btn-sm" disabled={!data.total} onClick={() => file("pdf")} data-testid="credit-export-pdf"><FileText size={14} /> PDF</button>
      </div>
      <div className="orders-toolbar">
        <Select value={f.due} onChange={set("due")} label="Toutes les échéances" options={DUES} testid="credit-filter-due" />
        <Select value={f.age} onChange={set("age")} label="Tous les retards" options={AGES} testid="credit-filter-age" />
        <Select value={f.kind} onChange={set("kind")} label="Commandes et articles" options={{ commande: "Avec commande", article: "Hors catalogue" }} testid="credit-filter-kind" />
        <input type="number" min={0} step="any" className="input orders-select" style={{ width: 190 }} placeholder="Reste minimum (DT)" value={f.least} onChange={(e) => set("least")(e.target.value)} aria-label="Reste minimum (DT)" data-testid="credit-filter-least" />
        <label className="meta flex items-center gap-2">Créé du <input type="date" className="input orders-select" value={f.start} max={f.end || undefined} onChange={(e) => set("start")(e.target.value)} data-testid="credit-filter-start" /></label>
        <label className="meta flex items-center gap-2">au <input type="date" className="input orders-select" value={f.end} min={f.start || undefined} onChange={(e) => set("end")(e.target.value)} /></label>
        {changed && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setF({ ...CREDIT_FILTERS, sort: f.sort })} data-testid="credit-filter-reset"><RotateCcw size={13} /> Réinitialiser</button>}
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table" data-testid="credit-table">
          <thead><tr><SortTh k="number" {...th}>Crédit</SortTh><th>Commande</th><SortTh k="client" {...th}>Client</SortTh><th>État</th><SortTh k="due" {...th}>Échéance</SortTh><SortTh k="amount" right {...th}>Montant</SortTh><SortTh k="paid" right {...th}>Réglé</SortTh><SortTh k="balance" right {...th}>Reste</SortTh></tr></thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.id} className="user-row" onClick={() => onOpen(c.id)} data-testid={`credit-row-${c.number}`}>
                <td><button className="mono y" style={{ fontWeight: 700 }}>{c.number}</button><div className="meta">{fmtDate(c.created_at)}</div></td>
                <td data-testid={`credit-order-${c.number}`}><CreditOrder c={c} me={me} onChanged={onChanged} /></td>
                <td>{c.client_name}<div className="meta mono">{c.client_phone || "Téléphone à compléter"}</div></td>
                <td><span className={`status ${CREDIT_TONES[c.status]}`}>{CREDIT_STATUS_LABELS[c.status]}</span></td>
                <td><Due x={c} none={c.status === "active" ? "Sans date fixée" : "—"} /></td>
                {c.status === "demande" ? <td colSpan={3} className="mono text-right meta">commande de {tnd(c.order_total)}{c.split && ` · en ${c.split} fois`}</td> : <>
                  <td className="mono text-right whitespace-nowrap">{tnd(c.amount)}</td>
                  <td className="mono text-right whitespace-nowrap"><Paid paid={c.paid} total={c.amount - c.waived} /></td>
                  <td className="mono text-right whitespace-nowrap"><b>{tnd(c.balance)}</b></td></>}
              </tr>
            ))}
            {!items.length && <tr><td colSpan={8} className="meta text-center" style={{ padding: 24 }}>Aucun crédit ne correspond.</td></tr>}
          </tbody>
          {items.length > 0 && <tfoot><tr data-testid="credit-totals"><td colSpan={5}>Total · {data.total} crédit{data.total > 1 ? "s" : ""}{totals.late_amount > 0 && ` · ${tnd(totals.late_amount)} en retard`}</td>{[totals.amount, totals.paid, totals.balance].map((n, i) => <td key={i} className="mono text-right whitespace-nowrap">{tnd(n)}</td>)}</tr></tfoot>}
        </table>
      </div>
      {data.total > items.length && <div className="meta mt-3">{items.length} crédits affichés sur {data.total} : affine la recherche, ou exporte la liste.</div>}
      <Hidden n={data.hidden} what={f.status === "ouvert" ? "crédit(s) soldé(s), refusé(s) ou annulé(s) masqué(s)." : "crédit(s) dans un autre état."} onShow={() => set("status")("")} />
    </>
  );
}

/** Client files; those who owe nothing are left out until asked for. */
export function ClientsView({ version, onClient, onNew }) {
  const api = useAuthedApi();
  const save = useExport();
  const [f, setF] = useState({ q: "", situation: "doit", account: "", sort: "due" });
  const [t, setT] = useState(null);
  useEffect(() => {
    let on = true;
    const timer = setTimeout(() => api("get", `${URL}/clients/table`, undefined, { params: f }).then((r) => on && setT(r)).catch((e) => on && toast.error(apiError(e))), 200);
    return () => { on = false; clearTimeout(timer); };
  }, [api, f, version]);
  const set = (k) => (v) => setF({ ...f, [k]: v });
  const file = (format) => save("clients/export", { ...f, format }, `clients-credits-${todayTn()}.${format}`);
  const th = { sort: f.sort, onSort: set("sort") };
  const items = t?.items || [];
  return (
    <>
      {t && <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4" data-testid="credit-clients-tiles">
        {[["Doivent", tnd(t.totals.balance), `${items.length} client(s) affiché(s)`], ["En retard", tnd(t.totals.late_amount), `${items.filter((x) => x.late_amount > 0).length} client(s)`],
          ["Accordé", tnd(t.totals.granted), t.totals.waived > 0 ? `dont ${tnd(t.totals.waived)} de remises` : "crédits en cours et soldés"], ["Réglé", tnd(t.totals.paid), "par ces clients"]].map(([k, v, sub]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>
        ))}
      </div>}
      <div className="flex gap-2 flex-wrap mb-3" role="group" aria-label="Situation">
        {[...Object.entries(SITUATIONS), ["", "Tous"]].map(([k, l]) => (
          <button key={k} type="button" className={`pill pill-sm ${f.situation === k ? "active" : ""}`} aria-pressed={f.situation === k} onClick={() => set("situation")(k)} data-testid={`credit-clients-${k || "tous"}`}>{l}{t && <span className="pill-count">{k ? t.counts[k] : t.all}</span>}</button>
        ))}
      </div>
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Nom, téléphone, e-mail…" maxLength={80} value={f.q} onChange={(e) => set("q")(e.target.value)} data-testid="credit-clients-search" /></div>
        <Select value={f.account} onChange={set("account")} label="Avec ou sans compte" options={{ avec: "Avec compte", sans: "Sans compte" }} testid="credit-clients-account" />
        <button className="btn btn-primary btn-sm" onClick={onNew} data-testid="credit-client-new"><Plus size={14} /> Nouvelle fiche</button>
        <button className="btn btn-ghost btn-sm" disabled={!items.length} onClick={() => file("xlsx")} data-testid="credit-clients-xlsx"><Download size={14} /> Excel</button>
        <button className="btn btn-ghost btn-sm" disabled={!items.length} onClick={() => file("pdf")}><FileText size={14} /> PDF</button>
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table" data-testid="credit-clients-table">
          <thead><tr><SortTh k="name" {...th}>Client</SortTh><SortTh k="due" {...th}>Échéance</SortTh><SortTh k="granted" right {...th}>Accordé</SortTh><SortTh k="paid" right {...th}>Réglé</SortTh><SortTh k="balance" right {...th}>Doit</SortTh><th className="text-right">Plafond</th><SortTh k="notice" {...th}>Relancé</SortTh></tr></thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.id} className="user-row" onClick={() => onClient(c.id)} data-testid="credit-client-row">
                <td><button className="text-left"><b>{c.name}</b></button> {c.blocked && <span className="status risk-high">Bloqué</span>}<div className="meta mono">{c.phone || "Téléphone à compléter"}</div>
                  <div className="meta">{c.user_id ? "Avec compte" : "Sans compte"}{c.active > 0 && ` · ${c.active} crédit${c.active > 1 ? "s" : ""} en cours`}{c.allowed && <span className="y"> · peut demander</span>}</div></td>
                <td><Due x={c} none={c.balance > 0 ? "Sans date fixée" : "—"} /></td>
                <td className="mono text-right whitespace-nowrap">{tnd(c.granted)}</td>
                <td className="mono text-right whitespace-nowrap"><Paid paid={c.paid} total={c.granted - c.waived} /></td>
                <td className="mono text-right whitespace-nowrap"><b>{tnd(c.balance)}</b></td>
                <td className="mono text-right whitespace-nowrap">{c.effective_limit === null ? "Aucun" : tnd(c.effective_limit)}{c.effective_limit !== null && c.balance > c.effective_limit && <div><span className="status risk-high">Dépassé</span></div>}</td>
                <td className="meta whitespace-nowrap">{c.last_notice ? timeAgo(c.last_notice) : "Jamais"}</td>
              </tr>
            ))}
            {!items.length && <tr><td colSpan={7} className="meta text-center" style={{ padding: 24 }}>{t ? "Aucune fiche ne correspond." : "Chargement…"}</td></tr>}
          </tbody>
          {items.length > 0 && <tfoot><tr><td colSpan={2}>Total · {items.length} client{items.length > 1 ? "s" : ""}{t.totals.late_amount > 0 && ` · ${tnd(t.totals.late_amount)} en retard`}</td>{["granted", "paid", "balance"].map((k) => <td key={k} className="mono text-right whitespace-nowrap">{tnd(t.totals[k])}</td>)}<td colSpan={2} /></tr></tfoot>}
        </table>
      </div>
      <Hidden n={t?.hidden || 0} what={f.situation === "doit" ? "fiche(s) masquée(s) : ces clients ne doivent rien." : "fiche(s) dans une autre situation."} onShow={() => set("situation")("")} />
    </>
  );
}
