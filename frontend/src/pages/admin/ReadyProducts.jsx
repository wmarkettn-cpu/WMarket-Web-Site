import { Fragment, useState } from "react";
import { Banknote, X } from "lucide-react";
import ClosingForm from "@/pages/admin/ClosingForm";
import { CollectForm, MoneyState, canCollect } from "@/pages/admin/CollectPanel";
import { GridBar, HiddenTicks, add, useGrid } from "@/pages/admin/Grid";
import OrderLink from "@/pages/admin/OrderLink";
import ProductLink from "@/pages/admin/ProductLink";
import SortTh, { sorted } from "@/pages/admin/SortTh";
import { fmtDate, tnd, STATUS_LABELS } from "@/lib/api";

const OUTSIDE = "hors_site"; // as in closings.py
const STATES = [["ready", "À encaisser"], ["unpaid", "Pas payé en entier"], ["waiting", "Pas encore livré"], ["blocked", "À compléter"], ["fix", "Correction"]];
const TAGS = { ready: ["sale-partiel", "À encaisser"], unpaid: ["risk-high", "Pas payé en entier"], waiting: ["en_attente", "Pas encore livré"], fix: ["annulee", "Correction"] };
const MONEY = [["aucun", "Aucun encaissement"], ["a_recevoir", "À recevoir du transporteur"], ["transport", "Chez le transporteur"], ["encaissee", "Encaissée"], ["verse", "Versée par le transporteur"], ["credit", "Payée à crédit"], ["", "Sans commande"]];
const canTake = (r) => !r.p.blocked && r.state !== "unpaid";
const sales = (rows) => rows.filter((r) => r.state !== "fix"); // what is taken off is shown apart, never in the columns
const costOf = (rows) => add(rows.filter((r) => !r.p.blocked), (r) => r.cost);
const profitOf = (rows) => add(rows.filter((r) => !r.p.blocked), (r) => r.amount - r.cost);
const owed = (r) => (r.credit?.rest || 0) + (r.cash || 0);

/** The products sold and still to be cashed in, under the order they were sold in. `products`, `orders`: `ready` and `orders` of /admin/closings. */
export default function ReadyProducts({ products, orders, me, onChanged }) {
  const [picked, setPicked] = useState(new Set());
  const [cashing, setCashing] = useState(false);
  const [paying, setPaying] = useState(null); // the order whose money is being recorded
  const rows = products.flatMap((p) => p.ready.rows.map((r) => ({ ...r, key: `${p.id}|${r.order_id}`, p, order: orders[r.order_id] })));
  const g = useGrid(rows, {
    search: (r) => [r.p.name, r.p.sku, r.p.brand, r.p.purchase_order, r.p.supplier, r.number, r.client, r.order?.customer?.phone, r.order?.money.credit?.number], value: () => null,
    filters: [{ k: "client", label: "Clients", of: (r) => r.client, none: "Sans client" }, { k: "money", label: "Encaissement", of: (r) => r.order?.money.state || "", options: MONEY }, { k: "state", label: "États", of: (r) => [r.state, r.p.blocked && "blocked"].filter(Boolean), options: STATES },
      { k: "po", label: "Bons de commande", of: (r) => r.p.purchase_order, none: "Sans bon de commande" }, { k: "supplier", label: "Fournisseurs", of: (r) => r.p.supplier, none: "Non précisé" },
      { k: "category", label: "Catégories", of: (r) => r.p.category_name, none: "Sans catégorie" }, { k: "brand", label: "Marques", of: (r) => r.p.brand, none: "Sans marque" }],
  });
  const { shown } = g;
  const byOrder = new Map();
  shown.forEach((r) => byOrder.set(r.order_id, [...(byOrder.get(r.order_id) || []), r]));
  const value = (x, k) => ({ name: x.rows[0].number || "", client: x.rows[0].client, date: x.order?.created_at, qty: add(sales(x.rows), (r) => r.qty), amount: add(sales(x.rows), (r) => r.amount), cost: costOf(sales(x.rows)), profit: profitOf(sales(x.rows)),
    paid: x.order?.money.credit?.paid, rest: x.order?.money.credit?.rest, missing: Math.max(0, ...x.rows.map(owed)) || null })[k];
  const groups = sorted([...byOrder].map(([id, list]) => ({ id, rows: list, order: orders[id] })), g.sort || "-date", value);

  const takable = shown.filter(canTake), chosen = takable.filter((r) => picked.has(r.key));
  const all = takable.length > 0 && chosen.length === takable.length;
  // What changed since a closing is taken off with the next one of the same product, ticked or not
  const mine = new Set(chosen.map((r) => r.p.id));
  const taken = [...chosen, ...rows.filter((r) => r.state === "fix" && canTake(r) && mine.has(r.p.id) && !chosen.some((c) => c.key === r.key))];
  const now = (list) => list.filter((r) => !r.p.blocked && ["ready", "fix"].includes(r.state));
  const tick = (list) => setPicked((s) => { const n = new Set(s), on = list.every((r) => n.has(r.key)); list.forEach((r) => (on ? n.delete(r.key) : n.add(r.key))); return n; });
  const fixes = shown.filter((r) => r.state === "fix"), unpaid = shown.filter((r) => r.state === "unpaid"), waiting = shown.filter((r) => r.state === "waiting");
  const blocked = new Set(shown.filter((r) => r.p.blocked).map((r) => r.p.id)).size;
  const due = add(groups, (x) => value(x, "missing")), dueOrders = groups.filter((x) => value(x, "missing")).length;
  const credits = groups.map((x) => x.order?.money.credit).filter(Boolean), credit = { amount: add(credits, (c) => c.amount), paid: add(credits, (c) => c.paid), rest: add(credits, (c) => c.rest) };
  const th = { sort: g.sort, onSort: g.setSort };
  const num = "mono text-right whitespace-nowrap";
  return (
    <section className="mb-6" data-testid="ready-products">
      <h4 className="od-title">Produits vendus à encaisser, par commande</h4>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4 mb-4" data-testid="closing-tiles">
        {[["À encaisser maintenant", tnd(add(now(shown), (r) => r.amount)), `${add(now(shown), (r) => r.qty)} pièce(s) livrée(s) et payée(s)${fixes.length ? ", corrections déduites" : ""}`], ["Bénéfice à partager", tnd(profitOf(now(shown))), "ventes − prix d'achat"],
          ["Manque des clients", tnd(due), dueOrders ? `${dueOrders} commande(s) · ${add(unpaid, (r) => r.qty)} pièce(s) bloquée(s)` : "tout est payé"], ["Pas encore livré", `${add(waiting, (r) => r.qty)} pièce(s)`, "pour une prochaine fois"], ["À compléter", blocked, "produit(s) sans prix d'achat ou prix vendu"]].map(([k, v, sub]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>
        ))}
      </div>
      <GridBar g={g} placeholder="Commande, client, produit, bon…" testid="closing-ready" />
      <div className="orders-bar">
        <label className="check"><input type="checkbox" checked={all} disabled={!takable.length} onChange={() => setPicked(all ? new Set() : new Set(takable.map((r) => r.key)))} data-testid="closing-all" />
          {chosen.length ? `${new Set(chosen.map((r) => r.order_id)).size} commande(s) · ${add(now(taken), (r) => r.qty)} pièce(s) livrée(s) · ${tnd(add(now(taken), (r) => r.amount))} · bénéfice ${tnd(profitOf(now(taken)))}` : "Tout cocher"}</label>
        <button className="btn btn-primary btn-sm" disabled={!chosen.length} onClick={() => setCashing(true)} title="Fait une clôture : ces ventes sortent des prochains calculs" data-testid="closing-open"><Banknote size={14} /> Clôturer les ventes cochées</button>
      </div>
      <HiddenTicks n={rows.filter((r) => canTake(r) && picked.has(r.key)).length - chosen.length} />
      {fixes.length > 0 && <div className="od-note mb-3" data-testid="closing-fixes">Corrections : {fixes.length} vente(s) déjà clôturée(s) ont changé ensuite (annulation, retour, prix). Elles ne sont pas dans les colonnes du tableau, mais seront retirées de la prochaine clôture du même produit, pour {tnd(add(fixes, (r) => r.amount))} de ventes.</div>}
      <div className="panel overflow-x-auto" style={{ padding: 0, maxHeight: 620, overflowY: "auto" }}>
        <table className="table table-total" data-testid="closing-ready">
          <thead><tr><th></th><SortTh k="date" number {...th}>Commande</SortTh><SortTh k="client" {...th}>Client</SortTh><SortTh k="qty" right {...th}>Pièces</SortTh><SortTh k="amount" right {...th}>Ventes</SortTh><SortTh k="cost" right {...th}>Achat</SortTh><SortTh k="profit" right {...th}>Bénéfice</SortTh><SortTh k="paid" right {...th}>Crédit encaissé</SortTh><SortTh k="rest" right {...th}>Crédit restant</SortTh><SortTh k="missing" right {...th}>Manque du client</SortTh></tr></thead>
          <tbody>
            {groups.map(({ id, rows: list, order }) => {
              const free = list.filter(canTake), m = order?.money, lack = Math.max(0, ...list.map(owed)), sold = sales(list);
              return (
                <Fragment key={id}>
                  <tr data-testid={`ready-order-${list[0].number || id}`} style={{ background: "var(--noir-2)" }}>
                    <td><input type="checkbox" className="order-check" disabled={!free.length} title={free.length ? undefined : "Rien à clôturer : le client n'a pas tout payé, ou il manque un prix"} checked={free.length > 0 && free.every((r) => picked.has(r.key))} onChange={() => tick(free)} aria-label={`Cocher ${list[0].number || "les ventes hors site"}`} data-testid={`ready-pick-${list[0].number || id}`} /></td>
                    <td>{id === OUTSIDE ? <b>Ventes hors site</b> : <><OrderLink id={order?.id} number={list[0].number} me={me} onChanged={onChanged} /> {order ? <span className={`status ${order.status}`}>{STATUS_LABELS[order.status]}</span> : <span className="meta">supprimée</span>}</>}
                      {order && <div className="meta">{fmtDate(order.created_at)} · total {tnd(order.total)}</div>}
                      {m && m.state !== "annulee" && <div className="mt-1"><MoneyState m={m} brief /></div>}
                      {canCollect(m, me) && <button type="button" className="btn btn-primary btn-sm mt-2" onClick={() => setPaying(order)} data-testid={`ready-collect-${list[0].number}`}><Banknote size={13} /> {!["aucun", "a_recevoir"].includes(m.state) ? "Encaisser le crédit" : m.credit?.rest > 0 ? "Encaisser avec le crédit" : "Encaisser"}</button>}</td>
                    <td>{list[0].client || "—"}{order?.customer?.phone && <div className="meta mono">{order.customer.phone}</div>}</td>
                    <td className={num}><b>{add(sold, (r) => r.qty)}</b></td><td className={num}><b>{tnd(add(sold, (r) => r.amount))}</b></td><td className={num}><b>{tnd(costOf(sold))}</b></td><td className={num}><b>{tnd(profitOf(sold))}</b></td>
                    <td className={num}>{m?.credit ? <>{tnd(m.credit.paid)}<div className="meta">sur {tnd(m.credit.amount)}</div></> : "—"}</td><td className={num}>{m?.credit ? <>{tnd(m.credit.rest)}<div className="meta">{m.credit.number}</div></> : "—"}</td>
                    <td className={num}>{lack > 0 ? <b className="trend-bad">{tnd(lack)}</b> : "—"}</td>
                  </tr>
                  {list.map((r) => (
                    <tr key={r.key} data-testid={`ready-row-${r.key}`}>
                      <td></td>
                      <td colSpan={2} style={{ paddingLeft: 26 }}><label className="inline-flex gap-2 items-start"><input type="checkbox" className="order-check" disabled={!canTake(r)} title={r.p.blocked ? `Impossible à clôturer : ${r.p.blocked}` : r.state === "unpaid" ? "Impossible à clôturer : le client n'a pas tout payé" : undefined} checked={canTake(r) && picked.has(r.key)} onChange={() => tick([r])} aria-label={`Cocher ${r.p.name}`} data-testid={`closing-pick-${r.key}`} /></label>{" "}
                        <ProductLink id={r.p.id} onSaved={onChanged}>{r.p.name}</ProductLink> <span className={`status ${TAGS[r.state][0]}`}>{TAGS[r.state][1]}</span>
                        <div className="meta">{[r.p.sku, r.p.brand, r.p.purchase_order, r.p.supplier].filter(Boolean).join(" · ")}</div>
                        {r.state === "fix" && <div className="meta trend-bad" data-testid={`closing-fix-${r.p.id}`}>{tnd(r.amount)} : {r.why}{r.closing && ` après la clôture ${r.closing}`}</div>}</td>
                      {r.state === "fix" ? <td colSpan={4} className="meta text-right">hors total</td> : <>
                        <td className={num}>{r.qty}</td><td className={num}>{tnd(r.amount)}<div className="meta" title="Prix de vente de la fiche produit">fiche : {tnd(r.p.price)}</div></td>
                        {r.p.blocked ? <td colSpan={2} className="meta text-right">{r.p.blocked}</td> : <><td className={num}>{tnd(r.cost)}<div className="meta" title="Prix d'achat d'une pièce, de la fiche produit">{tnd(r.p.unit_cost)} / pièce</div></td><td className={num}>{tnd(Math.round((r.amount - r.cost) * 1000) / 1000)}</td></>}</>}
                      <td colSpan={3}></td>
                    </tr>
                  ))}
                </Fragment>
              );
            })}
            {!groups.length && <tr><td colSpan={10} className="meta text-center" style={{ padding: 24 }}>{rows.length ? "Aucune vente avec ces filtres." : "Tout est clôturé."}</td></tr>}
          </tbody>
          {groups.length > 0 && <tfoot data-testid="closing-ready-total"><tr><td colSpan={3}>Total · {groups.filter((x) => x.id !== OUTSIDE).length} commande(s){blocked > 0 && <div className="meta">achat et bénéfice sans les {blocked} produit(s) à compléter</div>}</td>
            <td className={num}>{add(sales(shown), (r) => r.qty)}</td><td className={num}>{tnd(add(sales(shown), (r) => r.amount))}</td><td className={num}>{tnd(costOf(sales(shown)))}</td><td className={num}>{tnd(profitOf(sales(shown)))}</td>
            {["paid", "rest"].map((k) => <td key={k} className={num}>{credits.length ? tnd(credit[k]) : "—"}{credits.length > 0 && k === "paid" && <div className="meta">sur {tnd(credit.amount)}</div>}</td>)}<td className={num}>{due > 0 ? tnd(due) : "—"}</td></tr></tfoot>}
        </table>
      </div>
      {cashing && <ClosingForm ids={[...mine]} sales={taken.map((r) => ({ product_id: r.p.id, order_id: r.order_id }))} onClose={() => setCashing(false)} onSaved={() => { setCashing(false); setPicked(new Set()); onChanged(); }} />}
      {paying && <div className="modal"><div className="modal-box" data-testid="ready-collect">
        <div className="modal-head"><h3>Encaisser {paying.number}</h3><button type="button" onClick={() => setPaying(null)} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}><div className="mb-3"><b>{paying.customer?.full_name}</b> <span className="meta">· total {tnd(paying.total)}</span><div className="mt-2"><MoneyState m={paying.money} /></div></div>
          <CollectForm order={paying} m={paying.money} me={me} onClose={() => setPaying(null)} onDone={() => { setPaying(null); onChanged(); }} /></div>
      </div></div>}
    </section>
  );
}
