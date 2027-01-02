import { Tabs } from 'expo-router/js-tabs';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useCart } from '@/lib/cart';
import { useColors } from '@/lib/theme';
import { Icon, type IconName } from '@/ui/kit';

const TABS: [string, string, IconName, IconName][] = [
  ['index', 'Accueil', 'home-outline', 'home'], ['boutique', 'Boutique', 'search-outline', 'search'], ['favoris', 'Favoris', 'heart-outline', 'heart'],
  ['panier', 'Panier', 'bag-outline', 'bag'], ['compte', 'Compte', 'person-outline', 'person'],
];

export default function Layout() {
  const c = useColors();
  const { count } = useCart();
  const { bottom } = useSafeAreaInsets();
  return (
    <Tabs screenOptions={{
      headerShown: false, tabBarActiveTintColor: c.accent, tabBarInactiveTintColor: c.muted, sceneStyle: { backgroundColor: c.bg },
      tabBarLabelStyle: { fontSize: 11, lineHeight: 15 }, tabBarStyle: { height: 58 + bottom, backgroundColor: c.surface, borderTopColor: c.border }, tabBarBadgeStyle: { backgroundColor: c.accent, color: c.onAccent },
    }}>
      {TABS.map(([name, title, off, on]) => (
        <Tabs.Screen key={name} name={name} options={{
          title, tabBarBadge: name === 'panier' && count ? count : undefined,
          tabBarIcon: ({ focused, color }) => <Icon name={focused ? on : off} color={String(color)} size={23} />,
        }} />
      ))}
    </Tabs>
  );
}
