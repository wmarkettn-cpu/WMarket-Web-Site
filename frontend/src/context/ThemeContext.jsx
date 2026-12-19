import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import { API } from "@/lib/api";
import { DEFAULT_THEME, THEME_STORAGE_KEY, applyTheme, isTheme, resolveTheme, sanitizeCustom, themeVars } from "@/lib/themes";

const ThemeContext = createContext(null);

// A selection is { theme, custom }: the chosen theme id and the custom theme's colours.
const normalize = (s) => ({ theme: isTheme(s?.theme) ? s.theme : DEFAULT_THEME, custom: sanitizeCustom(s?.custom) });

const cached = () => {
  try {
    return normalize(JSON.parse(localStorage.getItem(THEME_STORAGE_KEY) || "{}"));
  } catch {
    return normalize({});
  }
};

export function ThemeProvider({ children }) {
  // `saved` is what the server stores; `current` is what is shown (may be an admin preview).
  const [saved, setSaved] = useState(cached);
  const [current, setCurrent] = useState(saved);
  const savedRef = useRef(saved);

  const remember = useCallback((s) => {
    const sel = normalize(s);
    savedRef.current = sel;
    setSaved(sel);
    setCurrent(sel);
  }, []);

  useEffect(() => {
    axios.get(`${API}/settings`).then((r) => remember(r.data)).catch(() => {});
  }, [remember]);

  const resolved = useMemo(() => resolveTheme(current.theme, current.custom), [current]);

  useEffect(() => { applyTheme(resolved); }, [resolved]);

  // Only the saved theme goes to the boot cache, so a preview never sticks after a reload.
  useEffect(() => {
    const r = resolveTheme(saved.theme, saved.custom);
    const boot = { vars: themeVars(r), style: r.style, mode: r.colors.dark ? "dark" : "light" };
    try { localStorage.setItem(THEME_STORAGE_KEY, JSON.stringify({ ...saved, ...boot })); } catch { /* private mode */ }
  }, [saved]);

  const preview = useCallback((s) => setCurrent((c) => normalize({ ...c, ...s })), []);
  const resetPreview = useCallback(() => setCurrent(savedRef.current), []);

  return (
    <ThemeContext.Provider value={{ current, saved, resolved, preview, resetPreview, remember }}>
      {children}
    </ThemeContext.Provider>
  );
}

export const useTheme = () => useContext(ThemeContext);
