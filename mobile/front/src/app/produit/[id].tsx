import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { FlatList, Pressable, ScrollView, Share, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { get, useLoad } from '@/lib/api';
import { useCart } from '@/lib/cart';
import { SITE } from '@/lib/config';
import { day, GENDER_LABELS } from '@/lib/format';
import { useColors } from '@/lib/theme';
import type { Card, Product, Size } from '@/lib/types';
import { Btn, Failed, Icon, IconBtn, Loading, Photo, Pill, s, T, type IconName } from '@/ui/kit';
import { Heart, Price, ProductRow } from '@/ui/ProductCard';
import { useToast } from '@/ui/Toast';

type Data = { product: Product; variants: Product[]; sizes: Size[]; similar: Card[] };
const PROMISES: [IconName, string][] = [['car-outline', 'Livraison en 24 à 72 h dans les 24 gouvernorats'], ['cash-outline', 'Paiement en espèces à la livraison'], ['refresh-outline', 'Retour sous 7 jours']];

export default function ProductScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const c = useColors();
  const { width } = useWindowDimensions();
  const { bottom } = useSafeAreaInsets();
  const toast = useToast();
  const { add, count } = useCart();
  const { data, error, reload } = useLoad(useCallback(() => get<Data>(`/products/${encodeURIComponent(id)}`), [id]));
  const [size, setSize] = useState<Size | null>(null);
  const [photo, setPhoto] = useState(0);
  const [details, setDetails] = useState(false);

  // One size only: nothing to choose
  useEffect(() => { if (data) setSize((old) => data.sizes.find((x) => x.size === old?.size) || (data.sizes.length === 1 ? data.sizes[0] : null)); }, [data]);

  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  const p = data.variants.find((v) => v.id === size?.product_id) || data.product;
  const gone = !data.variants.some((v) => v.available);
  const soldOut = size ? !size.available : data.variants.every((v) => v.stock <= 0);
  const must = data.sizes.length > 0 && !size;
  const isShoe = p.category === 'chaussures';
  const images = p.images?.length ? p.images : [''];
  const big = Math.min(width, 560);

  const buy = () => {
    if (must) return toast(isShoe ? 'Choisis ta pointure' : 'Choisis ta taille', true);
    if (soldOut) return router.push({ pathname: '/precommande/[id]', params: { id: p.id, option: size?.size || '' } });
    toast(add(p, size?.size || '') ? 'Ajouté au panier' : 'Tu as déjà tout le stock disponible dans ton panier');
  };

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <Stack.Screen options={{ title: '', headerRight: () => (
        <View style={s.row}>
          <IconBtn name="share-outline" label="Partager" onPress={() => { Share.share({ message: `${p.name} ${SITE}/produit/${p.id}` }).catch(() => {}); }} />
          <IconBtn name="bag-outline" label="Panier" badge={count} onPress={() => router.navigate('/panier')} />
        </View>) }} />
      <ScrollView contentContainerStyle={{ paddingBottom: 28, gap: 18 }}>
        <View>
          <FlatList key={p.id} horizontal pagingEnabled data={images} keyExtractor={(x, i) => x + i} showsHorizontalScrollIndicator={false} onScroll={(e) => setPhoto(Math.round(e.nativeEvent.contentOffset.x / width))} scrollEventThrottle={32}
            renderItem={({ item }) => <View style={{ width, alignItems: 'center' }}><Photo src={item} size={1100} fit="contain" style={{ width: big, height: big, backgroundColor: '#fff' }} /></View>} />
          <Heart ids={[p.id, ...data.variants.filter((v) => v.id !== p.id).map((v) => v.id)]} style={{ position: 'absolute', right: 10, top: 8 }} />
          {images.length > 1 && <View style={[s.row, { justifyContent: 'center', gap: 6, paddingTop: 10 }]} accessible accessibilityLabel={`Photo ${photo + 1} sur ${images.length}`}>
            {images.map((x, i) => <View key={x + i} style={{ width: i === photo ? 18 : 7, height: 7, borderRadius: 4, backgroundColor: i === photo ? c.accent : c.border }} />)}</View>}
        </View>
        <View style={{ paddingHorizontal: 16, gap: 18 }}>
          <View style={{ gap: 6 }}>
            <T kind="small" color="muted">{[p.brand, GENDER_LABELS[p.gender], p.condition === 'occasion' ? 'Occasion' : ''].filter(Boolean).join(' · ')}</T>
            <T kind="title">{p.name}</T>
            <Price price={p.price} old={p.old_price} big />
            {!!p.old_price && !!p.promo_end && <T kind="small" color="muted">Promotion valable jusqu’au {day(p.promo_end)}</T>}
          </View>
          {data.sizes.length > 0 && <View style={{ gap: 10 }}>
            <T kind="bold">{isShoe ? 'Pointure' : 'Taille ou option'}</T>
            <View style={s.wrap}>{data.sizes.map((x) => <Pill key={x.size} label={x.size} off={!x.available} active={x.size === size?.size} onPress={() => setSize(x)} />)}</View>
          </View>}
          {gone ? <T color="danger">Cet article n’est plus en vente pour le moment.</T>
            : soldOut ? <T kind="small" color="muted">{size ? 'Cette taille est épuisée' : 'Article épuisé'} : tu peux la précommander, nous t’appelons dès qu’elle est disponible.</T>
              : !must && p.stock <= 3 && <T kind="small" color="accent">{p.stock === 1 ? 'Dernier article en stock' : `Plus que ${p.stock} en stock`}</T>}
          <View style={{ gap: 10 }}>{PROMISES.map(([icon, text]) => <View key={text} style={[s.row, { gap: 10 }]}><Icon name={icon} size={19} color={c.accent} /><T kind="small" color="soft" style={{ flex: 1 }}>{text}</T></View>)}</View>
          {!!p.description && <T color="soft">{p.description.trim()}</T>}
          {!!p.description_ar && <T color="soft" style={{ writingDirection: 'rtl', textAlign: 'right' }}>{p.description_ar.trim()}</T>}
          {!!p.details && <View style={{ borderTopWidth: 1, borderBottomWidth: 1, borderColor: c.border }}>
            <Pressable onPress={() => setDetails(!details)} accessibilityRole="button" accessibilityState={{ expanded: details }} style={[s.row, { justifyContent: 'space-between', minHeight: 50 }]}><T kind="bold">Détail produit</T><Icon name={details ? 'chevron-up' : 'chevron-down'} size={18} /></Pressable>
            {details && <T color="soft" style={{ paddingBottom: 14 }}>{p.details.trim()}</T>}
          </View>}
        </View>
        {!!data.similar.length && <View style={{ gap: 12 }}><T kind="h2" style={{ paddingHorizontal: 16 }}>Tu aimeras aussi</T><ProductRow items={data.similar} /></View>}
      </ScrollView>
      {!gone && <View style={{ padding: 12, paddingHorizontal: 16, paddingBottom: bottom + 12, borderTopWidth: 1, borderColor: c.border }}>
        <Btn title={soldOut ? 'Précommander' : 'Ajouter au panier'} icon={soldOut ? 'time-outline' : 'bag-add-outline'} onPress={buy} />
      </View>}
    </View>
  );
}
