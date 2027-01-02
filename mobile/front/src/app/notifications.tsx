import { router, type Href } from 'expo-router';
import { useCallback } from 'react';
import { View } from 'react-native';
import { useApi, useLoad } from '@/lib/api';
import { dayTime, screenOf } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { Inbox, Notice } from '@/lib/types';
import { Card, Empty, Failed, Icon, Loading, Page, s, T, type IconName } from '@/ui/kit';
import { SignedIn } from '@/ui/SignedIn';

const ICONS: Record<string, IconName> = { new_product: 'sparkles-outline', offer: 'pricetag-outline', credit: 'card-outline', review_request: 'star-outline' };

function List() {
  const c = useColors();
  const api = useApi();
  const { data, error, reload, refreshing, refresh } = useLoad(useCallback(() => api<Inbox>('GET', '/v1/notifications'), [api]));
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  if (!data.items.length) return <Empty icon="notifications-outline" title="Aucune notification" />;
  const open = (n: Notice) => { if (!n.read_at) api('POST', `/v1/notifications/${n.id}/read`).catch(() => {}); router.push(screenOf(n.link) as Href); };
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      {data.items.map((n) => (
        <Card key={n.id} onPress={() => open(n)} label={`${n.open ? 'Non lue. ' : ''}${n.title}`} style={[s.row, { gap: 12, alignItems: 'flex-start' }, n.open && { borderColor: c.accent }]}>
          <Icon name={ICONS[n.type] || 'notifications-outline'} color={c.accent} />
          <View style={{ flex: 1, gap: 2 }}><T kind="bold">{n.title}</T><T color="soft">{n.done_at ? 'Merci, ton avis a bien été envoyé.' : n.message}</T><T kind="small" color="muted">{dayTime(n.created_at)}</T></View>
        </Card>
      ))}
    </Page>
  );
}
export default function NotificationsScreen() { return <SignedIn><List /></SignedIn>; }
