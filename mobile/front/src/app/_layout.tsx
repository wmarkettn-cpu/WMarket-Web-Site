import { ClerkProvider } from '@clerk/expo';
import { tokenCache } from '@clerk/expo/token-cache';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import * as SystemUI from 'expo-system-ui';
import { useEffect } from 'react';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { CartProvider } from '@/lib/cart';
import { CLERK_KEY } from '@/lib/config';
import { ThemeProvider, useColors } from '@/lib/theme';
import { WishlistProvider } from '@/lib/wishlist';
import { ToastProvider } from '@/ui/Toast';

function Screens() {
  const c = useColors();
  useEffect(() => { SystemUI.setBackgroundColorAsync(c.bg).catch(() => {}); }, [c.bg]);
  return (
    <>
      <StatusBar style={c.dark ? 'light' : 'dark'} />
      <Stack screenOptions={{ headerStyle: { backgroundColor: c.bg }, headerTintColor: c.text, headerShadowVisible: false, headerBackTitle: 'Retour', contentStyle: { backgroundColor: c.bg } }}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false, title: 'Accueil' }} />
        <Stack.Screen name="catalogue" options={{ title: '' }} />
        <Stack.Screen name="produit/[id]" options={{ title: '' }} />
        <Stack.Screen name="connexion" options={{ title: 'Mon compte', presentation: 'modal' }} />
        <Stack.Screen name="commande" options={{ title: 'Ma commande' }} />
        <Stack.Screen name="merci" options={{ title: '', headerShown: false, gestureEnabled: false }} />
        <Stack.Screen name="commandes/index" options={{ title: 'Mes commandes' }} />
        <Stack.Screen name="commandes/[id]" options={{ title: 'Commande' }} />
        <Stack.Screen name="adresses" options={{ title: 'Mes adresses' }} />
        <Stack.Screen name="adresse" options={{ title: 'Adresse', presentation: 'modal' }} />
        <Stack.Screen name="fidelite" options={{ title: 'Ma fidélité' }} />
        <Stack.Screen name="credits" options={{ title: 'Mes crédits' }} />
        <Stack.Screen name="precommandes" options={{ title: 'Mes précommandes' }} />
        <Stack.Screen name="precommande/[id]" options={{ title: 'Précommander', presentation: 'modal' }} />
        <Stack.Screen name="notifications" options={{ title: 'Notifications' }} />
        <Stack.Screen name="profil" options={{ title: 'Mes informations' }} />
      </Stack>
    </>
  );
}

export default function Root() {
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <ToastProvider>
          <ClerkProvider publishableKey={CLERK_KEY} tokenCache={tokenCache}>
            <CartProvider><WishlistProvider><Screens /></WishlistProvider></CartProvider>
          </ClerkProvider>
        </ToastProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
