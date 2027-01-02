import { router } from 'expo-router';
import { useCallback } from 'react';
import { View } from 'react-native';
import { useApi, useLoad } from '@/lib/api';
import { day, ORDER_LABELS, tnd } from '@/lib/format';
import type { Order } from '@/lib/types';
import { Card, Empty, Failed, Loading, Page, Photo, s, Status, T } from '@/ui/kit';
import { SignedIn } from '@/ui/SignedIn';

function List() {
  const api = useApi();
  const { data, error, reload, refreshing, refresh } = useLoad(useCallback(() => api<Order[]>('GET', '/orders/me'), [api]));
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  if (!data.length) return <Empty icon="cube-outline" title="Aucune commande" text="Tes commandes, sur le site ou ici, s’affichent à cet endroit." action="Voir la boutique" onAction={() => router.navigate('/boutique')} />;
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      {data.map((o) => (
        <Card key={o.id} style={{ gap: 10 }} label={`Commande ${o.number}, ${ORDER_LABELS[o.status]}`} onPress={() => router.push(`/commandes/${o.id}`)}>
          <View style={[s.row, { justifyContent: 'space-between' }]}><View><T kind="bold">{o.number}</T><T kind="small" color="muted">{day(o.created_at)}</T></View><Status status={o.status} labels={ORDER_LABELS} /></View>
          <View style={[s.row, { gap: 8 }]}>
            {o.items.slice(0, 4).map((i, k) => <Photo key={k} size={200} src={i.image} style={{ width: 48, height: 56, borderRadius: 8 }} />)}
            {o.items.length > 4 && <T kind="small" color="muted">+{o.items.length - 4}</T>}
            <T kind="bold" style={{ marginLeft: 'auto' }}>{tnd(o.total)}</T>
          </View>
        </Card>
      ))}
    </Page>
  );
}
export default function OrdersScreen() { return <SignedIn><List /></SignedIn>; }
