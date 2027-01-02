import { useAuth } from '@clerk/expo';
import { router, usePathname } from 'expo-router';
import type { ReactNode } from 'react';
import { Empty, Loading } from './kit';

/** Shows its content to a signed-in client, and the way to sign in to the others. */
export function SignedIn({ children, text = 'Connecte-toi avec le même compte que sur wmarket.tn.' }: { children: ReactNode; text?: string }) {
  const { isLoaded, isSignedIn } = useAuth();
  const path = usePathname();
  if (!isLoaded) return <Loading />;
  if (!isSignedIn) return <Empty icon="person-circle-outline" title="Connecte-toi" text={text} action="Se connecter ou créer un compte" onAction={() => router.push({ pathname: '/connexion', params: { suite: path } })} />;
  return children;
}
