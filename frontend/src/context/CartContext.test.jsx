import { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "axios";
import { toast } from "sonner";
import { CartProvider, useCart } from "./CartContext";

jest.mock("axios", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { warning: jest.fn() } }));
jest.mock("@/lib/api", () => ({ API: "/api" }), { virtual: true });
jest.mock("@/lib/analytics", () => ({ trackAddToCart: () => {} }), { virtual: true });
jest.mock("@/lib/cartStock", () => jest.requireActual("../lib/cartStock"), { virtual: true });

global.IS_REACT_ACT_ENVIRONMENT = true;
const line = (id) => ({ id, name: id, option: "", price: 10, stock: 1, qty: 1 });
let cart, root;
const Probe = () => { cart = useCart(); return null; };
const show = async (answer) => {
  localStorage.setItem("wmarket_cart", JSON.stringify([line("a"), line("b")]));
  axios.get.mockImplementation(answer);
  root = createRoot(document.createElement("div"));
  await act(async () => { root.render(<CartProvider><Probe /></CartProvider>); });
};
beforeEach(() => jest.clearAllMocks());
afterEach(() => act(async () => root.unmount()));

test("an article sold to somebody else leaves the saved cart, and the client is told", async () => {
  await show(async () => ({ data: { a: { price: 10, stock: 0 }, b: { price: 10, stock: 1 } } }));
  expect(axios.get).toHaveBeenCalledWith("/api/cart?id=a&id=b");
  expect(cart.items.map((i) => i.id)).toEqual(["b"]);
  expect(JSON.parse(localStorage.getItem("wmarket_cart")).map((i) => i.id)).toEqual(["b"]);
  expect(toast.warning.mock.calls[0][0]).toContain("a");
});

test("it leaves too while the page stays open", async () => {
  jest.useFakeTimers();
  await show(async () => ({ data: { a: { price: 10, stock: 1 }, b: { price: 10, stock: 1 } } }));
  expect(cart.count).toBe(2);
  axios.get.mockImplementation(async () => ({ data: { a: { price: 10, stock: 1 }, b: { price: 10, stock: 0 } } }));
  await act(async () => { jest.advanceTimersByTime(61000); });
  expect(cart.items.map((i) => i.id)).toEqual(["a"]);
  jest.useRealTimers();
});

test("without an answer of the shop the cart is kept", async () => {
  await show(async () => { throw new Error("network"); });
  expect(cart.count).toBe(2);
});
