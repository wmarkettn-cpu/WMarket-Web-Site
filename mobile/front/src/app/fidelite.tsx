import { useCallback } from 'react';
import { View } from 'react-native';
import { useApi, useLoad } from '@/lib/api';
import { day, pts, tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { Loyalty } from '@/lib/types';
import { Card, Failed, Line, Loading, Page, s, T } from '@/ui/kit';
import { SignedIn } from '@/ui/SignedIn';

function Panel() {
  const c = useColors();
  const api = useApi();
  const { data: a, error, reload, refreshing, refresh } = useLoad(useCallback(() => api<Loyalty>('GET', '/loyalty/me'), [api]));
  if (!a) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      <Card style={{ backgroundColor: c.tint, borderColor: c.accent, gap: 8, padding: 20 }}>
        <T kind="small" color="soft">Carte fidélité WMARKET</T>
        <T style={{ fontSize: 34, lineHeight: 42, fontWeight: '700' }}>{pts(a.balance)}</T>
        <T color="soft">{a.name || a.email}</T><T kind="small" color="muted">{a.card_number}</T>
      </Card>
      {!a.can_redeem && <View style={{ gap: 8 }}>
        <View style={{ height: 8, borderRadius: 4, backgroundColor: c.surface2 }}><View style={{ height: 8, borderRadius: 4, backgroundColor: c.accent, width: `${Math.max(0, Math.min(100, (a.balance / a.min_balance) * 100))}%` }} /></View>
        <T kind="small" color="muted">Encore {pts(a.min_balance - a.balance)} avant de pouvoir utiliser tes points.</T></View>}
      <Card>
        <Line label="Points gagnés" value={pts(a.earned_total)} /><Line label="Points utilisés" value={pts(a.used_total)} /><Line label="À venir" value={pts(a.pending_points)} />
      </Card>
      {!!a.tiers.length && <><T kind="h2">Tes réductions</T><Card>{a.tiers.map((t) => <Line key={t.id} label={pts(t.points)} value={`−${tnd(t.value)}`} accent={t.affordable} />)}</Card></>}
      <T kind="small" color="muted">1 DT d’achat = {pts(a.points_per_dt)}, hors livraison et articles non éligibles. Les points arrivent à la livraison et s’utilisent au moment de commander.</T>
      {!!a.history.length && <><T kind="h2">Historique</T>{a.history.map((h) => (
        <View key={h.id} style={[s.row, { justifyContent: 'space-between', gap: 12 }]}><View style={{ flex: 1 }}><T>{h.label}</T><T kind="small" color="muted">{[day(h.at), h.order_number].filter(Boolean).join(' · ')}</T></View><T kind="bold" color={h.points > 0 ? 'accent' : undefined}>{h.points > 0 ? '+' : ''}{h.points}</T></View>))}</>}
    </Page>
  );
}
export default function LoyaltyScreen() { return <SignedIn><Panel /></SignedIn>; }
