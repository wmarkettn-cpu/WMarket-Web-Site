import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { MapPin, Pencil, Plus, Trash2 } from "lucide-react";
import { useAuthedApi, apiError, tnd, GOUVERNORATS, FREE_DELIVERY_FROM } from "@/lib/api";
import LocalityPicker from "@/components/shop/LocalityPicker";

const URL = "/admin/settings/pickup";
const BLANK = { name: "", gouvernorat: "Nabeul", address: "", fee: "", phone: "", hours: "", delegation: "", locality: "", locality_id: null, active: true };

const Text = ({ id, label, value, onChange, ...props }) => (
  <div className="field"><label htmlFor={id}>{label}</label><input id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)} data-testid={id} {...props} /></div>
);
const Region = ({ id, value, onChange }) => (
  <div className="field"><label htmlFor={id}>Gouvernorat</label>
    <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)} data-testid={id}>{GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}</select></div>
);

function ShopForm({ shop, save, busy }) {
  const [f, setF] = useState(shop);
  const set = (k) => (v) => setF({ ...f, [k]: v });
  return (
    <form className="panel mb-4" style={{ padding: 16 }} onSubmit={(e) => { e.preventDefault(); save("put", "/shop", f, "Retrait en boutique enregistré"); }} data-testid="pickup-shop">
      <label className="check mb-3"><input type="checkbox" checked={f.enabled} onChange={(e) => set("enabled")(e.target.checked)} data-testid="pickup-shop-enabled" /> <b>Retrait en boutique</b> <span className="meta">(toujours sans frais)</span></label>
      <div className="grid sm:grid-cols-2 gap-x-4">
        <Text id="pickup-shop-address" label="Adresse de la boutique" required minLength={4} maxLength={200} value={f.address} onChange={set("address")} />
        <Region id="pickup-shop-region" value={f.gouvernorat} onChange={set("gouvernorat")} />
        <Text id="pickup-shop-hours" label="Horaires" maxLength={200} placeholder="Ex. : lundi à samedi, 9h à 19h" value={f.hours} onChange={set("hours")} />
        <Text id="pickup-shop-phone" label="Téléphone" maxLength={30} value={f.phone} onChange={set("phone")} />
      </div>
      <button className="btn btn-primary btn-sm" disabled={busy} data-testid="pickup-shop-save">Enregistrer</button>
    </form>
  );
}

function RelayForm({ relay, save, busy, onClose }) {
  const [f, setF] = useState(relay);
  const set = (k) => (v) => setF({ ...f, [k]: v });
  const { id, ...values } = f;
  const submit = async (e) => {
    e.preventDefault();
    const body = { ...values, fee: Number(f.fee) };
    if (await save(id ? "put" : "post", id ? `/relays/${id}` : "/relays", body, id ? "Point relais modifié" : "Point relais ajouté")) onClose();
  };
  return (
    <form className="od-box mb-4" onSubmit={submit} data-testid="relay-form">
      <div className="grid sm:grid-cols-2 gap-x-4">
        <Text id="relay-name" label="Nom du point relais" required minLength={2} maxLength={80} value={f.name} onChange={set("name")} />
        <Region id="relay-region" value={f.gouvernorat} onChange={(g) => setF({ ...f, gouvernorat: g, delegation: "", locality: "", locality_id: null })} />
        <Text id="relay-address" label="Adresse" required minLength={4} maxLength={200} value={f.address} onChange={set("address")} />
        <Text id="relay-fee" label="Montant de la livraison (DT)" type="number" min={0} max={1000} step="0.001" required value={f.fee} onChange={set("fee")} />
        <Text id="relay-hours" label="Horaires" maxLength={200} value={f.hours} onChange={set("hours")} />
        <Text id="relay-phone" label="Téléphone" maxLength={30} value={f.phone} onChange={set("phone")} />
      </div>
      <LocalityPicker gouvernorat={f.gouvernorat} value={f.locality_id} label="Localité First Delivery (si le transporteur y dépose les colis)" testid="relay-locality"
        onChange={(l) => setF({ ...f, locality_id: l ? l.locality_id : null, delegation: l ? l.delegation : "", locality: l ? l.locality : "" })} />
      <label className="check mb-3"><input type="checkbox" checked={f.active} onChange={(e) => set("active")(e.target.checked)} data-testid="relay-active" /> Proposer ce point relais</label>
      <button className="btn btn-primary btn-sm mr-2" disabled={busy} data-testid="relay-save">Enregistrer</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Annuler</button>
    </form>
  );
}

/** Where a client can collect an order: the shop, and the relay points of each gouvernorat with their fee. */
export default function PickupSettings() {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(null);
  const load = useCallback(() => {
    setFailed("");
    return api("get", "/admin/orders/pickup-points").then(setData).catch((e) => setFailed(apiError(e, "Chargement impossible")));
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const save = async (method, path, body, done) => {
    setBusy(true);
    try {
      setData(await api(method, `${URL}${path}`, body));
      toast.success(done);
      return true;
    } catch (e) { toast.error(apiError(e, "Enregistrement impossible")); return false; }
    finally { setBusy(false); }
  };
  const remove = (r) => window.confirm(`Supprimer le point relais « ${r.name} » ? Les commandes déjà passées ne changent pas.`)
    && save("delete", `/relays/${r.id}`, undefined, "Point relais supprimé");

  return (
    <section className="settings-section" data-testid="settings-pickup">
      <h2 className="flex items-center gap-2"><MapPin size={20} className="y" /> Retrait et points relais</h2>
      <p>Proposés aux clients au moment de commander, et dans « Nouvelle commande ». Un point relais n'apparaît que pour les clients de son gouvernorat ; sans point relais actif, l'option est masquée. Comme pour la livraison, le point relais est gratuit dès {FREE_DELIVERY_FROM} DT d'articles.</p>
      {failed && <div className="empty">{failed} <button className="btn btn-ghost btn-sm" onClick={load}>Réessayer</button></div>}
      {!data && !failed && <div className="empty">Chargement…</div>}
      {data && <>
        <ShopForm shop={data.shop} save={save} busy={busy} />
        {editing ? <RelayForm key={editing.id || "new"} relay={editing} save={save} busy={busy} onClose={() => setEditing(null)} />
          : <button className="btn btn-ghost btn-sm mb-3" onClick={() => setEditing(BLANK)} data-testid="relay-add"><Plus size={14} /> Ajouter un point relais</button>}
        <div className="panel overflow-x-auto" style={{ padding: 0 }}>
          <table className="table">
            <thead><tr><th>Gouvernorat</th><th>Point relais</th><th className="text-right">Livraison</th><th>État</th><th></th></tr></thead>
            <tbody>
              {data.relays.map((r) => (
                <tr key={r.id} data-testid={`relay-${r.id}`}>
                  <td>{r.gouvernorat}</td>
                  <td><b>{r.name}</b><div className="meta">{[r.address, r.hours, r.phone].filter(Boolean).join(" · ")}</div></td>
                  <td className="mono text-right whitespace-nowrap">{r.fee ? tnd(r.fee) : "Gratuit"}</td>
                  <td><span className={`notif-chip ${r.active ? "ok" : "ko"}`}>{r.active ? "proposé" : "masqué"}</span></td>
                  <td className="text-right whitespace-nowrap">
                    <button className="icon-btn sm mr-1" disabled={busy} onClick={() => setEditing(r)} title={`Modifier ${r.name}`}><Pencil size={13} /></button>
                    <button className="icon-btn sm" disabled={busy} onClick={() => remove(r)} title={`Supprimer ${r.name}`}><Trash2 size={13} /></button></td>
                </tr>
              ))}
              {!data.relays.length && <tr><td colSpan={5} className="meta text-center" style={{ padding: 24 }}>Aucun point relais.</td></tr>}
            </tbody>
          </table>
        </div>
      </>}
    </section>
  );
}
