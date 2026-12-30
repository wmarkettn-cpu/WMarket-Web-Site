// Instagram, Facebook, Messenger and TikTok open links in their own browser, where Google refuses to sign people in.
const IN_APP = /Instagram|FBAN|FBAV|FB_IAB|Messenger|musical_ly|BytedanceWebview|TikTok|Snapchat|; wv\)/i;

export const isInAppBrowser = (ua = navigator.userAgent) => IN_APP.test(ua);

/** A link that opens `href` in the phone's real browser, or null where there is none (older iPhones, computers). */
export function externalBrowserUrl(href, ua = navigator.userAgent) {
  const url = new URL(href);
  const rest = url.host + url.pathname + url.search;
  if (/Android/i.test(ua)) return `intent://${rest}#Intent;scheme=${url.protocol.slice(0, -1)};end`;
  const ios = ua.match(/(?:iPhone|iPad).*? OS (\d+)_/);
  return ios && Number(ios[1]) >= 17 ? `x-safari-${url.protocol}//${rest}` : null;
}
