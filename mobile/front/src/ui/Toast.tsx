import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useColors } from '@/lib/theme';

const Context = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(Context);

/** A short message at the top of the screen. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const c = useColors();
  const { top } = useSafeAreaInsets();
  const [msg, setMsg] = useState<{ text: string; bad: boolean } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const show = useCallback((text: string, bad = false) => {
    clearTimeout(timer.current);
    setMsg({ text, bad });
    timer.current = setTimeout(() => setMsg(null), bad ? 6000 : 2800);
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <Context.Provider value={show}>
      {children}
      {msg && (
        <View style={[s.wrap, { top: top + 10 }]} accessibilityLiveRegion="polite" accessibilityRole="alert">
          <View style={[s.box, { backgroundColor: c.surface2, borderColor: msg.bad ? c.danger : c.accent }]}>
            <Text style={{ color: c.text, fontSize: 15, lineHeight: 21 }}>{msg.text}</Text>
          </View>
        </View>
      )}
    </Context.Provider>
  );
}
const s = StyleSheet.create({
  wrap: { position: 'absolute', left: 16, right: 16, alignItems: 'center', pointerEvents: 'none' },
  box: { borderWidth: 1, borderRadius: 12, paddingVertical: 12, paddingHorizontal: 16, maxWidth: 480 },
});
