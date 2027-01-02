import { router } from 'expo-router';
import { useCallback } from 'react';
import { View } from 'react-native';
import { messageOf, useApi, useLoad } from '@/lib/api';
import { addressLine } from '@/lib/format';
import type { Address } from '@/lib/types';
import { Btn, Card, Empty, Failed, Loading, Page, s, T } from '@/ui/kit';
import { confirm } from '@/ui/confirm';
import { SignedIn } from '@/ui/SignedIn';
import { useToast } from '@/ui/Toast';

function List() {
  const api = useApi();
  const toast = useToast();
  const { data, setData, error, reload, refreshing, refresh } = useLoad(useCallback(() => api<Address[]>('GET', '/addresses'), [api]));
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  const add = () => router.push('/adresse');
  if (!data.length) return <Empty icon="location-outline" title="Aucune adresse" text="Enregistre ton adresse pour commander plus vite." action="Ajouter une adresse" onAction={add} />;
  const remove = (a: Address) => confirm('Supprimer cette adresse ?', addressLine(a), 'Supprimer', async () => {
    try { setData(await api<Address[]>('DELETE', `/addresses/${a.id}`)); } catch (e) { toast(messageOf(e), true); }
  });
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      {data.map((a) => (
        <Card key={a.id} style={{ gap: 6 }}>
          <View style={[s.row, { justifyContent: 'space-between' }]}><T kind="bold">{a.label || a.full_name}</T>{a.is_default && <T kind="small" color="accent">Par défaut</T>}</View>
          <T color="soft">{a.full_name} · {a.phone}</T><T color="soft">{addressLine(a)}</T>
          <View style={[s.row, { gap: 10, paddingTop: 6 }]}>
            <Btn small kind="ghost" title="Modifier" onPress={() => router.push({ pathname: '/adresse', params: { id: a.id } })} /><Btn small kind="ghost" title="Supprimer" onPress={() => remove(a)} />
          </View>
        </Card>
      ))}
      <Btn icon="add" title="Ajouter une adresse" onPress={add} />
    </Page>
  );
}
export default function AddressesScreen() { return <SignedIn><List /></SignedIn>; }
