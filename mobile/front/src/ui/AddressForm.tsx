import { useEffect, useMemo, useState } from 'react';
import { get, messageOf, useApi } from '@/lib/api';
import { GOUVERNORATS } from '@/lib/config';
import { validPhone } from '@/lib/format';
import type { Address, Locality } from '@/lib/types';
import { Btn, Check, Field, Select, T } from './kit';

const EMPTY = { label: '', full_name: '', phone: '', gouvernorat: 'Tunis', delegation: '', locality: '', postal_code: '', address: '', locality_id: null as number | null, is_default: false };

/** A delivery address, saved in the client's account (the same list as on the site). `onSaved` gets the whole list. */
export function AddressForm({ address, name = '', phone = '', onSaved }: { address?: Address; name?: string; phone?: string; onSaved: (all: Address[], id: string) => void }) {
  const api = useApi();
  const [f, setF] = useState({ ...EMPTY, full_name: name, phone, ...address });
  const [places, setPlaces] = useState<Locality[] | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof EMPTY) => (v: string | boolean) => { setF((old) => ({ ...old, [k]: v })); setError(''); };

  useEffect(() => {
    let live = true;
    setPlaces(null);
    get<{ items: Locality[] }>(`/localities?gouvernorat=${encodeURIComponent(f.gouvernorat)}`).then((r) => { if (live) setPlaces(r.items || []); }).catch(() => { if (live) setPlaces([]); });
    return () => { live = false; };
  }, [f.gouvernorat]);
  const options = useMemo(() => (places || []).map((p) => ({ value: String(p.locality_id), label: p.locality, hint: p.delegation })), [places]);

  const save = async () => {
    const problem = f.full_name.trim().length < 2 ? 'Saisis ton nom complet.' : !validPhone(f.phone) ? 'Saisis un numéro de téléphone valide (8 chiffres).'
      : places?.length && !f.locality_id ? 'Choisis ta localité.' : f.delegation.trim().length < 2 || f.locality.trim().length < 2 ? 'Saisis ta délégation et ta ville.'
        : !/^\d{4}$/.test(f.postal_code) ? 'Saisis les 4 chiffres du code postal.' : f.address.trim().length < 4 ? 'Saisis la rue, le numéro, l’étage…' : '';
    if (problem) return setError(problem);
    setBusy(true);
    const { label, full_name, phone: tel, gouvernorat, delegation, locality, postal_code, address: street, locality_id, is_default } = f;
    const body = { label, full_name: full_name.trim(), phone: tel.trim(), gouvernorat, delegation, locality, postal_code, address: street.trim(), locality_id, is_default };
    try {
      const all = await api<Address[]>(address ? 'PUT' : 'POST', address ? `/addresses/${address.id}` : '/addresses', body);
      const mine = address ? undefined : [...all].reverse().find((a) => a.address === body.address && a.postal_code === body.postal_code && a.full_name === body.full_name);
      onSaved(all, address?.id || mine?.id || all[0]?.id);
    } catch (e) { setError(messageOf(e)); } finally { setBusy(false); }
  };

  return (
    <>
      <Field label="Nom complet" value={f.full_name} onChangeText={set('full_name')} autoComplete="name" textContentType="name" maxLength={120} />
      <Field label="Téléphone" value={f.phone} onChangeText={set('phone')} keyboardType="phone-pad" autoComplete="tel" textContentType="telephoneNumber" placeholder="20 000 000" maxLength={20} />
      <Select label="Gouvernorat" value={f.gouvernorat} options={GOUVERNORATS.map((g) => ({ value: g, label: g }))} search
        onChange={(v) => { if (v !== f.gouvernorat) setF((old) => ({ ...old, gouvernorat: v, locality_id: null, delegation: '', locality: '' })); }} />
      {places === null ? <T kind="small" color="muted">Chargement des localités…</T> : places.length > 0
        ? <Select label="Localité" value={String(f.locality_id ?? '')} options={options} search placeholder="Choisis ta localité"
          onChange={(v) => { const p = places.find((x) => String(x.locality_id) === v); if (p) setF((old) => ({ ...old, locality_id: p.locality_id, locality: p.locality, delegation: p.delegation })); setError(''); }} />
        : <><Field label="Délégation" value={f.delegation} onChangeText={set('delegation')} maxLength={80} /><Field label="Ville" value={f.locality} onChangeText={set('locality')} maxLength={80} /></>}
      <Field label="Code postal" value={f.postal_code} onChangeText={(v) => set('postal_code')(v.replace(/\D/g, ''))} keyboardType="number-pad" maxLength={4} autoComplete="postal-code" textContentType="postalCode" />
      <Field label="Adresse" value={f.address} onChangeText={set('address')} placeholder="Rue, numéro, immeuble, étage…" maxLength={300} autoComplete="street-address" textContentType="fullStreetAddress" />
      <Field label="Nom de l’adresse (facultatif)" value={f.label} onChangeText={set('label')} placeholder="Maison, travail…" maxLength={40} />
      {address && !address.is_default && <Check label="Utiliser cette adresse par défaut" checked={f.is_default} onChange={set('is_default')} />}
      {!!error && <T color="danger">{error}</T>}
      <Btn title="Enregistrer l’adresse" onPress={save} busy={busy} />
    </>
  );
}
