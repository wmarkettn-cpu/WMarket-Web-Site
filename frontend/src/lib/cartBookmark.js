// « Copier le panier »: a bookmark the team clicks on the page of a shared cart, opened in its own browser.
// The site answers that browser as any visitor; the bookmark only copies the text already on the screen.
const MARK = "WMARKET-PANIER";

// Runs on the page of the other site: plain text, so that the build adds nothing around it.
// Everything below the suggestions title is left out: suggestions have prices too, and nobody asked for them.
const SOURCE = String.raw`(function(){
var titles=/^\s*(you may also like|you might also like|recommended for you|recommend(ed|ations)?|customers also (viewed|bought).*|vous aimerez (peut-[eê]tre )?aussi|vous pourriez (aussi|également) aimer|recommand[ée](s|ations)?( pour vous)?|tambi[ée]n te (puede|podr[ií]a) (gustar|interesar)|das k[öo]nnte (dir|ihnen) auch gefallen|potrebbe(ro)? (piacerti|interessarti) anche|قد يعجبك (أيضا|أيضًا|ايضا|ايضاً)|ربما يعجبك (أيضا|أيضًا))\s*$/im;
var read=function(){var t=document.body.innerText||"",m=titles.exec(t);return {cut:!!m,text:(m?t.slice(0,m.index):t).trim()}};
var top=window.scrollY,turn=0;
var manual=function(text){var a=document.createElement("textarea");a.value=text;a.style.cssText="position:fixed;top:0;left:0;z-index:2147483647";document.body.appendChild(a);a.select();var ok=false;try{ok=document.execCommand("copy")}catch(e){}a.remove();return ok};
var done=function(ok){alert(ok?"Panier copié. Retourne sur WMARKET et clique sur « Coller le panier copié ».":"La copie a été refusée par le navigateur. Clique une fois sur la page, puis recommence.")};
var finish=function(){window.scrollTo(0,top);var r=read();
if(!/\d[.,]\d|[€$£]\s?\d|\d\s?[€$£]/.test(r.text)){alert("WMARKET ne voit aucun article avec un prix dans ce panier. Si la page dit que les articles ne sont pas disponibles, choisis le pays du client sur le site (« Switch site »), puis recommence.");return}
var text="${MARK}\n"+location.href.slice(0,2000)+"\n"+r.text.slice(0,27000);
if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(function(){done(true)},function(){done(manual(text))})}else{done(manual(text))}};
var step=function(){if(turn++>=10||read().cut||window.scrollY+window.innerHeight>=document.documentElement.scrollHeight-5&&turn>2){finish();return}window.scrollBy(0,window.innerHeight);setTimeout(step,250)};
step()})()`;
export const COPY_CART = `javascript:${encodeURIComponent(SOURCE)}`;

/** What the bookmark copied: {url, text}, or null for any other text. */
export const copiedCart = (raw) => {
  const [mark, url, ...lines] = raw.trim().split(/\r?\n/);
  return mark === MARK && /^https?:\/\//.test(url || "") ? { url, text: lines.join("\n") } : null;
};
const group = (url) => url.match(/[?&]group_id=(\d+)/)?.[1];
/** Both links are known to be of different carts. A short link says nothing. */
export const otherCart = (a, b) => !!group(a) && !!group(b) && group(a) !== group(b);
