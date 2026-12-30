import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight, Download, ClipboardList, PackagePlus, PackageMinus, Search, X } from "lucide-react";
import { useAuthedApi, apiError, can, fmtDateTime, imgUrl, tnd, STOCK_REASON_LABELS } from "@/lib/api";
import ProductLink from "@/pages/admin/ProductLink";

const URL = "/admin/stock";

export const Pages = ({ data, setPage, unit }) => data && data.pages > 1 && (
  <div className="pager">
    <span className="meta">{data.total} {unit}</span>
    <div className="flex items-center gap-2">
      <button className="icon-btn sm" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)} title="Page précédente"><ChevronLeft size={15} /></button>
      <span className="mono text-sm">{data.page} / {data.pages}</span>
      <button className="icon-btn sm" disabled={data.page >= data.pages} onClick={() => setPage(data.page + 1)} title="Page suivante"><ChevronRight size={15} /></button>
    </div>
  </div>
);

/** Products matching a search, read from the server as the user types. */
function useProducts(q, params = "{}", tick = 0) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      api("get", "/admin/products", undefined, { params: { q: q.trim() || undefined, page_size: 50, sort: "name", ...JSON.parse(params) } })
        .then((r) => live && setData(r)).catch((e) => live && toast.error(apiError(e)));
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [api, q, params, tick]);
  return data;
}

/** New units bought, or units lost: one product at a time. */
function MoveForm({ kind, me, onClose, onSaved }) {
  const api = useAuthedApi();
  const [q, setQ] = useState("");
  const [p, setP] = useState(null);
  const [f, setF] = useState({ qty: "", unit_cost: "", note: "", reason: "perte" });
  const [busy, setBusy] = useState(false);
  const found = useProducts(q);
  const receive = kind === "receive";
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = receive
        ? await api("post", `${URL}/receive`, { product_id: p.id, qty: Number(f.qty), unit_cost: f.unit_cost === "" ? null : Number(f.unit_cost), note: f.note })
        : await api("post", `${URL}/adjust`, { product_id: p.id, delta: f.reason === "perte" ? -Math.abs(Number(f.qty)) : Number(f.qty), reason: f.reason, note: f.note });
      toast.success(`${r.name} : ${r.stock} en stock`);
      onSaved();
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };

  return (
    <div className="modal">
      <form className="modal-box" onSubmit={save} data-testid={`stock-${kind}-form`}>
        <div className="modal-head"><h3>{receive ? "Réception de marchandise" : "Perte ou correction"}</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          {!p ? (
            <>
              <div className="search mb-3"><Search size={15} /><input autoFocus placeholder="Nom, référence, marque…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="stock-form-search" /></div>
              <div className="grid gap-1" style={{ maxHeight: 360, overflow: "auto" }}>
                {(found?.items || []).map((x) => (
                  <button type="button" key={x.id} className="address-pick flex items-center gap-3" onClick={() => setP(x)}>
                    <img src={imgUrl(x.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" />
                    <span className="flex-1 min-w-0">{x.name}<div className="meta">{x.sku} · {x.stock} en stock</div></span>
                  </button>
                ))}
                {found && !found.items.length && <div className="meta">Aucun produit</div>}
              </div>
            </>
          ) : (
            <>
              <div className="od-box mb-4 flex justify-between items-center gap-3"><span><ProductLink id={p.id}>{p.name}</ProductLink><div className="meta">{p.sku} · {p.stock} en stock</div></span>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setP(null)}>Changer</button></div>
              {!receive && (
                <div className="field"><label>Motif</label>
                  <select className="input" value={f.reason} onChange={set("reason")}><option value="perte">Perte, casse ou vol</option><option value="correction">Correction (+ ou −)</option></select></div>
              )}
              <div className="grid sm:grid-cols-2 gap-x-4">
                <div className="field"><label>{receive ? "Quantité reçue" : f.reason === "perte" ? "Quantité perdue" : "Variation (ex. −2 ou 3)"}</label>
                  <input className="input" type="number" step={1} required min={receive || f.reason === "perte" ? 1 : undefined} value={f.qty} onChange={set("qty")} data-testid="stock-form-qty" /></div>
                {receive && can(me, "finance.view") && (
                  <div className="field"><label>Prix d'achat unitaire (DT)</label>
                    <input className="input" type="number" step="0.001" min={0} value={f.unit_cost} onChange={set("unit_cost")} placeholder={p.purchase_price == null ? "" : `inchangé : ${p.purchase_price}`} data-testid="stock-form-cost" /></div>
                )}
              </div>
              {receive && can(me, "finance.view") && <p className="meta mb-3">Si le prix a changé, le prix d'achat du produit devient la moyenne pondérée du stock.</p>}
              <div className="field"><label>Note{!receive && " (obligatoire)"}</label><input className="input" required={!receive} minLength={receive ? 0 : 3} maxLength={300} value={f.note} onChange={set("note")} data-testid="stock-form-note" /></div>
              <button className="btn btn-primary w-full" disabled={busy} data-testid="stock-form-submit">{busy ? "Patiente…" : "Enregistrer"}</button>
            </>
          )}
        </div>
      </form>
    </div>
  );
}

function Moves({ me }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ q: "", reason: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [form, setForm] = useState("");
  const load = useCallback(() => api("get", `${URL}/moves`, undefined, { params: { ...f, page } }).then(setData).catch((e) => toast.error(apiError(e))), [api, f, page]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setPage(1); };
  return (
    <>
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Produit, référence, n° de commande…" value={f.q} onChange={set("q")} data-testid="stock-moves-search" /></div>
        <select className="input orders-select" value={f.reason} onChange={set("reason")} aria-label="Motif">
          <option value="">Tous les motifs</option>
          {Object.entries(STOCK_REASON_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <button className="btn btn-primary btn-sm" onClick={() => setForm("receive")} data-testid="stock-receive"><PackagePlus size={14} /> Réception</button>
        <button className="btn btn-ghost btn-sm" onClick={() => setForm("adjust")} data-testid="stock-adjust"><PackageMinus size={14} /> Perte / correction</button>
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th>Date</th><th>Produit</th><th>Motif</th><th className="text-right">Variation</th><th className="text-right">Stock après</th><th>Par</th></tr></thead>
          <tbody>
            {(data?.items || []).map((m) => (
              <tr key={m.id}>
                <td className="meta whitespace-nowrap">{fmtDateTime(m.at)}</td>
                <td><ProductLink id={m.product_id} onSaved={load}>{m.name}</ProductLink><div className="meta">{m.sku}</div></td>
                <td>{STOCK_REASON_LABELS[m.reason] || m.reason}<div className="meta">{[m.order_number, m.note].filter(Boolean).join(" · ")}</div></td>
                <td className={`mono text-right ${m.delta > 0 ? "y" : ""}`}>{m.delta > 0 ? "+" : ""}{m.delta}</td>
                <td className="mono text-right">{m.stock_after}</td>
                <td className="meta">{m.by}</td>
              </tr>
            ))}
            {data && !data.items.length && <tr><td colSpan={6} className="meta text-center" style={{ padding: 24 }}>Aucun mouvement. Ils sont enregistrés depuis la mise en service de cet écran.</td></tr>}
          </tbody>
        </table>
      </div>
      <Pages data={data} setPage={setPage} unit="mouvement(s)" />
      {form && <MoveForm kind={form} me={me} onClose={() => setForm("")} onSaved={() => { setForm(""); load(); }} />}
    </>
  );
}

/** Counted quantities are kept while the user searches or changes page, then applied together. */
function Inventory() {
  const api = useAuthedApi();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [tick, setTick] = useState(0);
  const [counts, setCounts] = useState({}); // id -> { name, expected, counted }
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflicts, setConflicts] = useState([]);
  const data = useProducts(q, JSON.stringify({ page }), tick);
  const lines = Object.entries(counts);
  const gaps = lines.filter(([, c]) => c.counted !== c.expected);

  const count = (p, value) => setCounts((all) => {
    const next = { ...all };
    if (value === "") delete next[p.id];
    else next[p.id] = { name: p.name, expected: all[p.id]?.expected ?? p.stock, counted: Math.max(0, Math.floor(Number(value) || 0)) };
    return next;
  });
  const apply = async () => {
    if (!window.confirm(`Appliquer l'inventaire : ${lines.length} produit(s) compté(s), ${gaps.length} stock(s) corrigé(s) ?`)) return;
    setBusy(true);
    try {
      const r = await api("post", `${URL}/inventory`, { note, items: lines.map(([product_id, c]) => ({ product_id, expected: c.expected, counted: c.counted })) });
      toast.success(`${r.applied.length} stock(s) corrigé(s)`);
      setConflicts(r.conflicts);
      setCounts({}); setNote(""); setTick((t) => t + 1);
    } catch (e) { toast.error(apiError(e)); }
    finally { setBusy(false); }
  };

  return (
    <>
      <p className="meta mb-3">Compte les articles et tape la quantité trouvée. Laisse vide ce que tu n'as pas compté.</p>
      {conflicts.length > 0 && (
        <div className="od-note mb-4" data-testid="stock-inventory-conflicts">
          Non corrigés, car leur stock a changé pendant le comptage : {conflicts.map((c, i) => <span key={c.product_id}>{i > 0 && ", "}<ProductLink id={c.stock == null ? "" : c.product_id}>{c.name}</ProductLink>{c.stock != null && ` (${c.stock} en stock)`}</span>)}. Recompte-les.
        </div>
      )}
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Nom, référence, marque…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} data-testid="stock-inventory-search" /></div>
      </div>
      <div className="panel overflow-x-auto mb-4" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><th>Produit</th><th className="text-right">Stock du site</th><th>Compté</th><th className="text-right">Écart</th></tr></thead>
          <tbody>
            {(data?.items || []).map((p) => {
              const c = counts[p.id];
              const gap = c ? c.counted - c.expected : 0;
              return (
                <tr key={p.id}>
                  <td><img src={imgUrl(p.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" /></td>
                  <td><ProductLink id={p.id} onSaved={() => setTick((t) => t + 1)}>{p.name}</ProductLink><div className="meta">{p.sku}</div></td>
                  <td className="mono text-right">{c?.expected ?? p.stock}</td>
                  <td><input className="input po-input po-qty" type="number" min={0} step={1} value={c?.counted ?? ""} onChange={(e) => count(p, e.target.value)} aria-label={`Quantité comptée : ${p.name}`} data-testid={`stock-count-${p.id}`} /></td>
                  <td className={`mono text-right ${gap ? "y" : "meta"}`}>{c ? `${gap > 0 ? "+" : ""}${gap}` : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Pages data={data} setPage={setPage} unit="produit(s)" />
      {lines.length > 0 && (
        <div className="od-box grid gap-3" data-testid="stock-inventory-review">
          <b>{lines.length} produit(s) compté(s) · {gaps.length} écart(s)</b>
          {gaps.map(([id, c]) => <div className="line" key={id}><ProductLink id={id} onSaved={() => setTick((t) => t + 1)}>{c.name}</ProductLink><span>{c.expected} → {c.counted}</span></div>)}
          <input className="input" maxLength={300} placeholder="Note (facultatif)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={apply} data-testid="stock-inventory-apply"><ClipboardList size={14} /> Appliquer</button>
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setCounts({})}>Tout effacer</button>
          </div>
        </div>
      )}
    </>
  );
}

/** What to buy again, by supplier when this role may see them. */
function Reorder({ me }) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [cover, setCover] = useState("");
  const [busy, setBusy] = useState(false);
  const show = (r) => { setData(r); setCover(r.cover_days); };
  const load = useCallback(() => api("get", `${URL}/reorder`).then(show).catch((e) => toast.error(apiError(e))), [api]);
  useEffect(() => { load(); }, [load]);
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try { show(await api("put", `${URL}/reorder`, { cover_days: Number(cover) })); } catch (err) { toast.error(apiError(err)); } finally { setBusy(false); }
  };
  const download = async () => {
    try {
      const a = document.createElement("a");
      a.href = window.URL.createObjectURL(await api("get", `${URL}/reorder/export`, undefined, { responseType: "blob" }));
      a.download = "a-commander.xlsx";
      a.click();
      window.URL.revokeObjectURL(a.href);
    } catch { toast.error("Export impossible"); }
  };
  if (!data) return <div className="empty">Chargement…</div>;
  const costs = can(me, "finance.view");
  const groups = {};
  data.items.forEach((x) => { (groups[x.supplier] = groups[x.supplier] || []).push(x); });
  return (
    <div data-testid="stock-reorder">
      <form className="flex gap-3 items-center flex-wrap mb-3" onSubmit={save}>
        <span className="meta">Quantités pour couvrir</span>
        <input className="input po-input po-qty" type="number" min={1} max={365} step={1} required value={cover} onChange={(e) => setCover(e.target.value)} aria-label="Jours à couvrir" data-testid="reorder-cover" />
        <span className="meta">jours de ventes</span>
        <button className="btn btn-ghost btn-sm" disabled={busy || Number(cover) === data.cover_days}>Recalculer</button>
        <button type="button" className="btn btn-primary btn-sm" disabled={!data.items.some((x) => x.suggested)} onClick={download} data-testid="reorder-export"><Download size={14} /> Excel</button>
      </form>
      <p className="meta mb-4">Calcul : ventes par jour des 30 derniers jours × {data.cover_days} jours − stock. Un produit sous son seuil qui ne se vend pas est listé sans quantité.</p>
      {Object.entries(groups).map(([supplier, rows]) => (
        <div key={supplier}>
          {costs && <h4 className="od-title">{supplier || "Sans fournisseur"} <span className="meta">({rows.length} produit(s) · {tnd(rows.reduce((s, x) => s + (x.purchase_total || 0), 0))})</span></h4>}
          <div className="panel overflow-x-auto mb-4" style={{ padding: 0 }}>
            <table className="table">
              <thead><tr><th></th><th>Produit</th><th className="text-right">Stock</th><th className="text-right">Vendus 30 j</th><th className="text-right">Tient encore</th><th className="text-right">À commander</th>{costs && <th className="text-right">Coût</th>}</tr></thead>
              <tbody>
                {rows.map((x) => (
                  <tr key={x.id}>
                    <td>{x.image && <img src={imgUrl(x.image)} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" />}</td>
                    <td><ProductLink id={x.id} onSaved={load}>{x.name}</ProductLink><div className="meta">{x.sku}{x.low && " · sous le seuil"}</div></td>
                    <td className="mono text-right">{x.stock}</td><td className="mono text-right">{x.sold_30d}</td>
                    <td className="mono text-right">{x.days_left === null ? "—" : `${x.days_left} j`}</td>
                    <td className="mono text-right"><b className={x.suggested ? "y" : "meta"}>{x.suggested || "—"}</b></td>
                    {costs && <td className="mono text-right">{!x.suggested ? "—" : x.purchase_total === null ? <span className="meta">prix manquant</span> : tnd(x.purchase_total)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
      {!data.items.length && <div className="empty">Rien à commander pour l'instant.</div>}
    </div>
  );
}

const VIEWS = [["moves", "Mouvements"], ["inventory", "Inventaire"], ["reorder", "À commander"]];

/** Admin > Produits > Stock: why the stock changed, receptions, losses and inventory. */
export default function AdminStock({ me }) {
  const [view, setView] = useState("moves");
  return (
    <div data-testid="admin-stock">
      <div className="pills mb-4">
        {VIEWS.map(([k, l]) => <button key={k} className={`pill pill-sm ${view === k ? "active" : ""}`} onClick={() => setView(k)} data-testid={`stock-view-${k}`}>{l}</button>)}
      </div>
      {view === "moves" && <Moves me={me} />}
      {view === "inventory" && <Inventory />}
      {view === "reorder" && <Reorder me={me} />}
    </div>
  );
}
