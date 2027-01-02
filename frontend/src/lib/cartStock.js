/** The cart against what the shop has now: sold-out articles leave it, quantities follow the stock left, prices are today's.
 *  `live`: { id: { price, stock } } for the ids asked; an asked id without an answer is no longer on sale.
 *  Lines added since the question was asked are left alone. */
export function syncCart(items, asked, live) {
  const left = {}, gone = [], reduced = [];
  const next = items.flatMap((i) => {
    if (!asked.includes(i.id)) return [i];
    const { stock = 0, price = i.price } = live[i.id] || {};
    const free = left[i.id] ?? stock; // the same product in two options shares one stock
    const qty = Math.min(i.qty, free);
    if (qty <= 0) { gone.push(i); return []; }
    left[i.id] = free - qty;
    if (qty < i.qty) reduced.push({ ...i, qty });
    return [qty === i.qty && price === i.price && stock === i.stock ? i : { ...i, qty, price, stock }];
  });
  const same = next.length === items.length && next.every((i, n) => i === items[n]);
  return { items: same ? items : next, gone, reduced };
}

/** What the client is told, or "" */
export function cartNotice({ gone, reduced }) {
  const names = (list) => [...new Set(list.map((i) => i.name))].join(", ");
  return [
    gone.length && `Épuisé, retiré de ton panier : ${names(gone)}`,
    reduced.length && `Quantité réduite au stock restant : ${names(reduced)}`,
  ].filter(Boolean).join(". ");
}
