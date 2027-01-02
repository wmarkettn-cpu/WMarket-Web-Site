import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { API } from './config';

/** The colours follow the theme chosen in Admin > Paramètres du site (same palettes as frontend/src/lib/themes.js). */
type Base = { bg: string; accent: string; text: string };
const PRESETS: Record<string, Base> = {
  urbain: { bg: '#0a0a0a', accent: '#FFD300', text: '#f2f2f0' },
  elegance: { bg: '#0f1623', accent: '#c9a96e', text: '#f5f1e8' },
  ivoire: { bg: '#faf7f2', accent: '#8a5a2b', text: '#1d1a16' },
  bordeaux: { bg: '#1a0d12', accent: '#e8a990', text: '#f9efe9' },
};
const DEFAULT: Base = { bg: '#101418', accent: '#0ec767', text: '#f4f6f5' };
const HEX = /^#[0-9a-f]{6}$/i;

const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const mix = (a: string, b: string, t: number) => {
  const y = rgb(b);
  return `#${rgb(a).map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('')}`;
};
const lum = (hex: string) => {
  const [r, g, b] = rgb(hex).map((v) => { const x = v / 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };

const palette = ({ bg, accent, text }: Base) => {
  const dark = lum(bg) < 0.4;
  return {
    bg, accent, text, dark,
    surface: dark ? mix(bg, text, 0.05) : '#ffffff', surface2: mix(bg, text, 0.09), border: mix(bg, text, 0.14), muted: mix(bg, text, 0.62),
    soft: mix(bg, text, 0.84), tint: mix(bg, accent, 0.14), onAccent: contrast(accent, bg) >= contrast(accent, text) ? bg : text,
    danger: dark ? '#ff7b72' : '#b3261e',
  };
};
export type Colors = ReturnType<typeof palette>;

const baseOf = (s: { theme?: string; custom?: Partial<Base> } | null): Base => {
  if (!s) return DEFAULT;
  if (s.theme && PRESETS[s.theme]) return PRESETS[s.theme];
  const c = s.custom || {};
  const ok = (v: string | undefined, d: string) => (v && HEX.test(v) ? v : d);
  return { bg: ok(c.bg, DEFAULT.bg), accent: ok(c.accent, DEFAULT.accent), text: ok(c.text, DEFAULT.text) };
};

const KEY = 'wm-config';
const Context = createContext<Colors>(palette(DEFAULT));

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<{ theme?: string; custom?: Partial<Base>} | null>(null);
  useEffect(() => {
    let fresh = false;
    AsyncStorage.getItem(KEY).then((s) => { if (s && !fresh) setConfig(JSON.parse(s)); }).catch(() => {});
    fetch(`${API}/config`).then((r) => (r.ok ? r.json() : Promise.reject())).then((c) => {
      fresh = true;
      setConfig(c);
      AsyncStorage.setItem(KEY, JSON.stringify(c)).catch(() => {});
    }).catch(() => {});
  }, []);
  const value = useMemo(() => palette(baseOf(config)), [config]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export const useColors = () => useContext(Context);
