import { useState } from "react";
import { Banknote } from "lucide-react";
import ClosingForm, { canCash } from "@/pages/admin/ClosingForm";
import { CreditLeft, GridBar, HiddenTicks, add, useGrid } from "@/pages/admin/Grid";
import OrderLink from "@/pages/admin/OrderLink";
import ProductLink from "@/pages/admin/ProductLink";
import SortTh from "@/pages/admin/SortTh";
import { tnd } from "@/lib/api";

const STATES = [["ready", "À encaisser"], ["unpaid", "Pas payé en entier"], ["waiting", "Pas encore livré"], ["blocked", "À compléter"], ["fix", "Correction"]];
const stateOf = (p) => [p.ready.count > 0 && !p.blocked && "ready", p.ready.unpaid > 0 && "unpaid", p.ready.waiting > 0 && "waiting", p.blocked && "blocked", p.ready.corrections.length > 0 && "fix"].filter(Boolean);
const costOf = (p) => (p.blocked ? null : p.ready.all.cost); // of every unit sold and not cashed in, at the product's purchase price
/** The credits of the orders of these products: a credit is for the whole order, and is counted once. */
const creditsOf = (list) => {
  const all = [...new Map(list.flatMap((p) => p.ready.credits).map((c) => [c.id, c])).values()];
  return { n: all.length, amount: add(all, (c) => c.amount), paid: add(all, (c) => c.paid), rest: add(all, (c) => c.rest) };
};
/** What the clients still have to pay on these products: an order is counted once, however many products it has. */
const missing = (list) => {
  const orders = [...new Map(list.flatMap((p) => p.ready.debts).map((d) => [d.order_id, d])).values()];
  const credit = add(orders, (d) => d.credit?.rest), cash = add(orders, (d) => d.cash);
  return { orders: orders.length, credit, cash, total: Math.round((credit + cash) * 1000) / 1000 };
};
const value = (p, k) => ({ paid: p.ready.credits.length ? creditsOf([p]).paid : null, rest: p.ready.credits.length ? creditsOf([p]).rest : null, missing: p.ready.unpaid ? missing([p]).total : null, name: p.name, po: p.purchase_order, qty: p.ready.all.qty, amount: p.ready.all.amount, cost: costOf(p), profit: p.blocked ? null : p.ready.all.profit })[k];

/** The products sold and still to be cashed in, of every purchase order, in Encaissements. `products`: `ready` of /admin/closings. */
export default function ReadyProducts({ products, me, onChanged }) {
  const [picked, setPicked] = useState(new Set());
  const [cashing, setCashing] = useState(false);
  const g = useGrid(products, {
    search: (p) => [p.name, p.sku, p.brand, p.purchase_order, p.supplier, ...p.ready.debts.flatMap((d) => [d.number, d.client]), ...p.ready.credits.flatMap((c) => [c.number, c.order_number, c.client]), ...p.ready.corrections.flatMap((c) => [c.number, c.client])], value,
    filters: [{ k: "po", label: "Bons de commande", of: (p) => p.purchase_order, none: "Sans bon de commande" }, { k: "supplier", label: "Fournisseurs", of: (p) => p.supplier, none: "Non précisé" },
      { k: "category", label: "Catégories", of: (p) => p.category_name, none: "Sans catégorie" }, { k: "brand", label: "Marques", of: (p) => p.brand, none: "Sans marque" }, { k: "state", label: "États", of: stateOf, options: STATES }],
  });
  const { shown } = g;
  const cashable = shown.filter(canCash);
  const chosen = cashable.filter((p) => picked.has(p.id));
  const all = cashable.length > 0 && chosen.length === cashable.length;
  const clean = shown.filter((p) => !p.blocked);
  const blocked = shown.length - clean.length;
  const total = (list, k) => add(list, (p) => p.ready.all[k]);
  const sum = (list, k) => add(list, (p) => p.ready[k]);
  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const due = missing(shown), credit = creditsOf(shown), fixes = shown.flatMap((p) => p.ready.corrections);
  const th = { sort: g.sort, onSort: g.setSort };
  return (
    <section className="mb-6" data-testid="ready-products">
      <h4 className="od-title">Produits vendus à encaisser</h4>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4 mb-4" data-testid="closing-tiles">
        {[["À encaisser maintenant", tnd(sum(clean, "amount")), `${sum(clean, "qty")} pièce(s) livrée(s) et payée(s)${fixes.length ? ", corrections déduites" : ""}`], ["Bénéfice à partager", tnd(sum(clean, "profit")), "ventes − prix d'achat"],
          ["Manque des clients", tnd(due.total), due.orders ? `${sum(shown, "unpaid")} pièce(s) bloquée(s) · crédit encaissé ${tnd(credit.paid)}, reste ${tnd(credit.rest)}` : "tout est payé"], ["Pas encore livré", `${sum(shown, "waiting")} pièce(s)`, "pour une prochaine fois"], ["À compléter", blocked, "produit(s) sans prix d'achat ou prix vendu"]].map(([k, v, sub]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>
        ))}
      </div>
      <GridBar g={g} placeholder="Produit, bon, commande, client…" testid="closing-ready" />
      <div className="orders-bar">
        <label className="check"><input type="checkbox" checked={all} disabled={!cashable.length} onChange={() => setPicked(all ? new Set() : new Set(cashable.map((p) => p.id)))} data-testid="closing-all" />
          {chosen.length ? `${chosen.length} produit(s) · ${sum(chosen, "qty")} pièce(s) livrée(s) · ${tnd(sum(chosen, "amount"))} · bénéfice ${tnd(sum(chosen, "profit"))}` : "Tout cocher"}</label>
        <button className="btn btn-primary btn-sm" disabled={!chosen.length} onClick={() => setCashing(true)} data-testid="closing-open"><Banknote size={14} /> Encaisser</button>
      </div>
      <HiddenTicks n={products.filter((p) => canCash(p) && picked.has(p.id)).length - chosen.length} />
      {fixes.length > 0 && <div className="od-note mb-3" data-testid="closing-fixes">Corrections : {fixes.length} vente(s) déjà encaissée(s) ont changé ensuite (annulation, retour, prix). Elles ne sont pas dans les colonnes du tableau, mais seront retirées du prochain encaissement, pour {tnd(add(fixes, (c) => c.amount))} de ventes.</div>}
      <div className="panel overflow-x-auto" style={{ padding: 0, maxHeight: 520, overflowY: "auto" }}>
        <table className="table table-total" data-testid="closing-ready">
          <thead><tr><th></th><SortTh k="name" {...th}>Produit</SortTh><SortTh k="po" {...th}>Bon</SortTh><SortTh k="qty" right {...th}>Pièces vendues</SortTh><SortTh k="amount" right {...th}>Ventes</SortTh><SortTh k="cost" right {...th}>Achat</SortTh><SortTh k="profit" right {...th}>Bénéfice</SortTh><SortTh k="paid" right {...th}>Crédit encaissé</SortTh><SortTh k="rest" right {...th}>Crédit restant</SortTh><SortTh k="missing" number {...th}>Manque du client</SortTh></tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.id}>
                <td><input type="checkbox" className="order-check" disabled={!canCash(p)} title={p.blocked ? `Impossible d'encaisser : ${p.blocked}` : !canCash(p) ? "Impossible d'encaisser : le client n'a pas tout payé" : p.ready.unpaid > 0 ? "Seules les pièces payées par les clients seront encaissées" : undefined} checked={canCash(p) && picked.has(p.id)} onChange={() => toggle(p.id)} aria-label={`Cocher ${p.name}`} data-testid={`closing-pick-${p.id}`} /></td>
                <td><ProductLink id={p.id} onSaved={onChanged}>{p.name}</ProductLink><div className="meta">{[p.sku, p.brand].filter(Boolean).join(" · ")}</div>
                  {p.ready.corrections.map((c) => <div key={c.order_id} className="meta trend-bad" data-testid={`closing-fix-${p.id}`}>Correction {tnd(c.amount)} : {c.why}{c.closing && ` après la clôture ${c.closing}`}{c.number && <> · <OrderLink id={c.order_id} number={c.number} me={me} onChanged={onChanged} /></>}</div>)}</td><td className="meta">{p.purchase_order || "—"}{p.supplier && <div>{p.supplier}</div>}</td>
                <td className="mono text-right">{p.ready.all.qty}{p.ready.unpaid > 0 && <div className="meta trend-bad">dont {p.ready.unpaid} pas payé(s)</div>}{p.ready.waiting > 0 && <div className="meta">dont {p.ready.waiting} pas encore livré(s)</div>}</td><td className="mono text-right whitespace-nowrap">{tnd(p.ready.all.amount)}<div className="meta" title="Prix de vente de la fiche produit">fiche : {tnd(p.price)}</div></td>
                {p.blocked ? <td colSpan={2} className="meta text-right">{p.blocked}</td> : <><td className="mono text-right whitespace-nowrap">{tnd(costOf(p))}<div className="meta" title="Prix d'achat d'une pièce, de la fiche produit">{tnd(p.unit_cost)} / pièce</div></td><td className="mono text-right whitespace-nowrap">{tnd(p.ready.all.profit)}</td></>}
                {["paid", "rest"].map((k) => <td key={k} className="mono text-right whitespace-nowrap" data-testid={`closing-credit-${k}-${p.id}`}>{p.ready.credits.length ? p.ready.credits.map((c) => <div key={c.id}>{tnd(c[k])}<div className="meta">{k === "paid" ? `sur ${tnd(c.amount)}` : c.number}</div></div>) : "—"}</td>)}
                <td data-testid={`closing-debts-${p.id}`}>{p.ready.debts.map((d) => <div key={d.order_id} className="mb-1"><OrderLink id={d.order_id} number={d.number} me={me} onChanged={onChanged} /> <span className="meta">{d.client}</span><CreditLeft credit={d.credit} />{d.cash > 0 && <div className="meta trend-bad">Espèces pas encore encaissées : {tnd(d.cash)}</div>}</div>)}</td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={10} className="meta text-center" style={{ padding: 24 }}>{products.length ? "Aucun produit avec ces filtres." : "Tout est encaissé."}</td></tr>}
          </tbody>
          {shown.length > 0 && <tfoot data-testid="closing-ready-total"><tr><td colSpan={3}>Total · {shown.length} produit(s){blocked > 0 && <div className="meta">achat et bénéfice sans les {blocked} à compléter</div>}</td>
            <td className="mono text-right">{total(shown, "qty")}{sum(shown, "unpaid") > 0 && <div className="meta trend-bad">dont {sum(shown, "unpaid")} pas payé(s)</div>}{sum(shown, "waiting") > 0 && <div className="meta">dont {sum(shown, "waiting")} pas encore livré(s)</div>}</td><td className="mono text-right whitespace-nowrap">{tnd(total(shown, "amount"))}</td>
            <td className="mono text-right whitespace-nowrap">{tnd(add(clean, costOf))}</td><td className="mono text-right whitespace-nowrap">{tnd(total(clean, "profit"))}</td>{["paid", "rest"].map((k) => <td key={k} className="mono text-right whitespace-nowrap">{credit.n ? tnd(credit[k]) : "—"}{credit.n > 0 && k === "paid" && <div className="meta">sur {tnd(credit.amount)}</div>}</td>)}<td className="whitespace-nowrap">{due.orders > 0 && <>{tnd(due.total)}<div className="meta">dont crédit {tnd(due.credit)}</div></>}</td></tr></tfoot>}
        </table>
      </div>
      {cashing && <ClosingForm ids={chosen.map((p) => p.id)} onClose={() => setCashing(false)} onSaved={() => { setCashing(false); setPicked(new Set()); onChanged(); }} />}
    </section>
  );
}
