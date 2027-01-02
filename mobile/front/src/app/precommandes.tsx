import { useCallback, useState } from 'react';
import { View } from 'react-native';
import { messageOf, useApi, useLoad } from '@/lib/api';
import { day, PREORDER_LABELS, tnd } from '@/lib/format';
import type { Preorder } from '@/lib/types';
import { Btn, Card, Empty, Failed, Line, Loading, Page, Photo, s, Status, T } from '@/ui/kit';
import { confirm } from '@/ui/confirm';
import { SignedIn } from '@/ui/SignedIn';
import { useToast } from '@/ui/Toast';

function List() {
  const api = useApi();
  const toast = useToast();
  const [busy, setBusy] = useState('');
  const { data, error, reload, refreshing, refresh } = useLoad(useCallback(() => api<Preorder[]>('GET', '/preorders/me'), [api]));
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  if (!data.length) return <Empty icon="time-outline" title="Aucune précommande" text="Quand un article est épuisé, précommande-le : nous t’appelons dès son retour." />;
  const send = async (p: Preorder, path: string, body: unknown, done: string) => {
    setBusy(p.id);
    try { await api('POST', `/preorders/${p.id}/${path}`, body); toast(done); } catch (e) { toast(messageOf(e), true); } finally { setBusy(''); reload(); }
  };
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      {data.map((p) => {
        const offer = ['en_attente', 'en_cours'].includes(p.status) ? null : p.offer; // taken back by the shop: a new one is coming
        return (
          <Card key={p.id} style={{ gap: 10 }}>
            <View style={[s.row, { justifyContent: 'space-between' }]}><View><T kind="bold">{p.number}</T><T kind="small" color="muted">{p.kind === 'web' ? 'Devis sur lien' : 'Article épuisé'} · {day(p.created_at)}</T></View><Status status={p.status} labels={PREORDER_LABELS} /></View>
            {p.items.map((i, k) => <View key={k} style={[s.row, { gap: 12 }]}>{!!i.image && <Photo size={200} src={i.image} style={{ width: 48, height: 56, borderRadius: 8 }} />}<View style={{ flex: 1 }}><T lines={2}>{i.name || 'Article'}</T><T kind="small" color="muted">{i.option ? `${i.option} · ` : ''}Quantité {i.qty}</T></View></View>)}
            {offer && <View>{!!offer.delivery_fee && <Line label="Livraison" value={tnd(offer.delivery_fee)} />}<Line label="Offre de WMARKET" value={tnd(offer.total)} strong />{!!offer.eta && <T kind="small" color="muted">Arrivée prévue le {day(offer.eta)}</T>}{!!offer.message && <T color="soft">{offer.message}</T>}</View>}
            {p.order && <T color="soft">Commande {p.order.number}</T>}
            {p.status === 'offre' && offer && <View style={[s.row, { gap: 10 }]}>
              <Btn small kind="ghost" title="Refuser" disabled={!!busy} style={{ flex: 1 }} onPress={() => confirm('Refuser cette offre ?', tnd(offer.total), 'Refuser', () => send(p, 'answer', { offer_id: offer.id, accept: false }, 'Offre refusée'))} />
              <Btn small title="Accepter l’offre" busy={busy === p.id} style={{ flex: 1 }} onPress={() => send(p, 'answer', { offer_id: offer.id, accept: true }, 'Offre acceptée')} /></View>}
            {['en_attente', 'en_cours'].includes(p.status) && <Btn small kind="ghost" title="Annuler" disabled={!!busy} onPress={() => confirm(`Annuler la précommande ${p.number} ?`, '', 'Annuler la précommande', () => send(p, 'cancel', undefined, 'Précommande annulée'))} />}
          </Card>
        );
      })}
    </Page>
  );
}
export default function PreordersScreen() { return <SignedIn><List /></SignedIn>; }
