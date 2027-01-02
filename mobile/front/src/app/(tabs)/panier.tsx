import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, View } from 'react-native';
import { messageOf } from '@/lib/api';
import { useCart } from '@/lib/cart';
import { FREE_DELIVERY_FROM } from '@/lib/config';
import { deliveryFor, tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import { Btn, Card, Empty, IconBtn, Line, Loading, Page, Photo, s, T } from '@/ui/kit';

export default function CartScreen() {
  const c = useColors();
  const { ready, items, subtotal, setQty, remove, refresh, blocked } = useCart();
  const [note, setNote] = useState('');
  useFocusEffect(useCallback(() => { refresh().then(() => setNote('')).catch((e) => setNote(messageOf(e))); }, [refresh]));

  if (!ready) return <Loading />;
  if (!items.length) return <Empty icon="bag-outline" title="Ton panier est vide" text="Ajoute un article pour commencer." action="Voir la boutique" onAction={() => router.navigate('/boutique')} />;
  const delivery = deliveryFor(subtotal);
  return (
    <Page top footer={<>
      <Line label="Total" value={tnd(subtotal + delivery)} strong />
      <Btn title="Commander" onPress={() => router.push('/commande')} disabled={blocked} />
      {blocked && <T kind="small" color="danger" center>Retire les articles épuisés pour continuer.</T>}
    </>}>
      <T kind="title">Mon panier</T>
      {!!note && <T kind="small" color="danger">{note}</T>}
      {items.map((i) => (
        <Card key={`${i.id}-${i.option}`} style={{ flexDirection: 'row', gap: 12, padding: 10 }}>
          <Pressable onPress={() => router.push(`/produit/${i.id}`)} accessibilityRole="button" accessibilityLabel={`Voir ${i.name}`}><Photo src={i.image} style={{ width: 84, height: 104, borderRadius: 8 }} /></Pressable>
          <View style={{ flex: 1, justifyContent: 'space-between' }}>
            <View><T kind="small" color="muted">{i.brand}</T><T lines={2}>{i.name}</T>{!!i.option && <T kind="small" color="muted">Taille {i.option}</T>}</View>
            {i.stock < i.qty && <T kind="small" color="danger">{i.stock ? `Il en reste ${i.stock}` : 'Cet article est épuisé'}</T>}
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <T kind="bold">{tnd(i.price * i.qty)}</T>
              <View style={[s.row, { borderWidth: 1, borderColor: c.border, borderRadius: 10 }]}>
                <IconBtn name={i.qty > 1 ? 'remove' : 'trash-outline'} label={i.qty > 1 ? 'Un de moins' : `Retirer ${i.name}`} onPress={() => (i.qty > 1 ? setQty(i, i.qty - 1) : remove(i))} />
                <T kind="bold">{i.qty}</T>
                <IconBtn name="add" label="Un de plus" color={i.qty >= i.stock ? c.border : undefined} onPress={() => setQty(i, i.qty + 1)} />
              </View>
            </View>
          </View>
        </Card>
      ))}
      <Card>
        <Line label="Sous-total" value={tnd(subtotal)} />
        <Line label="Livraison à domicile" value={delivery ? tnd(delivery) : 'Gratuite'} />
        {delivery > 0 && <T kind="small" color="accent">Plus que {tnd(FREE_DELIVERY_FROM - subtotal)} pour la livraison gratuite.</T>}
      </Card>
    </Page>
  );
}
