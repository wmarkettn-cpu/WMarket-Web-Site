import { useAuth, useUser } from '@clerk/expo';
import { router, type Href } from 'expo-router';
import { useCallback } from 'react';
import { Linking, Pressable, View } from 'react-native';
import { useApi, useLoad } from '@/lib/api';
import { EMAIL, SITE } from '@/lib/config';
import { pts, tnd } from '@/lib/format';
import { useColors } from '@/lib/theme';
import { Btn, Card, Icon, Page, s, T, type IconName } from '@/ui/kit';
import { confirm } from '@/ui/confirm';

type Summary = { purchases: { open: number; total: number }; credit: { balance: number } | null; loyalty: { balance: number } };

const Row = ({ icon, title, hint, to }: { icon: IconName; title: string; hint?: string; to: Href | (() => void) }) => {
  const c = useColors();
  return (
    <Pressable onPress={() => (typeof to === 'function' ? to() : router.push(to))} accessibilityRole="button" accessibilityLabel={hint ? `${title}, ${hint}` : title} style={[s.row, { minHeight: 54, gap: 14, borderBottomWidth: 1, borderColor: c.border }]}>
      <Icon name={icon} color={c.accent} /><T style={{ flex: 1 }}>{title}</T>{!!hint && <T kind="small" color="muted">{hint}</T>}<Icon name="chevron-forward" size={18} color={c.muted} />
    </Pressable>
  );
};
const open = (url: string) => () => { Linking.openURL(url).catch(() => {}); };

export default function AccountScreen() {
  const { isSignedIn, signOut } = useAuth();
  const { user } = useUser();
  const api = useApi();
  const { data, refreshing, refresh } = useLoad(useCallback(async () => (isSignedIn ? api<Summary>('GET', '/me/summary') : null), [isSignedIn, api]));
  return (
    <Page top refreshing={refreshing} onRefresh={isSignedIn ? refresh : undefined}>
      <T kind="title">{isSignedIn ? `Bonjour ${user?.firstName || ''}`.trim() : 'Mon compte'}</T>
      {isSignedIn ? <>
        <T color="muted">{user?.primaryEmailAddress?.emailAddress}</T>
        <View>
          <Row icon="cube-outline" title="Mes commandes" hint={data?.purchases.open ? `${data.purchases.open} en cours` : undefined} to="/commandes" />
          <Row icon="time-outline" title="Mes précommandes" to="/precommandes" />
          <Row icon="ribbon-outline" title="Ma fidélité" hint={data ? pts(data.loyalty.balance) : undefined} to="/fidelite" />
          {data?.credit && <Row icon="card-outline" title="Mes crédits" hint={`${tnd(data.credit.balance)} à payer`} to="/credits" />}
          <Row icon="location-outline" title="Mes adresses" to="/adresses" />
          <Row icon="notifications-outline" title="Notifications" to="/notifications" />
          <Row icon="person-outline" title="Mes informations" to="/profil" />
        </View>
      </> : (
        <Card style={{ gap: 12 }}><T>Connecte-toi pour commander, suivre tes livraisons et gagner des points. Le compte est le même que sur wmarket.tn.</T>
          <Btn title="Se connecter ou créer un compte" onPress={() => router.push('/connexion')} /></Card>
      )}
      <T kind="h2" style={{ marginTop: 10 }}>Aide</T>
      <View>
        <Row icon="logo-whatsapp" title="Écrire sur WhatsApp" to={open('https://wa.me/21626500936')} />
        <Row icon="mail-outline" title="Envoyer un e-mail" to={open(`mailto:${EMAIL}`)} />
        <Row icon="link-outline" title="Commander sur SHEIN ou Amazon" to={open(`${SITE}/precommande`)} />
        <Row icon="document-text-outline" title="Conditions d’utilisation" to={open(`${SITE}/conditions`)} />
        <Row icon="lock-closed-outline" title="Confidentialité" to={open(`${SITE}/confidentialite`)} />
      </View>
      {isSignedIn && <Btn kind="ghost" title="Se déconnecter" style={{ marginTop: 10 }} onPress={() => confirm('Se déconnecter ?', 'Ton panier reste sur ce téléphone.', 'Se déconnecter', () => { signOut(); })} />}
    </Page>
  );
}
