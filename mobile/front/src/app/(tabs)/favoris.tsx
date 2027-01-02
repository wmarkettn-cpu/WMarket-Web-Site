import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, View } from 'react-native';
import { useWishlist } from '@/lib/wishlist';
import { Card, Empty, Failed, IconBtn, Loading, Page, Photo, s, T } from '@/ui/kit';
import { Price } from '@/ui/ProductCard';
import { SignedIn } from '@/ui/SignedIn';

function List() {
  const { entries, error, reload, toggle } = useWishlist();
  const [refreshing, setRefreshing] = useState(false);
  useFocusEffect(useCallback(() => { reload(); }, [reload]));
  if (!entries) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  if (!entries.length) return <Empty icon="heart-outline" title="Aucun favori" text="Touche le cœur d’un article pour le retrouver ici." action="Voir la boutique" onAction={() => router.navigate('/boutique')} />;
  return (
    <Page top refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await reload(); setRefreshing(false); }}>
      <T kind="title">Mes favoris</T>
      {entries.map((w) => (
        <Card key={w.product_id} style={[s.row, { gap: 12, padding: 10 }]}>
          <Pressable style={[s.row, { flex: 1, gap: 12 }]} accessibilityRole="button" accessibilityLabel={w.name} disabled={!w.available} onPress={() => router.push(`/produit/${w.product_id}`)}>
          <Photo src={w.image} style={{ width: 76, height: 90, borderRadius: 8, opacity: w.in_stock ? 1 : 0.5 }} />
          <View style={{ flex: 1, gap: 2 }}>
            {!!w.product?.brand && <T kind="small" color="muted">{w.product.brand}</T>}
            <T lines={2}>{w.name}</T>
            {w.product && <Price price={w.product.price} old={w.product.old_price} />}
            {!w.in_stock && <T kind="small" color="danger">{w.available ? 'Épuisé : à précommander' : 'Plus disponible'}</T>}
          </View>
          </Pressable>
          <IconBtn name="trash-outline" label={`Retirer ${w.name}`} onPress={() => toggle([w.product_id])} />
        </Card>
      ))}
    </Page>
  );
}
export default function Favourites() { return <SignedIn text="Tes favoris sont les mêmes ici et sur wmarket.tn."><List /></SignedIn>; }
