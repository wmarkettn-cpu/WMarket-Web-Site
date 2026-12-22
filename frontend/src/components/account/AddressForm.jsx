import { useState } from "react";
import { GOUVERNORATS } from "@/lib/api";
import LocalityPicker from "@/components/shop/LocalityPicker";

const EMPTY = { label: "", full_name: "", phone: "", gouvernorat: "Tunis", delegation: "", locality: "", postal_code: "", address: "", locality_id: null, is_default: false };

const Field = ({ label, children, wide }) => <div className={`field ${wide ? "sm:col-span-2" : ""}`}><label>{label}</label>{children}</div>;

// Shared by the address book (client space) and the checkout
export default function AddressForm({ initial, defaultName = "", onSubmit, onCancel, saving, submitLabel = "Enregistrer", showDefault = true }) {
  const [f, setF] = useState(() => ({ ...EMPTY, full_name: defaultName, ...initial }));
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value, ...(k === "gouvernorat" ? { locality_id: null } : {}) });
  // Choosing the carrier's locality fills the délégation and the ville with its names
  const pickLocality = (l) => setF({ ...f, locality_id: l ? l.locality_id : null, ...(l ? { delegation: l.delegation, locality: l.locality } : {}) });

  return (
    <form onSubmit={(e) => { e.preventDefault(); onSubmit(f); }} data-testid="address-form">
      <div className="grid sm:grid-cols-2 gap-x-4">
        <Field label="Nom de l'adresse (facultatif)"><input className="input" maxLength={40} placeholder="Maison, Travail…" value={f.label} onChange={set("label")} data-testid="address-label-input" /></Field>
        <Field label="Nom complet"><input className="input" required minLength={2} value={f.full_name} onChange={set("full_name")} data-testid="address-name-input" /></Field>
        <Field label="Téléphone"><input className="input" required pattern="[0-9+\s]{8,20}" title="8 chiffres au moins" placeholder="+216 20 000 000" value={f.phone} onChange={set("phone")} data-testid="address-phone-input" /></Field>
        <Field label="Gouvernorat">
          <select className="input" value={f.gouvernorat} onChange={set("gouvernorat")} data-testid="address-gouvernorat-select">
            {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
          </select>
        </Field>
        <div className="sm:col-span-2"><LocalityPicker gouvernorat={f.gouvernorat} value={f.locality_id} onChange={pickLocality} required testid="address-locality" /></div>
        <Field label="Délégation"><input className="input" required minLength={2} placeholder="La Soukra" value={f.delegation} onChange={set("delegation")} data-testid="address-delegation-input" /></Field>
        <Field label="Ville"><input className="input" required minLength={2} placeholder="Chotrana" value={f.locality} onChange={set("locality")} data-testid="address-locality-input" /></Field>
        <Field label="Code postal"><input className="input" required pattern="\d{4}" inputMode="numeric" maxLength={4} title="4 chiffres" placeholder="2036" value={f.postal_code} onChange={set("postal_code")} data-testid="address-postal-input" /></Field>
        <Field label="Adresse détaillée" wide><input className="input" required minLength={4} placeholder="Rue, numéro, immeuble, étage…" value={f.address} onChange={set("address")} data-testid="address-street-input" /></Field>
      </div>
      {showDefault && !initial?.is_default && (
        <label className="check mb-4"><input type="checkbox" checked={f.is_default} onChange={set("is_default")} data-testid="address-default-checkbox" /> Utiliser comme adresse par défaut</label>
      )}
      <div className="flex gap-3 justify-end flex-wrap">
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Annuler</button>}
        <button className="btn btn-primary" disabled={saving} data-testid="address-save-button">{saving ? "Enregistrement…" : submitLabel}</button>
      </div>
    </form>
  );
}
