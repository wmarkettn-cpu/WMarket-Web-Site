import { useEffect, useState } from 'react';
import { ScrollView, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { get, useLoad } from '@/lib/api';
import { useColors } from '@/lib/theme';
import type { Category } from '@/lib/types';
import { Catalogue } from '@/ui/Catalogue';
import { Failed, Icon, IconBtn, Loading, s, T } from '@/ui/kit';
import { CategoryBanner } from './index';

const loadCategories = () => get<Category[]>('/categories');

export default function Shop() {
  const c = useColors();
  const { top } = useSafeAreaInsets();
  const [text, setText] = useState('');
  const [q, setQ] = useState('');
  const { data, error, reload } = useLoad(loadCategories);
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 350); return () => clearTimeout(t); }, [text]);

  return (
    <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: top + 8 }}>
      <View style={[s.row, { marginHorizontal: 16, height: 48, borderRadius: 24, paddingLeft: 16, gap: 8, backgroundColor: c.surface2 }]}>
        <Icon name="search-outline" size={18} color={c.muted} />
        <TextInput value={text} onChangeText={setText} onSubmitEditing={() => setQ(text.trim())} placeholder="Marque, article, référence…" placeholderTextColor={c.muted} accessibilityLabel="Rechercher"
          returnKeyType="search" autoCorrect={false} maxLength={100} style={{ flex: 1, height: 48, color: c.text, fontSize: 16 }} />
        {!!text && <IconBtn name="close-circle" label="Effacer la recherche" color={c.muted} onPress={() => { setText(''); setQ(''); }} />}
      </View>
      {q.length > 1 ? <Catalogue key={q} q={q} /> : !data ? (error ? <Failed text={error} retry={reload} /> : <Loading />) : (
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 12 }}>
          <T kind="title">Catégories</T>
          {data.map((k) => <CategoryBanner key={k.slug} item={k} height={120} />)}
        </ScrollView>
      )}
    </View>
  );
}
