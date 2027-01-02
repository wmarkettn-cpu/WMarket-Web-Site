import { useCallback, useEffect, useRef, useState, type ReactElement } from 'react';
import { FlatList, RefreshControl, ScrollView, useWindowDimensions, View } from 'react-native';
import { get, messageOf } from '@/lib/api';
import { useColors } from '@/lib/theme';
import type { Card, CatalogPage, Facet, Filters } from '@/lib/types';
import { Btn, Empty, Failed, Loading, Pill, s, Sheet, T } from './kit';
import { ProductCard } from './ProductCard';

const SORTS = [['new', 'Nouveautés'], ['price_asc', 'Prix croissant'], ['price_desc', 'Prix décroissant']];

/** The product grid with its filters. `base`: what the page is about (a category, the promotions...). */
export function Catalogue({ q = '', base = {}, header }: { q?: string; base?: Filters; header?: ReactElement }) {
  const c = useColors();
  const { width } = useWindowDimensions();
  const [filters, setFilters] = useState<Filters>({});
  const [sort, setSort] = useState('new');
  const [items, setItems] = useState<Card[] | null>(null);
  const [info, setInfo] = useState({ total: 0, pages: 1, page: 1 });
  const [facets, setFacets] = useState<Facet[]>([]);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const run = useRef(0), loadingMore = useRef(false);

  const query = [q && `q=${encodeURIComponent(q)}`, `sort=${sort}`, ...Object.entries({ ...base, ...filters }).flatMap(([k, v]) => v.map((x) => `${k}=${encodeURIComponent(x)}`))].filter(Boolean).join('&');

  const load = useCallback(async () => {
    const mine = ++run.current;
    loadingMore.current = false;
    try {
      const d = await get<CatalogPage>(`/catalog?${query}`);
      if (mine !== run.current) return;
      setItems(d.items); setInfo(d); setFacets(d.facets); setError('');
    } catch (e) { if (mine === run.current) setError(messageOf(e)); }
  }, [query]);
  useEffect(() => { load(); }, [load]);

  const more = async () => {
    if (loadingMore.current || info.page >= info.pages) return;
    loadingMore.current = true;
    const mine = run.current;
    try {
      const d = await get<CatalogPage>(`/catalog?${query}&page=${info.page + 1}`);
      if (mine !== run.current) return;
      setItems((all) => { const seen = new Set((all || []).map((i) => i.id)); return [...(all || []), ...d.items.filter((i) => !seen.has(i.id))]; });
      setInfo(d);
    } catch { /* asked again at the next scroll */ } finally { if (mine === run.current) loadingMore.current = false; }
  };

  const toggle = (key: string, value: string) => setFilters((f) => {
    const old = f[key] || [];
    return { ...f, [key]: old.includes(value) ? old.filter((v) => v !== value) : [...old, value] };
  });
  const ticked = Object.values(filters).reduce((n, v) => n + v.length, 0);
  const columns = width >= 700 ? 4 : 2;
  const card = (width - 32 - 12 * (columns - 1)) / columns;

  if (error && !items) return <>{header}<Failed text={error} retry={load} /></>;
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <FlatList key={columns} data={items || []} numColumns={columns} keyExtractor={(i) => i.id} onEndReached={more} onEndReachedThreshold={0.6} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag"
        columnWrapperStyle={{ gap: 12, paddingHorizontal: 16 }} contentContainerStyle={{ gap: 20, paddingBottom: 32, flexGrow: 1 }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={c.accent} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
        ListHeaderComponent={<View>{header}
          {items && <View style={[s.row, { justifyContent: 'space-between', paddingHorizontal: 16, paddingTop: 12 }]}>
            <T kind="small" color="muted">{info.total} article{info.total > 1 ? 's' : ''}</T>
            <Btn small kind="ghost" icon="options-outline" title={ticked ? `Filtrer (${ticked})` : 'Filtrer et trier'} onPress={() => setOpen(true)} />
          </View>}
        </View>}
        ListEmptyComponent={items ? <Empty icon="search-outline" title="Aucun article trouvé" text={ticked ? 'Retire un filtre pour voir plus d’articles.' : 'Essaie avec un autre mot.'}
          action={ticked ? 'Effacer les filtres' : undefined} onAction={() => setFilters({})} /> : <Loading />}
        renderItem={({ item }) => <ProductCard item={item} width={card} />} />
      <Sheet open={open} onClose={() => setOpen(false)} title="Filtrer et trier" footer={
        <View style={[s.row, { gap: 10 }]}>
          <Btn kind="ghost" title="Effacer" onPress={() => { setFilters({}); setSort('new'); }} style={{ flex: 1 }} />
          <Btn title={`Voir ${info.total} article${info.total > 1 ? 's' : ''}`} onPress={() => setOpen(false)} style={{ flex: 2 }} />
        </View>}>
        <ScrollView contentContainerStyle={{ padding: 20, paddingTop: 8, gap: 22 }}>
          <View style={{ gap: 10 }}><T kind="bold">Trier par</T><View style={s.wrap}>{SORTS.map(([k, l]) => <Pill key={k} label={l} active={sort === k} onPress={() => setSort(k)} />)}</View></View>
          {facets.filter((f) => !base[f.key]).map((f) => (
            <View key={f.key} style={{ gap: 10 }}><T kind="bold">{f.label}</T>
              <View style={s.wrap}>{f.options.map((o) => <Pill key={o.value} label={`${o.label} (${o.count})`} active={filters[f.key]?.includes(o.value)} onPress={() => toggle(f.key, o.value)} />)}</View></View>
          ))}
        </ScrollView>
      </Sheet>
    </View>
  );
}
