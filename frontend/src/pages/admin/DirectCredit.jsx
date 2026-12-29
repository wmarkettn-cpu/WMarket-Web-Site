import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Check } from "lucide-react";
import { useAuthedApi, apiError, tnd, PAYMENT_LABELS } from "@/lib/api";
import { CREDITS_URL as URL, Tell } from "@/pages/admin/CreditDetail";
import CreditPlan, { milli, newPlan, planBody } from "@/pages/admin/CreditPlan";

/** Search among the client files, and the accounts of the site that have no file yet. */
function ClientSearch({ onPick }) {
  const api = useAuthedApi();
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);
  useEffect(() => {
    if (q.trim().length < 2) { setFound(null); return undefined; }
    let on = true;
    const t = setTimeout(() => Promise.all([api("get", `${URL}/clients`, undefined, { params: { q } }), api("get", `${URL}/accounts`, undefined, { params: { q } })])
      .then(([files, accounts]) => on && setFound([...files.slice(0, 10), ...accounts])).catch((e) => on && toast.error(apiError(e))), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, q]);
  return (
    <div className="field">
      <label htmlFor="direct-client">Client</label>
      <input id="direct-client" className="input" autoFocus placeholder="Nom, téléphone ou e-mail…" maxLength={80} value={q} onChange={(e) => setQ(e.target.value)} data-testid="direct-client-search" />
      {found?.map((c) => (
        <div key={c.id || c.user_id} className="line items-center">
          <span>{c.name || "Sans nom"} <span className="meta">{[c.phone, c.email, c.balance > 0 && `doit ${tnd(c.balance)}`].filter(Boolean).join(" · ")}</span></span>
          {c.blocked ? <span className="status risk-high">Bloqué</span> : <button type="button" className="btn btn-ghost btn-sm" onClick={() => onPick(c)} data-testid="direct-client-pick">Choisir</button>}
        </div>
      ))}
      {found?.length === 0 && <div className="meta mt-2">Aucun client trouvé. Crée d'abord sa fiche dans « Fiches clients ».</div>}
    </div>
  );
}

/** A credit without order: an existing client, and an article that is not on the site. */
export default function DirectCredit({ client: initial, defaultLimit, onCreated }) {
  const api = useAuthedApi();
  const [client, setClient] = useState(initial || null); // a file, or an account without one (no `id`)
  const [f, setF] = useState({ article: "", amount: "", advance: "", method: "especes", note: "" });
  const [plan, setPlan] = useState({ ...newPlan(0, "libre"), installments: [] });
  const [tell, setTell] = useState(true);
  const [override, setOverride] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const setWho = (k) => (e) => setClient({ ...client, [k]: e.target.value });
  const left = (milli(f.amount) - milli(f.advance)) / 1000;
  const limit = client?.effective_limit !== undefined ? client.effective_limit : client?.limit !== undefined ? client.limit : defaultLimit;
  const owed = client?.balance || 0;
  const over = limit !== null && milli(owed) + milli(left) > milli(limit);
  const body = planBody(plan, left);
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      let id = client.id;
      if (!id) {
        const file = await api("post", `${URL}/clients`, { name: client.name, phone: client.phone, email: client.email || "", user_id: client.user_id });
        id = file.id;
        setClient({ ...client, id }); // if the credit is refused, the next try uses this file
      }
      const c = await api("post", `${URL}/direct`, { ...body, client_id: id, article: f.article, amount: Number(f.amount), advance: Number(f.advance || 0), method: f.method, note: f.note, override, notify: tell });
      toast.success(`Crédit ${c.number} créé`);
      onCreated(c.id);
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  if (!client) return <ClientSearch onPick={setClient} />;
  return (
    <form onSubmit={save} data-testid="direct-credit">
      <div className="od-box mb-4">
        <div className="flex justify-between items-center gap-2">
          <span><b>{client.name || client.email}</b> <span className="meta">{client.phone}{owed > 0 && ` · doit déjà ${tnd(owed)}`}</span></span>
          {!initial && <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setClient(null); setOverride(false); }}>Changer</button>}
        </div>
        {!client.id && <div className="grid sm:grid-cols-2 gap-x-3 mt-3">
          <div className="field"><label htmlFor="direct-name">Nom complet</label><input id="direct-name" className="input" required minLength={2} maxLength={120} value={client.name || ""} onChange={setWho("name")} /></div>
          <div className="field"><label htmlFor="direct-phone">Téléphone</label><input id="direct-phone" className="input" type="tel" required pattern="[0-9+ ]{8,20}" value={client.phone || ""} onChange={setWho("phone")} data-testid="direct-phone" /></div>
          <span className="meta sm:col-span-2">Ce compte n'a pas encore de fiche : elle sera créée avec le crédit.</span>
        </div>}
      </div>
      <div className="field"><label htmlFor="direct-article">Article vendu</label><input id="direct-article" className="input" required minLength={2} maxLength={300} placeholder="Ex. : Montre homme noire" value={f.article} onChange={set("article")} data-testid="direct-article" />
        <span className="meta">Texte libre : l'article n'est pas ajouté au catalogue. Ni le stock ni les bénéfices ne changent.</span></div>
      <div className="grid sm:grid-cols-3 gap-x-3">
        <div className="field"><label htmlFor="direct-amount">Prix (DT)</label><input id="direct-amount" className="input" type="number" min={0.001} max={1000000} step="0.001" required value={f.amount} onChange={set("amount")} data-testid="direct-amount" /></div>
        <div className="field"><label htmlFor="direct-advance">Avance reçue (DT)</label><input id="direct-advance" className="input" type="number" min={0} step="0.001" placeholder="0" value={f.advance} onChange={set("advance")} data-testid="direct-advance" /></div>
        <div className="field"><label htmlFor="direct-method">Payée par</label><select id="direct-method" className="input" disabled={!milli(f.advance)} value={f.method} onChange={set("method")}>{Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
      </div>
      {milli(f.amount) > 0 && (left > 0 ? <>
        <div className="line mb-3"><span>Reste à payer à crédit</span><b data-testid="direct-left">{tnd(left)}</b></div>
        <CreditPlan total={left} plan={plan} setPlan={setPlan} />
      </> : <div className="od-note mb-3">L'avance doit être inférieure au prix : il ne reste rien à payer à crédit.</div>)}
      <div className="field mt-3"><label htmlFor="direct-note">Note interne</label><input id="direct-note" className="input" maxLength={500} value={f.note} onChange={set("note")} /></div>
      {over && left > 0 && <label className="check od-note mb-3" style={{ display: "flex" }}><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} data-testid="direct-override" /> Plafond de {tnd(limit)} dépassé ({tnd(owed)} déjà dus). Accorder quand même.</label>}
      <Tell value={tell} onChange={setTell} />
      <button className="btn btn-primary w-full" disabled={busy || left <= 0 || !body || (over && !override)} data-testid="direct-save"><Check size={14} /> Créer le crédit</button>
    </form>
  );
}
