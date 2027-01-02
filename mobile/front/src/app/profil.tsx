import { useUser } from '@clerk/expo';
import { router } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { messageOf, useApi, useLoad } from '@/lib/api';
import { EMAIL } from '@/lib/config';
import { validPhone } from '@/lib/format';
import type { Me } from '@/lib/types';
import { Btn, Card, Failed, Field, Line, Loading, Page, T } from '@/ui/kit';
import { confirm } from '@/ui/confirm';
import { SignedIn } from '@/ui/SignedIn';
import { useToast } from '@/ui/Toast';

function Profile() {
  const api = useApi();
  const toast = useToast();
  const { user } = useUser();
  const { data, error, reload } = useLoad(useCallback(() => api<Me>('GET', '/me'), [api]));
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState('');
  useEffect(() => { if (data) setPhone(data.phone || ''); }, [data]);
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;

  const save = async () => {
    if (phone.trim() && !validPhone(phone)) return toast('Numéro de téléphone invalide', true);
    setBusy('phone');
    try { await api('PUT', '/me/phone', { phone: phone.trim() }); toast('Numéro enregistré'); } catch (e) { toast(messageOf(e), true); } finally { setBusy(''); }
  };
  // Apple and Google require it: an account created in the app can be deleted in the app
  const erase = () => confirm('Supprimer ton compte ?', 'Ton compte, tes points et l’accès à tes commandes sont perdus définitivement.', 'Supprimer', async () => {
    setBusy('delete');
    try { await user?.delete(); router.dismissAll(); toast('Compte supprimé'); }
    catch { toast(`Suppression impossible ici. Déconnecte-toi, reconnecte-toi et réessaie, ou écris à ${EMAIL}.`, true); } finally { setBusy(''); }
  });
  return (
    <Page>
      <Card><Line label="Nom" value={user?.fullName || data.name || ''} /><Line label="E-mail" value={data.email} /></Card>
      {data.blocked && <T color="danger">Ton compte est suspendu{data.blocked_reason ? ` : ${data.blocked_reason}` : ''}. Contacte WMARKET.</T>}
      <Field label="Téléphone" value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" textContentType="telephoneNumber" maxLength={20} />
      <Btn title="Enregistrer" onPress={save} busy={busy === 'phone'} />
      <T kind="h2" style={{ marginTop: 24 }}>Supprimer mon compte</T>
      <T kind="small" color="muted">Les commandes déjà passées restent chez WMARKET le temps des obligations comptables. Pour effacer le reste de tes données, écris à {EMAIL}.</T>
      <Btn kind="danger" title="Supprimer mon compte" onPress={erase} busy={busy === 'delete'} />
    </Page>
  );
}
export default function ProfileScreen() { return <SignedIn><Profile /></SignedIn>; }
