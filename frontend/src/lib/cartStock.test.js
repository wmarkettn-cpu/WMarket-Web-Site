import { syncCart, cartNotice } from "./cartStock";

const line = (id, qty = 1, more = {}) => ({ id, name: id, option: "", price: 10, stock: 5, qty, ...more });

test("sold-out and withdrawn articles leave the cart, the others stay", () => {
  const r = syncCart([line("a"), line("b"), line("c")], ["a", "b", "c"], { a: { price: 10, stock: 0 }, b: { price: 10, stock: 5 } });
  expect(r.items.map((i) => i.id)).toEqual(["b"]);
  expect(cartNotice(r)).toBe("Épuisé, retiré de ton panier : a, c");
});

test("quantity and price follow the shop", () => {
  const r = syncCart([line("a", 3)], ["a"], { a: { price: 8, stock: 2 } });
  expect(r.items[0]).toMatchObject({ qty: 2, price: 8, stock: 2 });
  expect(cartNotice(r)).toBe("Quantité réduite au stock restant : a");
});

test("two options of one product share its stock", () => {
  const r = syncCart([line("a", 1, { option: "M" }), line("a", 1, { option: "L" })], ["a"], { a: { price: 10, stock: 1 } });
  expect(r.items.map((i) => i.option)).toEqual(["M"]);
});

test("nothing changed: same list, no message; a line added meanwhile is left alone", () => {
  const items = [line("a"), line("new")];
  const r = syncCart(items, ["a"], { a: { price: 10, stock: 5 } });
  expect(r.items).toBe(items);
  expect(cartNotice(r)).toBe("");
});
