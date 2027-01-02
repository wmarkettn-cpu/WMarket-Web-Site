import { useCallback } from 'react';
import { View } from 'react-native';
import { messageOf, useApi, useLoad } from '@/lib/api';
import { CREDIT_LABELS, CREDIT_ROW_LABELS, day, tnd } from '@/lib/format';
import type { Credit, Credits } from '@/lib/types';
import { Btn, Card, Empty, Failed, Line, Loading, Page, s, Status, T } from '@/ui/kit';
import { confirm } from '@/ui/confirm';
import { SignedIn } from '@/ui/SignedIn';
import { useToast } from '@/ui/Toast';

function List() {
  const api = useApi();
  const toast = useToast();
  const { data, error, reload, refreshing, refresh } = useLoad(useCallback(() => api<Credits>('GET', '/credits/me'), [api]));
  if (!data) return error ? <Failed text={error} retry={reload} /> : <Loading />;
  if (!data.items.length) return <Empty icon="card-outline" title="Aucun crédit" />;
  const withdraw = (c: Credit) => confirm('Retirer cette demande ?', c.number, 'Retirer', async () => {
    try { await api('POST', `/credits/${c.id}/withdraw`); toast('Demande retirée'); } catch (e) { toast(messageOf(e), true); } finally { reload(); }
  });
  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      {data.items.map((c) => (
        <Card key={c.id} style={{ gap: 6 }}>
          <View style={[s.row, { justifyContent: 'space-between' }]}><View style={{ flex: 1 }}><T kind="bold">{c.number}</T><T kind="small" color="muted">{[c.order_number ? `Commande ${c.order_number}` : c.article, day(c.created_at)].filter(Boolean).join(' · ')}</T></View><Status status={c.status} labels={CREDIT_LABELS} /></View>
          {c.status === 'demande' && <><T color="soft">WMARKET étudie ta demande.</T><Btn small kind="ghost" title="Retirer la demande" onPress={() => withdraw(c)} /></>}
          {c.status === 'refusee' && !!c.refusal && <T color="soft">Motif : {c.refusal}</T>}
          {['active', 'soldee'].includes(c.status) && <>
            {c.late_amount > 0 && <T color="danger">{tnd(c.late_amount)} en retard. Contacte la boutique pour régler ce montant.</T>}
            <Line label="Montant" value={tnd(c.amount)} />{c.waived > 0 && <Line label="Remise" value={`−${tnd(c.waived)}`} />}<Line label="Déjà réglé" value={tnd(c.paid)} /><Line label="Reste à payer" value={tnd(c.balance)} strong />
            {c.rows.map((r) => <Line key={r.due} label={`${day(r.due)} · ${CREDIT_ROW_LABELS[r.status] || ''}`} value={tnd(r.amount)} />)}
            {c.status === 'active' && c.mode === 'libre' && <T kind="small" color="muted">Tu paies le montant que tu veux{c.due_date ? `, avant le ${day(c.due_date)}` : ', à ton rythme'}.</T>}
          </>}
        </Card>
      ))}
    </Page>
  );
}
export default function CreditsScreen() { return <SignedIn><List /></SignedIn>; }
