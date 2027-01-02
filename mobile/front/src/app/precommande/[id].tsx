import { router, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { View } from 'react-native';
import { get, messageOf, useApi, useLoad } from '@/lib/api';
import { GOUVERNORATS } from '@/lib/config';
import { tnd, validPhone } from '@/lib/format';
import type { Address, Me, Product } from '@/lib/types';
import { Btn, Failed, Field, goBack, Loading, Page, Photo, s, Select, T } from '@/ui/kit';
import { SignedIn } from '@/ui/SignedIn';
import { useToast } from '@/ui/Toast';

function Form() {
  const { id, option: wanted } = useLocalSearchParams<{ id: string; option?: string }>();
  const api = useApi();
  const toast = useToast();
  const [f, setF] = useState({ option: wanted || '', full_name: '', phone: '', city: 'Tunis', note: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const { data, error: failed, reload } = useLoad(useCallback(async () => {
    const [p, me, list] = await Promise.all([get<{ product: Product }>(`/products/${encodeURIComponent(id)}`), api<Me>('GET', '/me'), api<Address[]>('GET', '/addresses')]);
    return { p: p.product, me, home: list[0] };
  }, [api, id]));
  useEffect(() => { if (data) setF((o) => ({ ...o, full_name: o.full_name || data.home?.full_name || data.me.name, phone: o.phone || data.me.phone || data.home?.phone || '', city: data.home?.gouvernorat || o.city })); }, [data]);
  if (!data) return failed ? <Failed text={failed} retry={reload} /> : <Loading />;
  const set = (k: keyof typeof f) => (v: string) => { setF((o) => ({ ...o, [k]: v })); setError(''); };
  const send = async () => {
    const problem = data.p.options.length && !f.option.trim() ? 'Indique la taille souhaitée.' : f.full_name.trim().length < 2 ? 'Saisis ton nom complet.' : !validPhone(f.phone) ? 'Saisis un numéro de téléphone valide (8 chiffres).' : '';
    if (problem) return setError(problem);
    setBusy(true);
    try {
      await api('POST', '/preorders', { product_id: id, option: f.option.trim(), qty: 1, customer: { full_name: f.full_name.trim(), phone: f.phone.trim(), city: f.city }, note: f.note.trim() });
      toast('Précommande envoyée'); goBack(); router.push('/precommandes');
    } catch (e) { setError(messageOf(e)); } finally { setBusy(false); }
  };
  return (
    <Page>
      <View style={[s.row, { gap: 12 }]}><Photo size={200} src={data.p.images?.[0]} style={{ width: 60, height: 70, borderRadius: 8 }} /><View style={{ flex: 1 }}><T kind="bold">{data.p.name}</T><T color="muted">{tnd(data.p.price)} · épuisé</T></View></View>
      <T color="soft">Nous t’appelons dès que l’article est disponible. Tu ne paies rien maintenant.</T>
      <Field label={data.p.category === 'chaussures' ? 'Pointure' : 'Taille, couleur…'} value={f.option} onChangeText={set('option')} maxLength={80} />
      <Field label="Nom complet" value={f.full_name} onChangeText={set('full_name')} autoComplete="name" maxLength={120} />
      <Field label="Téléphone" value={f.phone} onChangeText={set('phone')} keyboardType="phone-pad" autoComplete="tel" maxLength={20} />
      <Select label="Gouvernorat" value={f.city} options={GOUVERNORATS.map((g) => ({ value: g, label: g }))} onChange={set('city')} search />
      <Field label="Note (facultatif)" value={f.note} onChangeText={set('note')} multiline maxLength={1000} />
      {!!error && <T color="danger">{error}</T>}
      <Btn title="Envoyer ma précommande" onPress={send} busy={busy} />
    </Page>
  );
}
export default function PreorderScreen() { return <SignedIn><Form /></SignedIn>; }
