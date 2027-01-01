import { photoOf } from "@/lib/webCarts";

// « Copier le panier »: a bookmark the team, or the client on a computer, clicks on the page of a shared cart, opened in its own browser.
// The site answers that browser as any visitor; the bookmark only copies the text already on the screen.
const MARK = "WMARKET-PANIER";

// Runs on the page of the other site: plain text, so that the build adds nothing around it.
// Everything below the suggestions title is left out: suggestions have prices too, and nobody asked for them.
const SOURCE = String.raw`(function(){
var titles=/^\s*(you may also like|you might also like|recommended for you|recommend(ed|ations)?|customers also (viewed|bought).*|vous aimerez (peut-[eê]tre )?aussi|vous pourriez (aussi|également) aimer|recommand[ée](s|ations)?( pour vous)?|tambi[ée]n te (puede|podr[ií]a) (gustar|interesar)|das k[öo]nnte (dir|ihnen) auch gefallen|potrebbe(ro)? (piacerti|interessarti) anche|قد يعجبك (أيضا|أيضًا|ايضا|ايضاً)|ربما يعجبك (أيضا|أيضًا))\s*$/im;
var read=function(){var t=document.body.innerText||"",m=titles.exec(t);return {cut:!!m,text:(m?t.slice(0,m.index):t).trim()}};
var shein=/(^|\.)shein\./.test(location.hostname);
if(shein&&!/\/cart\/share/.test(location.pathname)){alert("Cette page n'est pas le panier partagé. Ouvre-le avec le bouton « Ouvrir le panier » de WMARKET, puis recommence.");return}
var one=function(e,q){var x=e.querySelector(q);return x?(x.textContent||"").replace(/\s+/g," ").trim():""};
var goods=function(){var sold=0,items=[];document.querySelectorAll(".bsc-cart-item-share__wrap").forEach(function(e){
var name=one(e,"[class*=goods-title__content]");if(!name)return;
if(one(e,"[class*=goods-img__sold-center]")){sold++;return}
var im=e.querySelector("[class*=goods-img__content] img"),src=im?im.getAttribute("data-src")||im.getAttribute("src")||"":"";
items.push({image:src.slice(0,500),name:name.slice(0,1000),option:one(e,"[class*=goods-sale-attr__text]"),price:one(e,"[class*=goods-price__sale-price]")})});
return {v:2,items:items,sold:sold,currency:String((window.gbCommonInfo||{}).currency||"")}};
var top=window.scrollY,turn=0;
var manual=function(text){var a=document.createElement("textarea");a.value=text;a.style.cssText="position:fixed;top:0;left:0;z-index:2147483647";document.body.appendChild(a);a.select();var ok=false;try{ok=document.execCommand("copy")}catch(e){}a.remove();return ok};
var done=function(ok){alert(ok?"Panier copié. Retourne sur WMARKET et clique sur « Coller le panier copié ».":"La copie a été refusée par le navigateur. Clique une fois sur la page, puis recommence.")};
var finish=function(){window.scrollTo(0,top);var r=read(),g=shein?goods():{items:[]};
if(g.items.length&&/^[A-Z]{3}$/.test(g.currency)){copy("${MARK}\n"+location.href.slice(0,2000)+"\nJSON "+JSON.stringify(g));return}
if(!/\d[.,]\d|[€$£]\s?\d|\d\s?[€$£]/.test(r.text)){alert("WMARKET ne voit aucun article avec un prix dans ce panier. Si la page dit que les articles ne sont pas disponibles, choisis le pays du panier sur le site (« Switch site »), puis recommence.");return}
copy("${MARK}\n"+location.href.slice(0,2000)+"\n"+r.text.slice(0,27000))};
var copy=function(text){if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(function(){done(true)},function(){done(manual(text))})}else{done(manual(text))}};
var step=function(){if(turn++>=10||read().cut||window.scrollY+window.innerHeight>=document.documentElement.scrollHeight-5&&turn>2){finish();return}window.scrollBy(0,window.innerHeight);setTimeout(step,250)};
step()})()`;
export const COPY_CART = `javascript:${encodeURIComponent(SOURCE)}`;

// « 1.234,56€ », « $12.50 »: the last mark is the decimal one, unless three digits follow it (some currencies do have three decimals).
const THREE = ["TND", "KWD", "BHD", "OMR", "JOD"];
const priceIn = (raw, currency) => {
  const s = raw.match(/\d[\d.,\s]*/)?.[0].replace(/[\s.,]+$/, "").replace(/\s/g, "") || "";
  const at = Math.max(s.lastIndexOf("."), s.lastIndexOf(",")), after = s.length - at - 1;
  const decimal = at >= 0 && (after !== 3 || THREE.includes(currency));
  return Number(decimal ? `${s.slice(0, at).replace(/[.,]/g, "")}.${s.slice(at + 1)}` : s.replace(/[.,]/g, "")) || null;
};
const shorten = (s, n) => (s.length <= n ? s : `${s.slice(0, n - 1).replace(/\s+\S*$/, "")}…`);
const foundIn = (line) => {
  try {
    const g = JSON.parse(line.slice(5));
    const items = g.items.map((i) => ({ name: shorten(String(i.name), 120), option: shorten(String(i.option || ""), 120), qty: 1, image: photoOf(i.image), price: priceIn(String(i.price || ""), g.currency) })).filter((i) => i.name.length >= 2);
    return items.length && /^[A-Z]{3}$/.test(g.currency) ? { items, currency: g.currency, sold: Number(g.sold) || 0, old: !g.v } : null;
  } catch { return null; }
};

/** What the bookmark copied: {url, found} when it knows the page (SHEIN; `found.old`: a bookmark saved before it copied the photos), {url, text} to be read by the AI, or null for any other text. */
export const copiedCart = (raw) => {
  const [mark, url, ...lines] = raw.trim().split(/\r?\n/);
  return mark === MARK && /^https?:\/\//.test(url || "") ? { url, found: lines[0]?.startsWith("JSON ") ? foundIn(lines[0]) : null, text: lines.join("\n") } : null;
};
// `shc` is the number of the share, in the short link as on the page; `group_id` changes at each opening.
const share = (url) => url.match(/[?&]shc=([\w-]+)/)?.[1];
/** Both links are known to be of different carts. */
export const otherCart = (a, b) => !!share(a) && !!share(b) && share(a) !== share(b);
