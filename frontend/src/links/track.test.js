import { isSafeUrl, sourceOf } from "./track";

jest.mock("@/lib/analytics", () => ({ trackLinkClick: () => {} }), { virtual: true });

test.each([
  ["?qr", "", "qr"],
  ["?qr=&fbclid=x", "https://l.facebook.com/", "qr"],
  ["?utm_source=flyer", "", "flyer"],
  ["", "", "direct"],
  ["", "https://l.instagram.com/?u=x", "instagram"],
  ["", "https://www.google.com/", "google"],
  ["", "https://www.wmarket.tn/", "direct"],
  ["", "https://notfacebook.tn/", "autre-site"],
])("source of %s from %s", (search, referrer, expected) => {
  expect(sourceOf(search, referrer)).toBe(expected);
});

test("only addresses a visitor can open safely", () => {
  expect(["https://wa.me/21626500936", "tel:+21626500936", "mailto:a@b.tn"].every(isSafeUrl)).toBe(true);
  expect(["javascript:alert(1)", " javascript:alert(1)", "data:text/html,x", "http://a.tn", "", undefined].some(isSafeUrl)).toBe(false);
});
