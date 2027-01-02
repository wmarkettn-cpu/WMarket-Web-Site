import { Stack, useLocalSearchParams } from 'expo-router';
import { useMemo } from 'react';
import { Catalogue } from '@/ui/Catalogue';

export default function CataloguePage() {
  const { titre, category, promo, stock } = useLocalSearchParams<{ titre?: string; category?: string; promo?: string; stock?: string }>();
  const base = useMemo(() => ({ ...(category ? { category: [category] } : {}), ...(promo ? { promo: [promo] } : {}), ...(stock ? { stock: [stock] } : {}) }), [category, promo, stock]);
  return <><Stack.Screen options={{ title: titre || 'Tous les articles' }} /><Catalogue base={base} /></>;
}
