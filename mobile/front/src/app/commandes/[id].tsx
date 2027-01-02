import { Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { Linking, View } from 'react-native';
import { messageOf, useApi, useLoad } from '@/lib/api';
import { addressLine, cashDue, day, dayTime, ORDER_FLOW, ORDER_LABELS, pts, tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { MyReview, Order } from '@/lib/types';
import { Btn, Card, Failed, Field, Icon, Line, Loading, Page, Photo, s, Stars, Status, T } from '@/ui/kit';
import { confirm } from '@/ui/confirm';
import { SignedIn } from '@/ui/SignedIn';
import { useToast } from '@/ui/Toast';

function Progress({ o }: { o: Order }) {
  const c = useColors();
  const at = ORDER_FLOW.indexOf(o.status);
  const when = (k: string) => [...o.history].reverse().find((h) => h.status === k)?.at;
  if (at < 0) return <T color="danger">Commande annulée{when('annulee') ? ` le ${day(when('annulee'))}` : ''}.</T>;
  return (
    <View>
      {ORDER_FLOW.map((k, i) => (
        <View key={k} style={{ flexDirection: 'row', gap: 12 }} accessible accessibilityLabel={`${ORDER_LABELS[k]}${i <= at ? ', fait' : ', à venir'}`}>
          <View style={{ alignItems: 'center' }}>
            <Icon name={i <= at ? 'checkmark-circle' : 'ellipse-outline'} size={22} color={i <= at ? c.accent : c.border} />
            {i < 4 && <View style={{ width: 2, height: 22, backgroundColor: i < at ? c.accent : c.border }} />}
          </View>
          <View style={[s.row, { flex: 1, justifyContent: 'space-between', height: 22 }]}><T kind={i === at ? 'bold' : 'body'} color={i > at ? 'muted' : undefined}>{ORDER_LABELS[k]}</T>{i <= at && !!when(k) && <T kind="small" color="muted">{dayTime(when(k))}</T>}</View>
        </View>
      ))}
    </View>
  );
}

function Review({ o, review, onSent }: { o: Order; review?: MyReview; onSent: () => void }) {
  const api = useApi();
  const toast = useToast();
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  if (review) return <Card style={{ gap: 6 }}><T kind="bold">Ton avis</T><Stars value={review.rating} />{!!review.comment && <T color="soft">{review.comment}</T>}</Card>;
  const send = async () => {
    if (!rating) return toast('Choisis une note de 1 à 5 étoiles', true);
    setBusy(true);
    try { await api('POST', '/v1/reviews', { order_id: o.id, rating, comment: comment.trim() }); toast('Merci pour ton avis'); onSent(); } catch (e) { toast(messageOf(e), true); } finally { setBusy(false); }
  };
  return (
    <Card style={{ gap: 12 }}><T kind="bold">Comment s’est passée ta commande ?</T><Stars value={rating} size={30} onChange={setRating} />
      <Field label="Ton commentaire (facultatif)" value={comment} onChangeText={setComment} multiline maxLength={1000} /><Btn title="Envoyer mon avis" onPress={send} busy={busy} /></Card>
  );
}

function Detail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const api = useApi();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const { data, error, reload, refreshing, refresh } = useLoad(useCallback(async () => {
    const [o, reviews] = await Promise.all([api<Order>('GET', `/orders/me/${encodeURIComponent(id)}`), api<MyReview[]>('GET', '/v1/reviews/me').catch(() => null)]);
    return { o, reviews };
  }, [api, id]));
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  const { o, reviews } = data;
  const d = o.delivery;
  const cancel = () => confirm(`Annuler la commande ${o.number} ?`, 'Cette action est définitive.', 'Annuler la commande', async () => {
    setBusy(true);
    try { await api('POST', `/orders/${o.id}/cancel`); toast('Commande annulée'); } catch (e) { toast(messageOf(e), true); } finally { setBusy(false); reload(); }
  });
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      <Stack.Screen options={{ title: o.number }} />
      <View style={[s.row, { justifyContent: 'space-between' }]}><T color="muted">Passée le {dayTime(o.created_at)}</T><Status status={o.status} labels={ORDER_LABELS} /></View>
      <Card><Progress o={o} /></Card>
      {o.status === 'livree' && reviews && <Review o={o} review={reviews.find((r) => r.order_id === o.id)} onSent={reload} />}
      <Card style={{ gap: 4 }}>
        <T kind="bold">{o.pickup_point ? (o.pickup_point.type === 'boutique' ? 'Retrait en boutique' : 'Point relais') : 'Livraison'}</T>
        <T color="soft">{o.customer.full_name} · {o.customer.phone}</T><T color="soft">{addressLine(o.customer)}</T>
        {o.pickup_point && <T color="soft">{[o.pickup_point.hours, o.pickup_point.phone].filter(Boolean).join(' · ')}</T>}
        {!!d?.carrier && <T color="soft">Transporteur : {d.carrier}</T>}
        {!!d?.tracking_number && <T color="soft">N° de suivi : {d.tracking_number}</T>}
        {!!d?.expected_date && <T color="soft">Livraison prévue le {day(d.expected_date)}</T>}
        {!!d?.note && <T color="soft">{d.note}</T>}
        {!!d?.tracking_url && <Btn small kind="ghost" icon="navigate-outline" title="Suivre le colis" onPress={() => { Linking.openURL(d.tracking_url!).catch(() => {}); }} style={{ marginTop: 8 }} />}
      </Card>
      <Card style={{ gap: 10 }}>
        {o.items.map((i, k) => <View key={k} style={[s.row, { gap: 12 }]}><Photo size={200} src={i.image} style={{ width: 54, height: 64, borderRadius: 8 }} />
          <View style={{ flex: 1 }}><T lines={2}>{i.name}</T><T kind="small" color="muted">{i.option ? `Taille ${i.option} · ` : ''}Quantité {i.qty}</T></View><T>{tnd(i.price * i.qty)}</T></View>)}
        <View>
          <Line label={o.pickup_point ? 'Retrait' : 'Livraison'} value={o.delivery_fee ? tnd(o.delivery_fee) : 'Gratuit'} />
          {!!o.loyalty_discount && <Line label="Points fidélité" value={`−${tnd(o.loyalty_discount)}`} accent />}
          {!!o.promo_discount && <Line label={`Code ${o.promo?.code || 'promo'}`} value={`−${tnd(o.promo_discount)}`} accent />}
          {!!o.admin_discount && <Line label="Remise WMARKET" value={`−${tnd(o.admin_discount)}`} accent />}
          {!!o.credit && <Line label="Payé à crédit" value={`−${tnd(o.credit.amount)}`} />}
          <Line label={o.pickup_point ? 'À payer au retrait' : 'À payer à la livraison'} value={tnd(cashDue(o))} strong />
          {o.status !== 'annulee' && !!o.loyalty_points && <T kind="small" color="accent">{pts(o.loyalty_points)} {o.status === 'livree' ? 'gagnés' : 'à gagner à la livraison'}</T>}
        </View>
      </Card>
      {o.status === 'en_attente' && !o.credit && <><Btn kind="danger" title="Annuler la commande" onPress={cancel} busy={busy} /><T kind="small" color="muted" center>Possible tant que WMARKET ne l’a pas confirmée.</T></>}
    </Page>
  );
}
export default function OrderScreen() { return <SignedIn><Detail /></SignedIn>; }
