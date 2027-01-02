import { useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { messageOf, useApi } from '@/lib/api';
import type { Address, Me } from '@/lib/types';
import { AddressForm } from '@/ui/AddressForm';
import { Empty, Failed, goBack, Loading, Page } from '@/ui/kit';
import { SignedIn } from '@/ui/SignedIn';

function Editor() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const api = useApi();
  const [start, setStart] = useState<{ address?: Address; me?: Me } | null>(null);
  const [error, setError] = useState('');
  const load = () => {
    setError('');
    (id ? api<Address[]>('GET', '/addresses').then((l) => setStart({ address: l.find((a) => a.id === id) })) : api<Me>('GET', '/me').then((me) => setStart({ me }))).catch((e) => setError(messageOf(e)));
  };
  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!start) return error ? <Failed text={error} retry={load} /> : <Loading />;
  if (id && !start.address) return <Empty icon="location-outline" title="Adresse introuvable" action="Retour" onAction={goBack} />;
  return <Page><AddressForm address={start.address} name={start.me?.name} phone={start.me?.phone} onSaved={goBack} /></Page>;
}
export default function AddressScreen() { return <SignedIn><Editor /></SignedIn>; }
