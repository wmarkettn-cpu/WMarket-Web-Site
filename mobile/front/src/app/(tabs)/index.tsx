import { useAuth } from '@clerk/expo';
import { Image } from 'expo-image';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { get, useApi, useLoad } from '@/lib/api';
import { FREE_DELIVERY_FROM } from '@/lib/config';
import { tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { Category, Home, Inbox } from '@/lib/types';
import { Card, Failed, Icon, IconBtn, Loading, Photo, s, Stars, T } from '@/ui/kit';
import { ProductRow } from '@/ui/ProductCard';

const loadHome = () => get<Home>('/home');
export const openCategory = (k: Category) => router.push({ pathname: '/catalogue', params: { category: k.slug, titre: k.name } });

/** A wide picture with its title, like the sales of a private-sale site. */
export const CategoryBanner = ({ item, height }: { item: Category; height: number }) => (
  <Pressable onPress={() => openCategory(item)} accessibilityRole="button" accessibilityLabel={`${item.name}, ${item.count} articles`} style={{ height, borderRadius: 14, overflow: 'hidden' }}>
    <Photo src={item.image} size={1100} style={{ position: 'absolute', inset: 0 }} />
    <View style={{ flex: 1, justifyContent: 'flex-end', padding: 14, experimental_backgroundImage: 'linear-gradient(to top, rgba(0,0,0,.8), rgba(0,0,0,0) 75%)' }}>
      <Text style={{ color: '#fff', fontSize: 20, fontWeight: '700' }}>{item.name}</Text>
      <Text style={{ color: '#eee', fontSize: 13 }}>{item.count} article{item.count > 1 ? 's' : ''}</Text>
    </View>
  </Pressable>
);

export default function HomeScreen() {
  const c = useColors();
  const { top } = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  const { isSignedIn } = useAuth();
  const api = useApi();
  const [unread, setUnread] = useState(0);
  const { data, error, reload, refreshing, refresh } = useLoad(loadHome);
  useFocusEffect(useCallback(() => {
    if (!isSignedIn) { setUnread(0); return; }
    api<Inbox>('GET', '/v1/notifications').then((d) => setUnread(d.unread)).catch(() => {});
  }, [isSignedIn, api]));

  return (
    <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: top }}>
      <View style={[s.row, { paddingHorizontal: 16, paddingVertical: 6, gap: 10 }]}>
        <Image source={require('../../../assets/logo.png')} style={{ width: 36, height: 36 }} accessibilityLabel="WMARKET" />
        <Pressable onPress={() => router.navigate('/boutique')} accessibilityRole="search" accessibilityLabel="Rechercher un article"
          style={[s.row, { flex: 1, height: 44, borderRadius: 22, paddingHorizontal: 14, gap: 8, backgroundColor: c.surface2 }]}>
          <Icon name="search-outline" size={18} color={c.muted} /><T color="muted" lines={1}>Rechercher une marque, un article</T>
        </Pressable>
        <IconBtn name="notifications-outline" label={`Notifications${unread ? `, ${unread} non lues` : ''}`} badge={unread} onPress={() => router.push('/notifications')} />
      </View>
      {!data ? (error ? <Failed text={error} retry={reload} /> : <Loading />) : (
        <ScrollView contentContainerStyle={{ paddingBottom: 32, gap: 26, paddingTop: 8 }} refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.accent} />}>
          <View style={[s.row, { marginHorizontal: 16, gap: 12, padding: 14, borderRadius: 12, backgroundColor: c.tint }]}>
            <Icon name="car-outline" color={c.accent} />
            <T kind="small" style={{ flex: 1 }}>Livraison partout en Tunisie, gratuite dès {tnd(FREE_DELIVERY_FROM)}. Tu paies à la réception.</T>
          </View>
          {!!data.categories.length && <View style={{ paddingHorizontal: 16, gap: 12 }}>
            <CategoryBanner item={data.categories[0]} height={Math.min(220, width * 0.5)} />
            <View style={[s.wrap, { gap: 12 }]}>
              {data.categories.slice(1).map((k) => <View key={k.slug} style={{ flexGrow: 1, flexBasis: '45%' }}><CategoryBanner item={k} height={124} /></View>)}
            </View>
          </View>}
          {data.rows.map((r) => (
            <View key={r.key} style={{ gap: 12 }}>
              <View style={[s.row, { justifyContent: 'space-between', paddingHorizontal: 16 }]}>
                <T kind="h2">{r.title}</T>
                <Pressable hitSlop={14} accessibilityRole="button" accessibilityLabel={`Voir tout : ${r.title}`}
                  onPress={() => router.push({ pathname: '/catalogue', params: { titre: r.title, ...(r.key === 'promo' ? { promo: '1' } : {}), stock: '1' } })}><T kind="bold" color="accent">Voir tout</T></Pressable>
              </View>
              <ProductRow items={r.items} />
            </View>
          ))}
          {!!data.reviews.items.length && <View style={{ paddingHorizontal: 16, gap: 12 }}>
            <View style={[s.row, { justifyContent: 'space-between' }]}><T kind="h2">Avis des clients</T>{data.reviews.stats && <View style={[s.row, { gap: 6 }]}><Stars value={data.reviews.stats.average} /><T kind="small" color="muted">({data.reviews.stats.count})</T></View>}</View>
            {data.reviews.items.slice(0, 3).map((r) => <Card key={r.id} style={{ gap: 6 }}><View style={[s.row, { justifyContent: 'space-between' }]}><T kind="bold">{r.author}</T><Stars value={r.rating} size={14} /></View>{!!r.comment && <T color="soft">{r.comment}</T>}</Card>)}
          </View>}
        </ScrollView>
      )}
    </View>
  );
}
