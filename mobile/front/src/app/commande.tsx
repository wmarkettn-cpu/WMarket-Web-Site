import { useUser } from '@clerk/expo';
import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { messageOf, useApi } from '@/lib/api';
import { useCart } from '@/lib/cart';
import { addressLine, deliveryFor, mayAskCredit, pts, tnd, validPhone } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { Address, Credits, Customer, Loyalty, Me, Order, Places } from '@/lib/types';
import { AddressForm } from '@/ui/AddressForm';
import { Btn, Card, Check, Empty, Failed, Field, Line, Loading, Option, Page, Photo, Pill, s, Sheet, T } from '@/ui/kit';
import { ScrollView } from 'react-native';
import { SignedIn } from '@/ui/SignedIn';

const STEPS = ['Livraison', 'Paiement', 'Confirmation'];
type Promo = { code: string; discount: number; subtotal: number };

function Steps({ step }: { step: number }) {
  const c = useColors();
  return (
    <View style={{ flexDirection: 'row', gap: 8 }} accessible accessibilityLabel={`Étape ${step + 1} sur 3 : ${STEPS[step]}`}>
      {STEPS.map((x, i) => <View key={x} style={{ flex: 1, gap: 6 }}><View style={{ height: 4, borderRadius: 2, backgroundColor: i <= step ? c.accent : c.border }} /><T kind="small" color={i === step ? undefined : 'muted'}>{x}</T></View>)}
    </View>
  );
}

function Checkout() {
  const api = useApi();
  const { user } = useUser();
  const { items, subtotal, clear, refresh, blocked } = useCart();
  const [step, setStep] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);

  const [me, setMe] = useState<Me | null>(null);
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [places, setPlaces] = useState<Places>({ shop: null, relays: [] });
  const [loyalty, setLoyalty] = useState<Loyalty | null>(null);
  const [credit, setCredit] = useState<Pick<Credits, 'open' | 'areas' | 'splits' | 'split_min'>>({ open: false, areas: [], splits: [], split_min: 0 });

  const [way, setWay] = useState('domicile'); // domicile | boutique | the id of a relay point
  const [addressId, setAddressId] = useState('');
  const [adding, setAdding] = useState(false);
  const [contact, setContact] = useState({ full_name: '', phone: '' });
  const [onCredit, setOnCredit] = useState(false);
  const [split, setSplit] = useState<number | null>(null);
  const [message, setMessage] = useState('');
  const [tierId, setTierId] = useState('');
  const [code, setCode] = useState('');
  const [promo, setPromo] = useState<Promo | null>(null);
  const [note, setNote] = useState('');
  const [whatsapp, setWhatsapp] = useState(false); // explicit consent: never ticked in advance

  const load = async () => {
    setFailed('');
    try {
      const [who, list] = await Promise.all([api<Me>('GET', '/me'), api<Address[]>('GET', '/addresses')]);
      setMe(who); setAddresses(list); setAddressId(list[0]?.id || '');
      setContact({ full_name: list[0]?.full_name || who.name || user?.fullName || '', phone: who.phone || list[0]?.phone || '' });
      // Without these the order is still possible: delivered at home, paid in cash
      await Promise.all([api<Places>('GET', '/pickup-points').then(setPlaces).catch(() => {}), api<Loyalty>('GET', '/loyalty/me').then(setLoyalty).catch(() => {}),
        api<Credits>('GET', '/credits/me').then(setCredit).catch(() => {}), refresh().catch(() => {})]);
      setLoaded(true);
    } catch (e) { setFailed(messageOf(e)); }
  };
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!items.length) return <Empty icon="bag-outline" title="Ton panier est vide" action="Voir la boutique" onAction={() => router.navigate('/boutique')} />;
  if (!loaded) return failed ? <Failed text={failed} retry={load} /> : <Loading />;
  if (me?.blocked) return <Empty icon="alert-circle-outline" title="Compte suspendu" text={me.blocked_reason || 'Contacte WMARKET pour en savoir plus.'} />;

  const relay = places.relays.find((r) => r.id === way);
  const shop = way === 'boutique' ? places.shop : null;
  const home = !relay && !shop;
  const address = addresses.find((a) => a.id === addressId);
  const customer: Customer | null = home
    ? address ? { full_name: address.full_name, phone: address.phone, city: address.gouvernorat, delegation: address.delegation, locality: address.locality, postal_code: address.postal_code, address: address.address, locality_id: address.locality_id } : null
    : { ...contact, city: (relay || shop)!.gouvernorat, address: '' };

  const delivery = shop ? 0 : deliveryFor(subtotal, relay?.fee);
  const tier = loyalty?.tiers.find((t) => t.id === tierId && t.affordable && t.value <= subtotal);
  const offer = !tier && promo && promo.subtotal === subtotal ? promo : null; // the cart changed: to check again
  const discount = tier?.value || offer?.discount || 0;
  const total = subtotal + delivery - discount;
  const creditOpen = mayAskCredit(credit, relay ? { ...relay, city: relay.gouvernorat } : customer || {}, shop ? 'boutique' : undefined);
  const asking = creditOpen && onCredit;
  const splits = total >= credit.split_min ? credit.splits || [] : [];
  const times = split && splits.includes(split) ? split : null;
  const where = home ? 'à la livraison' : 'au retrait';

  const next = () => {
    const problem = step !== 0 ? (step === 1 && code.trim() && !offer && !tier ? 'Applique ton code promo, ou efface-le.' : '')
      : home ? (address ? '' : 'Ajoute ton adresse de livraison.')
        : contact.full_name.trim().length < 2 ? 'Saisis ton nom complet.' : !validPhone(contact.phone) ? 'Saisis un numéro de téléphone valide (8 chiffres).' : '';
    setError(problem);
    if (!problem) setStep(step + 1);
  };
  const back = () => { setError(''); setStep(step - 1); };

  const applyCode = async () => {
    setBusy(true); setError('');
    try { setPromo(await api<Promo>('POST', '/promos/check', { code: code.trim(), items: items.map((i) => ({ product_id: i.id, qty: i.qty, option: i.option })) })); setTierId(''); }
    catch (e) { setPromo(null); setError(messageOf(e, 'Code promo refusé')); } finally { setBusy(false); }
  };

  const order = async () => {
    if (sending.current || !customer) return; // one tap, one order
    sending.current = true;
    setBusy(true); setError('');
    try {
      const o = await api<Order>('POST', '/orders', {
        items: items.map((i) => ({ product_id: i.id, qty: i.qty, option: i.option })), customer: { ...customer, note: note.trim() },
        delivery: shop ? 'boutique' : relay ? 'relais' : 'domicile', relay_id: relay?.id ?? null, promo_code: offer?.code ?? null, loyalty_tier: tier?.id ?? null, whatsapp_consent: whatsapp,
        ...(asking ? { credit_request: message.trim(), credit_split: times } : {}),
      });
      router.replace({ pathname: '/merci', params: { id: o.id, number: o.number, total: String(o.total), phone: o.customer.phone, pickup: o.pickup_point ? '1' : '', credit: asking ? o.credit_request || 'echec' : '' } });
      clear();
    } catch (e) {
      setError(messageOf(e));
      refresh().catch(() => {});
    } finally { sending.current = false; setBusy(false); }
  };

  return (
    <Page footer={<>
      {!!error && <T color="danger">{error}</T>}
      <Line label="Total" value={tnd(total)} strong />
      <View style={{ flexDirection: 'row', gap: 10 }}>
        {step > 0 && <Btn kind="ghost" title="Retour" onPress={back} disabled={busy} style={{ flex: 1 }} />}
        {step < 2 ? <Btn title="Continuer" onPress={next} style={{ flex: 2 }} /> : <Btn title="Confirmer la commande" onPress={order} busy={busy} disabled={blocked} style={{ flex: 2 }} />}
      </View>
    </>}>
      <Steps step={step} />

      {step === 0 && <>
        <T kind="h2">Comment veux-tu recevoir ta commande ?</T>
        <Option icon="home-outline" title="Livraison à domicile" hint={`24 à 72 h · ${deliveryFor(subtotal) ? tnd(deliveryFor(subtotal)) : 'gratuite'}`} active={home} onPress={() => setWay('domicile')} />
        {places.shop && <Option icon="storefront-outline" title="Retrait en boutique" hint={[places.shop.address, places.shop.hours, 'gratuit'].filter(Boolean).join(' · ')} active={!!shop} onPress={() => setWay('boutique')} />}
        {places.relays.map((r) => <Option key={r.id} icon="location-outline" title={`Point relais ${r.name}`} active={way === r.id} onPress={() => setWay(r.id)}
          hint={[r.address, r.gouvernorat, r.hours, deliveryFor(subtotal, r.fee) ? tnd(r.fee) : 'gratuit'].filter(Boolean).join(' · ')} />)}
        {home ? <>
          <T kind="h2">Adresse de livraison</T>
          {addresses.map((a) => <Option key={a.id} title={a.label || a.full_name} hint={`${addressLine(a)} · ${a.phone}`} active={addressId === a.id} onPress={() => setAddressId(a.id)} />)}
          {addresses.length ? <Btn kind="ghost" icon="add" title="Ajouter une adresse" onPress={() => setAdding(true)} />
            : <AddressForm name={contact.full_name} phone={contact.phone} onSaved={(all, id) => { setAddresses(all); setAddressId(id); setError(''); }} />}
          <Sheet open={adding} onClose={() => setAdding(false)} title="Nouvelle adresse"><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14 }}>
            <AddressForm name={contact.full_name} phone={contact.phone} onSaved={(all, id) => { setAddresses(all); setAddressId(id); setAdding(false); }} /></ScrollView></Sheet>
        </> : <>
          <T kind="h2">Qui vient la chercher ?</T>
          <Field label="Nom complet" value={contact.full_name} onChangeText={(v) => setContact({ ...contact, full_name: v })} autoComplete="name" maxLength={120} />
          <Field label="Téléphone" value={contact.phone} onChangeText={(v) => setContact({ ...contact, phone: v })} keyboardType="phone-pad" autoComplete="tel" maxLength={20} />
        </>}
      </>}

      {step === 1 && <>
        <T kind="h2">Comment veux-tu payer ?</T>
        <Option icon="cash-outline" title={`En espèces ${where}`} hint="Tu ne paies rien maintenant" active={!asking} onPress={() => setOnCredit(false)} />
        {creditOpen && <Option icon="calendar-outline" title={splits.length ? 'En plusieurs fois' : 'Demander un crédit'} hint="Sous réserve d’accord de WMARKET" active={asking} onPress={() => { setOnCredit(true); setSplit(splits[0] || null); }} />}
        {asking && <>
          {splits.length > 0 && <View style={s.wrap}>{splits.map((n) => <Pill key={n} label={`En ${n} fois`} active={times === n} onPress={() => setSplit(n)} />)}<Pill label="Autre" active={!times} onPress={() => setSplit(null)} /></View>}
          {times && <T kind="small" color="muted">Environ {tnd(total / times)} par paiement. WMARKET fixe les dates en acceptant ta demande.</T>}
          <Field label={times ? 'Un message pour WMARKET (facultatif)' : 'Comment souhaites-tu payer ?'} value={message} onChangeText={setMessage} multiline maxLength={500} placeholder="Ex. : le 5 de chaque mois" />
        </>}
        {!!loyalty?.tiers.length && <>
          <T kind="h2">Mes points : {pts(loyalty.balance)}</T>
          {!loyalty.can_redeem ? <T kind="small" color="muted">Tes points sont utilisables à partir de {pts(loyalty.min_balance)}.</T>
            : loyalty.tiers.map((t) => <Option key={t.id} title={`−${tnd(t.value)}`} hint={`pour ${pts(t.points)}`} disabled={!t.affordable || t.value > subtotal} active={tier?.id === t.id}
              onPress={() => { setTierId(tier?.id === t.id ? '' : t.id); setPromo(null); setCode(''); }} />)}
        </>}
        <T kind="h2">Code promo</T>
        <View style={{ flexDirection: 'row', gap: 10, alignItems: 'flex-end' }}>
          <View style={{ flex: 1 }}><Field label="Code (facultatif)" value={code} onChangeText={(v) => { setCode(v.toUpperCase()); setPromo(null); setError(''); }} autoCapitalize="characters" autoCorrect={false} maxLength={40} /></View>
          <Btn kind="ghost" title="Appliquer" onPress={applyCode} busy={busy} disabled={!code.trim()} />
        </View>
        {offer && <T kind="small" color="accent">Code {offer.code} appliqué : −{tnd(offer.discount)}</T>}
        {!!loyalty?.tiers.length && <T kind="small" color="muted">Un code promo ne se cumule pas avec tes points.</T>}
      </>}

      {step === 2 && <>
        <T kind="h2">Vérifie ta commande</T>
        {items.map((i) => (
          <View key={`${i.id}-${i.option}`} style={[s.row, { gap: 12 }]}>
            <Photo size={200} src={i.image} style={{ width: 54, height: 64, borderRadius: 8 }} />
            <View style={{ flex: 1 }}><T lines={2}>{i.name}</T><T kind="small" color={i.stock < i.qty ? 'danger' : 'muted'}>{i.stock < i.qty ? 'Plus assez de stock : modifie ton panier' : `${i.option ? `Taille ${i.option} · ` : ''}Quantité ${i.qty}`}</T></View>
            <T>{tnd(i.price * i.qty)}</T>
          </View>
        ))}
        <Card style={{ gap: 4 }}>
          <T kind="bold">{relay ? `Point relais ${relay.name}` : shop ? 'Retrait en boutique' : 'Livraison à domicile'}</T>
          <T color="soft">{customer?.full_name} · {customer?.phone}</T>
          <T color="soft">{home ? addressLine(customer || {}) : [(relay || shop)!.address, (relay || shop)!.gouvernorat, (relay || shop)!.hours].filter(Boolean).join(' · ')}</T>
        </Card>
        <Card>
          <Line label="Sous-total" value={tnd(subtotal)} />
          <Line label={home ? 'Livraison' : 'Retrait'} value={delivery ? tnd(delivery) : 'Gratuit'} />
          {discount > 0 && <Line label={tier ? `Points (${pts(tier.points)})` : `Code ${offer?.code}`} value={`−${tnd(discount)}`} accent />}
          <T kind="small" color="muted">{asking ? `Demande de paiement ${times ? `en ${times} fois` : 'à crédit'}. Sans accord de WMARKET, tu paies en espèces ${where}.` : `Paiement en espèces ${where}.`}</T>
        </Card>
        <Field label="Une note pour WMARKET (facultatif)" value={note} onChangeText={setNote} multiline maxLength={500} />
        <Check label="J’accepte de recevoir le suivi de ma commande sur WhatsApp à ce numéro. (facultatif)" checked={whatsapp} onChange={setWhatsapp} />
      </>}
    </Page>
  );
}
export default function CheckoutPage() { return <SignedIn text="Il faut un compte pour commander et suivre ta livraison. C’est le même que sur wmarket.tn."><Checkout /></SignedIn>; }
