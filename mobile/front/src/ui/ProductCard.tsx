import { router } from 'expo-router';
import { FlatList, Pressable, Text, View } from 'react-native';
import { tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { Card } from '@/lib/types';
import { useWishlist } from '@/lib/wishlist';
import { Icon, Photo, s, T } from './kit';

export function Heart({ ids, style }: { ids: string[]; style?: object }) {
  const c = useColors();
  const { has, toggle } = useWishlist();
  const on = has(ids);
  return (
    <Pressable onPress={() => toggle(ids)} accessibilityRole="button" accessibilityLabel={on ? 'Retirer des favoris' : 'Ajouter aux favoris'} accessibilityState={{ selected: on }} style={[s.iconBtn, style]}>
      <View style={{ width: 34, height: 34, borderRadius: 17, backgroundColor: c.bg, alignItems: 'center', justifyContent: 'center' }}>
        <Icon name={on ? 'heart' : 'heart-outline'} size={19} color={on ? c.accent : c.text} />
      </View>
    </Pressable>
  );
}

export const Price = ({ price, old, big }: { price: number; old?: number | null; big?: boolean }) => {
  const c = useColors();
  return (
    <View style={[s.row, { gap: 8, flexWrap: 'wrap' }]}>
      <Text style={{ color: old ? c.accent : c.text, fontSize: big ? 24 : 15, fontWeight: '700' }}>{tnd(price)}</Text>
      {!!old && <Text accessibilityLabel={`au lieu de ${tnd(old)}`} style={{ color: c.muted, fontSize: big ? 16 : 13, textDecorationLine: 'line-through' }}>{tnd(old)}</Text>}
      {!!old && big && <Text style={{ color: c.accent, fontSize: 14, fontWeight: '700' }}>−{Math.round((1 - price / old) * 100)} %</Text>}
    </View>
  );
};

export function ProductCard({ item, width }: { item: Card; width: number }) {
  const c = useColors();
  const sizes = item.sizes.filter((x) => x.available).map((x) => x.size);
  const tag = item.sold_out ? 'Épuisé' : item.old_price ? `−${Math.round((1 - item.price / item.old_price) * 100)} %` : item.condition === 'occasion' ? 'Occasion' : '';
  return (
    <View style={{ width }}>
      <Pressable onPress={() => router.push(`/produit/${item.id}`)} accessibilityRole="button" accessibilityLabel={`${item.brand} ${item.name}, ${tnd(item.price)}${item.sold_out ? ', épuisé' : ''}`}>
        <View>
          <Photo src={item.image} style={{ width, height: width * 1.2, borderRadius: 12, opacity: item.sold_out ? 0.55 : 1 }} />
          {!!tag && <View style={{ position: 'absolute', left: 8, bottom: 8, backgroundColor: item.sold_out ? c.surface2 : c.accent, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3 }}>
            <Text style={{ color: item.sold_out ? c.text : c.onAccent, fontSize: 12, fontWeight: '700' }}>{tag}</Text></View>}
        </View>
        <View style={{ paddingTop: 8, gap: 1 }}>
          <T kind="small" color="muted" lines={1}>{item.brand || ' '}</T>
          <T kind="small" lines={2} style={{ minHeight: 36 }}>{item.name}</T>
          <Price price={item.price} old={item.old_price} />
          <T kind="small" color="muted" lines={1}>{sizes.length ? sizes.join(' · ') : ' '}</T>
        </View>
      </Pressable>
      <Heart ids={item.ids} style={{ position: 'absolute', top: 2, right: 2 }} />
    </View>
  );
}

export const ProductRow = ({ items }: { items: Card[] }) => (
  <FlatList horizontal data={items} keyExtractor={(i) => i.id} showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 12, paddingHorizontal: 16 }}
    renderItem={({ item }) => <ProductCard item={item} width={156} />} />
);
