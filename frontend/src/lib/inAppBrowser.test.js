import { externalBrowserUrl, isInAppBrowser } from "./inAppBrowser";

const INSTAGRAM_ANDROID = "Mozilla/5.0 (Linux; Android 10; K; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.0.0 Mobile Safari/537.36 Instagram 460.0.0.45.74 Android (37/17)";
const FACEBOOK_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/21F90 [FBAN/FBIOS;FBAV/500.0]";
const CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36";
const SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1";
const HOME_SCREEN_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148";
const PAGE = "https://www.wmarket.tn/sign-up?redirect_url=%2Fcommande";

test("social apps are recognised, real browsers and the home screen shortcut are not", () => {
  expect([INSTAGRAM_ANDROID, FACEBOOK_IPHONE].map((ua) => isInAppBrowser(ua))).toEqual([true, true]);
  expect([CHROME_ANDROID, SAFARI_IPHONE, HOME_SCREEN_IPHONE].map((ua) => isInAppBrowser(ua))).toEqual([false, false, false]);
});

test("the link keeps the page and where to go after signing in", () => {
  expect(externalBrowserUrl(PAGE, INSTAGRAM_ANDROID)).toBe("intent://www.wmarket.tn/sign-up?redirect_url=%2Fcommande#Intent;scheme=https;end");
  expect(externalBrowserUrl(PAGE, FACEBOOK_IPHONE)).toBe("x-safari-https://www.wmarket.tn/sign-up?redirect_url=%2Fcommande");
  expect(externalBrowserUrl(PAGE, FACEBOOK_IPHONE.replace("17_5", "16_4"))).toBeNull();
});
