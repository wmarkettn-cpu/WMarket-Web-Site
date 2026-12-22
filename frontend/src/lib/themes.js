// Site themes. Every theme is a palette + a style; applyTheme() writes the palette as CSS
// variables on <html> and the style as data-style (fonts/shapes, see App.css).
// The custom theme only needs 3 colours: the rest of its palette is derived.
export const DEFAULT_THEME = "urbain";
export const CUSTOM_THEME = "custom";
export const THEME_STORAGE_KEY = "wm-theme";

export const STYLES = {
  urbain: {
    label: "Urbain",
    hint: "Condensé, angles droits",
    fonts: { display: '"Archivo Narrow", "Arial Narrow", "Helvetica Neue", Helvetica, sans-serif', mono: '"Courier Prime", "Courier New", Courier, monospace', sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif' },
    radius: "2px",
  },
  raffine: {
    label: "Raffiné",
    hint: "Serif élégant, formes arrondies",
    fonts: { display: '"Playfair Display", Georgia, "Times New Roman", serif', mono: '"Montserrat", "Helvetica Neue", Arial, sans-serif', sans: '"Montserrat", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif' },
    radius: "999px",
  },
  moderne: {
    label: "Moderne",
    hint: "Sans-serif net, coins doux",
    fonts: { display: '"Poppins", "Helvetica Neue", Arial, sans-serif', mono: '"Poppins", "Helvetica Neue", Arial, sans-serif', sans: '"Poppins", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif' },
    radius: "8px",
  },
};

export const PRESETS = {
  urbain: {
    label: "Urbain",
    description: "Le thème d'origine : noir profond et jaune vif, typographie condensée style streetwear.",
    style: "urbain",
    // Exact original values, so the default look does not move.
    colors: { bg: "#0a0a0a", surface: "#151515", surface2: "#1f1f1f", accent: "#FFD300", accentDim: "#C9A700", text: "#f2f2f0", muted: "#9a9a9a", border: "#2b2b2b", text2: "#d0d0d0", text3: "#777777", border2: "#444444", accentTint: "#1a1808" },
  },
  elegance: {
    label: "Élégance",
    description: "Bleu nuit, or champagne et ivoire, typographie serif raffinée. Un rendu haut de gamme qui inspire confiance.",
    style: "raffine",
    colors: { bg: "#0f1623", surface: "#172031", surface2: "#1f2a3e", accent: "#c9a96e", accentDim: "#a88a52", text: "#f5f1e8", muted: "#9aa3b2", border: "#2a3548" },
  },
  ivoire: {
    label: "Ivoire",
    description: "Thème clair et lumineux : fond crème, texte anthracite, accents bronze. Met les photos produits en valeur, style boutique moderne.",
    style: "moderne",
    colors: { bg: "#faf7f2", surface: "#ffffff", surface2: "#f1ece3", accent: "#8a5a2b", accentDim: "#6e4620", text: "#1d1a16", muted: "#6f685e", border: "#e3dbcd" },
  },
  bordeaux: {
    label: "Bordeaux",
    description: "Lie-de-vin profond et or rose, chaleureux et luxueux. Idéal pour la mode, la beauté et les parfums.",
    style: "raffine",
    colors: { bg: "#1a0d12", surface: "#25131a", surface2: "#301a22", accent: "#e8a990", accentDim: "#c98a72", text: "#f9efe9", muted: "#b89ca3", border: "#3d2530" },
  },
};

export const DEFAULT_CUSTOM = { bg: "#101418", accent: "#2bb673", text: "#f4f6f5", style: "moderne" };

const HEX = /^#[0-9a-f]{6}$/i;
export const isHex = (v) => typeof v === "string" && HEX.test(v);
export const isTheme = (id) => id === CUSTOM_THEME || Object.prototype.hasOwnProperty.call(PRESETS, id);

export function sanitizeCustom(c) {
  const d = DEFAULT_CUSTOM;
  return {
    bg: isHex(c?.bg) ? c.bg : d.bg,
    accent: isHex(c?.accent) ? c.accent : d.accent,
    text: isHex(c?.text) ? c.text : d.text,
    style: STYLES[c?.style] ? c.style : d.style,
  };
}

// ---------- colour maths ----------
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const toHex = (c) => `#${c.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("")}`;
const mix = (a, b, t) => { const x = rgb(a), y = rgb(b); return toHex(x.map((v, i) => v + (y[i] - v) * t)); };
const lum = (hex) => {
  const [r, g, b] = rgb(hex).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const hsl = (hex) => {
  const [r, g, b] = rgb(hex).map((v) => v / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
  let h = 0, s = 0;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h *= 60;
  }
  return `${Math.round(h)} ${Math.round(s * 100)}% ${Math.round(l * 100)}%`;
};

// Full palette from the given colours; missing entries are derived from bg/text/accent.
export function palette(c) {
  const { bg, text, accent } = c;
  const p = {
    surface: mix(bg, text, 0.05),
    surface2: mix(bg, text, 0.09),
    border: mix(bg, text, 0.14),
    border2: mix(bg, text, 0.24),
    muted: mix(bg, text, 0.58),
    text2: mix(bg, text, 0.84),
    text3: mix(bg, text, 0.45),
    accentDim: mix(accent, bg, 0.22),
    accentTint: mix(bg, accent, 0.08),
    ...c,
  };
  p.onAccent = contrast(accent, bg) >= contrast(accent, text) ? bg : text;
  p.dark = lum(bg) < 0.4;
  return p;
}

export function resolveTheme(id, custom) {
  if (id === CUSTOM_THEME) {
    const c = sanitizeCustom(custom);
    return { id, label: "Personnalisé", style: c.style, colors: palette(c) };
  }
  const t = PRESETS[id] || PRESETS[DEFAULT_THEME];
  return { id: PRESETS[id] ? id : DEFAULT_THEME, label: t.label, style: t.style, colors: palette(t.colors) };
}

export function themeVars({ style, colors: p }) {
  const s = STYLES[style] || STYLES.urbain;
  return {
    "--noir": p.bg, "--noir-2": p.surface, "--noir-3": p.surface2,
    "--jaune": p.accent, "--jaune-dim": p.accentDim,
    "--blanc": p.text, "--gris": p.muted, "--ligne": p.border,
    "--ligne-2": p.border2, "--texte-2": p.text2, "--texte-3": p.text3,
    "--accent-tint": p.accentTint, "--sur-accent": p.onAccent,
    "--noir-rgb": rgb(p.bg).join(", "), "--jaune-rgb": rgb(p.accent).join(", "),
    "--display": s.fonts.display, "--mono": s.fonts.mono, "--sans": s.fonts.sans,
    // shadcn/ui tokens
    "--background": hsl(p.bg), "--foreground": hsl(p.text),
    "--card": hsl(p.surface), "--card-foreground": hsl(p.text),
    "--popover": hsl(p.surface), "--popover-foreground": hsl(p.text),
    "--primary": hsl(p.accent), "--primary-foreground": hsl(p.onAccent),
    "--secondary": hsl(p.surface2), "--secondary-foreground": hsl(p.text),
    "--muted": hsl(p.surface2), "--muted-foreground": hsl(p.muted),
    "--accent": hsl(p.surface2), "--accent-foreground": hsl(p.text),
    "--border": hsl(p.border), "--input": hsl(p.border), "--ring": hsl(p.accent),
  };
}

// Writes the theme on <html>. public/theme-boot.js replays the same from localStorage before React loads.
export function applyTheme(resolved) {
  const root = document.documentElement;
  const mode = resolved.colors.dark ? "dark" : "light";
  Object.entries(themeVars(resolved)).forEach(([k, v]) => root.style.setProperty(k, v));
  root.setAttribute("data-style", resolved.style);
  root.setAttribute("data-mode", mode);
  root.style.colorScheme = mode;
}

// Colours handed to Clerk's sign-in / account widgets.
export function clerkVariables({ style, colors: p }) {
  return {
    colorPrimary: p.accent,
    colorPrimaryForeground: p.onAccent,
    colorBackground: p.surface,
    colorForeground: p.text,
    colorInput: p.bg,
    colorInputForeground: p.text,
    colorBorder: p.border,
    borderRadius: style === "urbain" ? "2px" : "6px",
  };
}
