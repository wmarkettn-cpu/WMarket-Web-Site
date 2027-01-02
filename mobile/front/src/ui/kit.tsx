import { Ionicons } from '@expo/vector-icons';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useState, type ComponentProps, type ReactNode } from 'react';
import {
  ActivityIndicator, FlatList, KeyboardAvoidingView, Modal, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View,
  type StyleProp, type TextInputProps, type TextStyle, type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { img } from '@/lib/format';
import { useColors } from '@/lib/theme';

export type IconName = ComponentProps<typeof Ionicons>['name'];
export const Icon = ({ name, size = 22, color }: { name: IconName; size?: number; color?: string }) => {
  const c = useColors();
  return <Ionicons name={name} size={size} color={color || c.text} />;
};

const KINDS = {
  title: { fontSize: 24, lineHeight: 30, fontWeight: '700' }, h2: { fontSize: 18, lineHeight: 24, fontWeight: '700' },
  body: { fontSize: 15, lineHeight: 22 }, bold: { fontSize: 15, lineHeight: 22, fontWeight: '600' }, small: { fontSize: 13, lineHeight: 18 },
} as const;
export function T({ kind = 'body', color, center, style, children, lines, label }: {
  kind?: keyof typeof KINDS; color?: 'muted' | 'accent' | 'danger' | 'soft'; center?: boolean; style?: StyleProp<TextStyle>; children: ReactNode; lines?: number; label?: string;
}) {
  const c = useColors();
  return (
    <Text numberOfLines={lines} accessibilityLabel={label} accessibilityRole={kind === 'title' || kind === 'h2' ? 'header' : undefined}
      style={[KINDS[kind], { color: color ? c[color] : c.text }, center && { textAlign: 'center' }, style]}>{children}</Text>
  );
}

export function Btn({ title, onPress, kind = 'primary', busy, disabled, icon, small, style }: {
  title: string; onPress: () => void; kind?: 'primary' | 'ghost' | 'danger'; busy?: boolean; disabled?: boolean; icon?: IconName; small?: boolean; style?: StyleProp<ViewStyle>;
}) {
  const c = useColors();
  const off = disabled || busy;
  const color = kind === 'primary' ? c.onAccent : kind === 'danger' ? c.danger : c.text;
  return (
    <Pressable onPress={onPress} disabled={off} accessibilityRole="button" accessibilityLabel={title} accessibilityState={{ disabled: !!off, busy: !!busy }}
      style={({ pressed }) => [s.btn, small && s.btnSmall, kind === 'primary' ? { backgroundColor: c.accent } : { borderWidth: 1, borderColor: kind === 'danger' ? c.danger : c.border },
        { opacity: off ? 0.5 : pressed ? 0.8 : 1 }, style]}>
      {busy ? <ActivityIndicator color={color} /> : <>
        {icon && <Ionicons name={icon} size={small ? 16 : 19} color={color} />}
        <Text style={{ color, fontSize: small ? 14 : 16, fontWeight: '600', flexShrink: 1, textAlign: 'center' }}>{title}</Text>
      </>}
    </Pressable>
  );
}

export const IconBtn = ({ name, onPress, label, badge, color, style }: { name: IconName; onPress: () => void; label: string; badge?: number; color?: string; style?: StyleProp<ViewStyle> }) => {
  const c = useColors();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={[s.iconBtn, style]}>
      <Icon name={name} color={color} />
      {!!badge && <View style={[s.badge, { backgroundColor: c.accent }]}><Text style={{ color: c.onAccent, fontSize: 11, fontWeight: '700' }}>{badge > 99 ? '99+' : badge}</Text></View>}
    </Pressable>
  );
};

export function Field({ label, error, style, ...props }: { label: string; error?: string } & TextInputProps) {
  const c = useColors();
  return (
    <View style={{ gap: 6 }}>
      <T kind="small" color="soft">{label}</T>
      <TextInput accessibilityLabel={label} placeholderTextColor={c.muted} selectionColor={c.accent} {...props}
        style={[s.input, { backgroundColor: c.surface, borderColor: error ? c.danger : c.border, color: c.text }, props.multiline && { minHeight: 84, textAlignVertical: 'top', paddingTop: 12 }, style]} />
      {!!error && <T kind="small" color="danger">{error}</T>}
    </View>
  );
}

/** A choice in a long list, in a page that slides up, with a search box. */
export function Select({ label, value, options, onChange, placeholder = 'Choisir', search }: {
  label: string; value: string; options: { value: string; label: string; hint?: string }[]; onChange: (v: string) => void; placeholder?: string; search?: boolean;
}) {
  const c = useColors();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const fold = (t: string) => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const shown = q ? options.filter((o) => fold(`${o.label} ${o.hint || ''}`).includes(fold(q.trim()))) : options;
  const current = options.find((o) => o.value === value);
  const close = () => { setOpen(false); setQ(''); };
  return (
    <View style={{ gap: 6 }}>
      <T kind="small" color="soft">{label}</T>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={`${label} : ${current?.label || placeholder}`}
        style={[s.input, s.row, { backgroundColor: c.surface, borderColor: c.border, justifyContent: 'space-between' }]}>
        <T color={current ? undefined : 'muted'} lines={1} style={{ flex: 1 }}>{current?.label || placeholder}</T>
        <Icon name="chevron-down" size={18} color={c.muted} />
      </Pressable>
      <Sheet open={open} onClose={close} title={label}>
        {search && <View style={{ paddingHorizontal: 16, paddingBottom: 8 }}>
          <TextInput value={q} onChangeText={setQ} placeholder="Rechercher…" accessibilityLabel="Rechercher" placeholderTextColor={c.muted} autoCorrect={false}
            style={[s.input, { backgroundColor: c.surface, borderColor: c.border, color: c.text }]} />
        </View>}
        <FlatList data={shown} keyExtractor={(o) => o.value} keyboardShouldPersistTaps="handled" ListEmptyComponent={<T center color="muted" style={{ padding: 24 }}>Aucun résultat</T>}
          renderItem={({ item }) => (
            <Pressable onPress={() => { onChange(item.value); close(); }} accessibilityRole="button" accessibilityState={{ selected: item.value === value }}
              style={[s.row, { paddingHorizontal: 20, minHeight: 50, paddingVertical: 8, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.border }]}>
              <View style={{ flex: 1 }}><T>{item.label}</T>{!!item.hint && <T kind="small" color="muted">{item.hint}</T>}</View>
              {item.value === value && <Icon name="checkmark" size={20} color={c.accent} />}
            </Pressable>
          )} />
      </Sheet>
    </View>
  );
}

export function Sheet({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode }) {
  const c = useColors();
  const { top, bottom } = useSafeAreaInsets();
  return (
    <Modal visible={open} onRequestClose={onClose} animationType="slide" transparent>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1 }}>
        <Pressable style={{ height: top + 60, backgroundColor: 'rgba(0,0,0,.55)' }} onPress={onClose} accessibilityLabel="Fermer" />
        <View style={{ flex: 1, backgroundColor: 'rgba(0,0,0,.55)' }}>
          <View style={{ flex: 1, backgroundColor: c.bg, borderTopLeftRadius: 18, borderTopRightRadius: 18, paddingBottom: bottom }}>
            <View style={[s.row, { justifyContent: 'space-between', paddingLeft: 20, paddingRight: 8, paddingVertical: 8 }]}>
              <T kind="h2">{title}</T><IconBtn name="close" label="Fermer" onPress={onClose} />
            </View>
            <View style={{ flex: 1 }}>{children}</View>
            {footer && <View style={{ padding: 16, borderTopWidth: 1, borderColor: c.border }}>{footer}</View>}
          </View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

export const Pill = ({ label, active, onPress, off }: { label: string; active?: boolean; onPress: () => void; off?: boolean }) => {
  const c = useColors();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ selected: !!active }} accessibilityLabel={off ? `${label}, épuisé` : label} hitSlop={4}
      style={[s.pill, { borderColor: active ? c.accent : c.border, backgroundColor: active ? c.tint : 'transparent' }]}>
      <Text style={{ color: off ? c.muted : c.text, fontSize: 14, fontWeight: active ? '700' : '500', textDecorationLine: off ? 'line-through' : 'none' }}>{label}</Text>
    </Pressable>
  );
};

/** A choice with a title and an explanation (address, payment, delivery...). */
export const Option = ({ title, hint, active, onPress, icon, disabled }: { title: string; hint?: string; active: boolean; onPress: () => void; icon?: IconName; disabled?: boolean }) => {
  const c = useColors();
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="radio" accessibilityState={{ checked: active, disabled: !!disabled }}
      style={[s.card, s.row, { gap: 12, backgroundColor: active ? c.tint : c.surface, borderColor: active ? c.accent : c.border, opacity: disabled ? 0.5 : 1 }]}>
      {icon && <Icon name={icon} size={20} color={active ? c.accent : c.muted} />}
      <View style={{ flex: 1 }}><T kind="bold">{title}</T>{!!hint && <T kind="small" color="muted">{hint}</T>}</View>
      <Icon name={active ? 'radio-button-on' : 'radio-button-off'} size={20} color={active ? c.accent : c.muted} />
    </Pressable>
  );
};

export const Check = ({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) => {
  const c = useColors();
  return (
    <Pressable onPress={() => onChange(!checked)} accessibilityRole="checkbox" accessibilityState={{ checked }} style={[s.row, { gap: 12, paddingVertical: 8, alignItems: 'flex-start' }]}>
      <Icon name={checked ? 'checkbox' : 'square-outline'} color={checked ? c.accent : c.muted} /><T style={{ flex: 1 }}>{label}</T>
    </Pressable>
  );
};

export const Card = ({ children, style, onPress, label }: { children: ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; label?: string }) => {
  const c = useColors();
  const look = [s.card, { backgroundColor: c.surface, borderColor: c.border }, style];
  return onPress ? <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={look}>{children}</Pressable> : <View style={look}>{children}</View>;
};

export const Line = ({ label, value, strong, accent }: { label: string; value: string; strong?: boolean; accent?: boolean }) => (
  <View style={[s.row, { justifyContent: 'space-between', gap: 12, paddingVertical: 4 }]}>
    <T kind={strong ? 'bold' : 'body'} color={strong ? undefined : 'soft'} style={{ flexShrink: 1 }}>{label}</T>
    <T kind={strong ? 'h2' : 'body'} color={accent ? 'accent' : undefined}>{value}</T>
  </View>
);

const GOOD = ['livree', 'acceptee', 'convertie', 'terminee', 'soldee', 'payee', 'expediee', 'offre'], BAD = ['annulee', 'refusee', 'retard'];
export const Status = ({ status, labels }: { status: string; labels: Record<string, string> }) => {
  const c = useColors();
  const color = BAD.includes(status) ? c.danger : GOOD.includes(status) ? c.accent : c.soft;
  return <View style={{ borderWidth: 1, borderColor: color, borderRadius: 20, paddingHorizontal: 10, paddingVertical: 3 }}><Text style={{ color, fontSize: 12, fontWeight: '600' }}>{labels[status] || status}</Text></View>;
};

export const Stars = ({ value, size = 16, onChange }: { value: number; size?: number; onChange?: (n: number) => void }) => {
  const c = useColors();
  return (
    <View style={s.row} accessible={!onChange} accessibilityLabel={onChange ? undefined : `${value} sur 5`}>
      {[1, 2, 3, 4, 5].map((n) => {
        const star = <Icon key={n} name={n <= Math.round(value) ? 'star' : 'star-outline'} size={size} color={c.accent} />;
        return onChange ? <Pressable key={n} onPress={() => onChange(n)} accessibilityRole="button" accessibilityLabel={`${n} sur 5`} style={{ padding: 6 }}>{star}</Pressable> : star;
      })}
    </View>
  );
};

export const Photo = ({ src, style, fit = 'cover', size }: { src?: string; style: any; fit?: 'cover' | 'contain'; size?: 200 | 500 | 1100 }) => {
  const c = useColors();
  return <Image source={img(src, size)} recyclingKey={src} contentFit={fit} transition={150} style={[{ backgroundColor: c.surface2 }, style]} accessibilityIgnoresInvertColors />;
};

export const Loading = () => <View style={s.center}><ActivityIndicator size="large" color={useColors().accent} accessibilityLabel="Chargement" /></View>;

export const Empty = ({ icon, title, text, action, onAction }: { icon: IconName; title: string; text?: string; action?: string; onAction?: () => void }) => (
  <View style={s.center}>
    <Icon name={icon} size={44} color={useColors().muted} />
    <T kind="h2" center>{title}</T>
    {!!text && <T center color="muted">{text}</T>}
    {action && onAction && <Btn title={action} onPress={onAction} style={{ marginTop: 8, paddingHorizontal: 28 }} />}
  </View>
);
export const Failed = ({ text, retry }: { text: string; retry: () => void }) => <Empty icon="cloud-offline-outline" title="Chargement impossible" text={text} action="Réessayer" onAction={retry} />;

/** A page that scrolls, with an optional bar of buttons at the bottom. */
export function Page({ children, footer, refreshing, onRefresh, top }: { children: ReactNode; footer?: ReactNode; refreshing?: boolean; onRefresh?: () => void; top?: boolean }) {
  const c = useColors();
  const insets = useSafeAreaInsets();
  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={top ? 0 : insets.top + 44} style={{ flex: 1, backgroundColor: c.bg }}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, paddingTop: top ? insets.top + 16 : 16, paddingBottom: footer ? 24 : insets.bottom + 32, gap: 14 }}
        refreshControl={onRefresh ? <RefreshControl refreshing={!!refreshing} onRefresh={onRefresh} tintColor={c.accent} /> : undefined}>{children}</ScrollView>
      {footer && <View style={{ paddingHorizontal: 16, paddingTop: 12, paddingBottom: insets.bottom + 12, gap: 8, borderTopWidth: 1, borderColor: c.border, backgroundColor: c.bg }}>{footer}</View>}
    </KeyboardAvoidingView>
  );
}

export const goBack = () => (router.canGoBack() ? router.back() : router.replace('/'));

export const s = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  btn: { minHeight: 50, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 10, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 },
  btnSmall: { minHeight: 44, paddingHorizontal: 14, paddingVertical: 6 },
  iconBtn: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  badge: { position: 'absolute', top: 3, right: 1, minWidth: 18, height: 18, borderRadius: 9, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 },
  input: { minHeight: 48, borderWidth: 1, borderRadius: 10, paddingHorizontal: 14, fontSize: 16 },
  pill: { minWidth: 48, minHeight: 40, borderWidth: 1, borderRadius: 10, paddingHorizontal: 14, alignItems: 'center', justifyContent: 'center' },
  card: { borderWidth: 1, borderRadius: 14, padding: 14 },
  center: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', padding: 32, gap: 10 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
});
