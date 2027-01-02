import { router, useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';
import { tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import { Btn, Icon, Page, T } from '@/ui/kit';

export default function ThankYou() {
  const c = useColors();
  const p = useLocalSearchParams<{ id: string; number: string; total: string; phone: string; pickup?: string; credit?: string }>();
  const leave = (to?: string) => { router.dismissAll(); router.navigate('/'); if (to) router.push(to as never); };
  return (
    <Page top>
      <View style={{ alignItems: 'center', gap: 14, paddingTop: 70, paddingHorizontal: 12 }}>
        <Icon name="checkmark-circle" size={72} color={c.accent} />
        <T kind="title" center>Merci, ta commande est bien reçue</T>
        <T center color="soft">Commande {p.number} de {tnd(Number(p.total))}. Nous t’appelons au {p.phone} pour la confirmer.</T>
        {!!p.pickup && <T center color="soft">Attends notre message avant de venir la chercher.</T>}
        {p.credit === 'echec' ? <T center color="danger">Ta demande de paiement en plusieurs fois n’a pas pu être envoyée. Contacte WMARKET.</T>
          : !!p.credit && <T center color="soft">Ta demande {p.credit} est envoyée : WMARKET l’étudie et te répond.</T>}
        <View style={{ alignSelf: 'stretch', gap: 10, paddingTop: 16 }}>
          <Btn title="Suivre ma commande" onPress={() => leave(`/commandes/${p.id}`)} />
          <Btn kind="ghost" title="Continuer mes achats" onPress={() => leave()} />
        </View>
      </View>
    </Page>
  );
}
