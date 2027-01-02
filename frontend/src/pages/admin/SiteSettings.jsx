import { useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, Check, Palette, Wand2 } from "lucide-react";
import { useAuthedApi } from "@/lib/api";
import { CUSTOM_THEME, PRESETS, STYLES, contrast, isHex, resolveTheme } from "@/lib/themes";
import { useTheme } from "@/context/ThemeContext";
import AiSettings from "@/pages/admin/AiSettings";
import PickupSettings from "@/pages/admin/PickupSettings";
import WMark from "@/components/shop/WMark";

const ThemePreview = ({ resolved }) => {
  const { colors: c, style } = resolved;
  const s = STYLES[style];
  return (
    <div className="theme-preview" style={{ background: c.bg, color: c.text, borderColor: c.border }} aria-hidden="true">
      <div className="tp-bar" style={{ background: c.surface, borderBottom: `1px solid ${c.border}`, fontFamily: s.fonts.display }}>
        <span><b style={{ color: c.accent }}><WMark /></b>MARKET</span>
        <span style={{ width: 16, height: 16, borderRadius: "50%", border: `1px solid ${c.border2}` }} />
      </div>
      <div className="tp-body">
        <div className="tp-title" style={{ fontFamily: s.fonts.display, textTransform: style === "moderne" ? "none" : "uppercase" }}>
          Nouvelle<br /><span style={{ color: c.accent }}>collection</span>
        </div>
        <div style={{ color: c.muted, fontFamily: s.fonts.sans, fontSize: 11, marginBottom: 10 }}>Livraison partout en Tunisie</div>
        <span className="tp-btn" style={{ background: c.accent, color: c.onAccent, borderRadius: s.radius, fontFamily: s.fonts.mono }}>Découvrir</span>
        <div className="tp-cards">
          {[0, 1, 2].map((i) => <span key={i} style={{ background: c.surface, border: `1px solid ${c.border}`, borderRadius: style === "urbain" ? 3 : 8 }} />)}
        </div>
      </div>
    </div>
  );
};

const Swatches = ({ colors }) => (
  <div className="swatches">
    {[colors.bg, colors.surface, colors.accent, colors.text, colors.border].map((col, i) => <span key={i} style={{ background: col }} title={col} />)}
  </div>
);

const ColorField = ({ label, value, onChange, testid }) => {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  return (
    <div className="field color-field">
      <label>{label}</label>
      <div className="flex items-center gap-2">
        <input type="color" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} data-testid={`${testid}-picker`} />
        <input
          className="input mono"
          value={draft}
          maxLength={7}
          onChange={(e) => {
            const v = e.target.value.startsWith("#") ? e.target.value : `#${e.target.value}`;
            setDraft(v);
            if (isHex(v)) onChange(v.toLowerCase());
          }}
          onBlur={() => setDraft(value)}
          data-testid={`${testid}-hex`}
        />
      </div>
    </div>
  );
};

const CustomEditor = ({ custom, onChange }) => {
  const set = (k) => (v) => onChange({ ...custom, [k]: v });
  const textRatio = contrast(custom.text, custom.bg);
  const accentRatio = contrast(custom.accent, custom.bg);
  return (
    <div className="panel custom-editor" data-testid="custom-theme-editor">
      <h3 className="flex items-center gap-2"><Wand2 size={18} className="y" /> Créer mon thème</h3>
      <p className="hint-text">Choisissez 3 couleurs et un style : les autres teintes (cartes, bordures, textes secondaires) sont calculées automatiquement.</p>

      <div className="filter-label">Partir d'un thème existant</div>
      <div className="tabs" style={{ marginBottom: 16 }}>
        {Object.entries(PRESETS).map(([id, t]) => (
          <button key={id} type="button" className="pill" onClick={() => onChange({ bg: t.colors.bg, accent: t.colors.accent.toLowerCase(), text: t.colors.text, style: t.style })}>
            {t.label}
          </button>
        ))}
      </div>

      <div className="grid sm:grid-cols-3 gap-4">
        <ColorField label="Fond" value={custom.bg} onChange={set("bg")} testid="custom-bg" />
        <ColorField label="Couleur principale" value={custom.accent} onChange={set("accent")} testid="custom-accent" />
        <ColorField label="Texte" value={custom.text} onChange={set("text")} testid="custom-text" />
      </div>

      <div className="filter-label">Style</div>
      <div className="tabs" style={{ marginBottom: 8 }}>
        {Object.entries(STYLES).map(([id, s]) => (
          <button key={id} type="button" className={`pill ${custom.style === id ? "active" : ""}`} onClick={() => set("style")(id)} title={s.hint} data-testid={`custom-style-${id}`}>
            {s.label}
          </button>
        ))}
      </div>
      <p className="hint-text">{STYLES[custom.style].hint}</p>

      {(textRatio < 4.5 || accentRatio < 2) && (
        <div className="contrast-warn" data-testid="contrast-warning">
          <AlertTriangle size={16} />
          <span>
            {textRatio < 4.5 && <>Le texte est peu lisible sur ce fond (contraste {textRatio.toFixed(1)}:1, visez au moins 4.5:1). </>}
            {accentRatio < 2 && <>La couleur principale se distingue mal du fond.</>}
          </span>
        </div>
      )}
    </div>
  );
};

const ThemeSection = () => {
  const api = useAuthedApi();
  const { current, saved, preview, resetPreview, remember } = useTheme();
  const [busy, setBusy] = useState(false);
  const dirty = current.theme !== saved.theme
    || (current.theme === CUSTOM_THEME && JSON.stringify(current.custom) !== JSON.stringify(saved.custom));

  // Leaving the tab without saving drops the preview.
  useEffect(() => () => resetPreview(), [resetPreview]);

  const save = async () => {
    setBusy(true);
    try {
      const body = current.theme === CUSTOM_THEME ? current : { theme: current.theme };
      const res = await api("put", "/admin/settings", body);
      remember(res);
      toast.success(`Thème « ${resolveTheme(res.theme, res.custom).label} » appliqué au site`);
    } catch (e) {
      const status = e?.response?.status;
      const detail = e?.response?.data?.detail;
      const reason = status === 404 ? "route introuvable, redémarrez le backend"
        : status === 403 ? "accès réservé à l'administrateur"
        : status === 422 ? "couleurs invalides"
        : typeof detail === "string" ? detail : e?.message;
      toast.error(`Impossible d'enregistrer le thème${reason ? ` : ${reason}` : ""}`);
    } finally {
      setBusy(false);
    }
  };

  const cards = [
    ...Object.entries(PRESETS).map(([id, t]) => ({ id, label: t.label, description: t.description })),
    { id: CUSTOM_THEME, label: "Personnalisé", description: "Votre propre thème : vos couleurs, votre style." },
  ];

  return (
    <section className="settings-section" data-testid="settings-theme">
      <h2 className="flex items-center gap-2"><Palette size={20} className="y" /> Thème du site</h2>
      <p>Cliquez sur un thème pour le prévisualiser, puis enregistrez pour l'appliquer à tous les visiteurs.</p>
      <div className="theme-grid">
        {cards.map(({ id, label, description }) => {
          const resolved = resolveTheme(id, current.custom);
          return (
            <button
              key={id}
              type="button"
              className={`theme-card ${current.theme === id ? "selected" : ""}`}
              onClick={() => preview({ theme: id })}
              aria-pressed={current.theme === id}
              data-testid={`theme-option-${id}`}
            >
              {saved.theme === id && <span className="tc-badge">Actif</span>}
              <ThemePreview resolved={resolved} />
              <h3 className="flex items-center gap-2">{label}{current.theme === id && <Check size={16} className="y" />}</h3>
              <p>{description}</p>
              <div className="flex items-center justify-between">
                <Swatches colors={resolved.colors} />
                <span className="style-tag">{STYLES[resolved.style].label}</span>
              </div>
            </button>
          );
        })}
      </div>

      {current.theme === CUSTOM_THEME && (
        <CustomEditor custom={current.custom} onChange={(custom) => preview({ custom })} />
      )}

      <div className="settings-actions">
        <button className="btn btn-primary" onClick={save} disabled={!dirty || busy} data-testid="theme-save">
          {busy ? "Enregistrement…" : "Enregistrer le thème"}
        </button>
        {dirty && (
          <>
            <button className="btn btn-ghost" onClick={resetPreview} disabled={busy}>Annuler</button>
            <span className="hint">Aperçu visible uniquement par vous tant que ce n'est pas enregistré.</span>
          </>
        )}
      </div>
    </section>
  );
};

export default function SiteSettings() {
  return (
    <div data-testid="admin-settings">
      <PickupSettings />
      <AiSettings />
      <ThemeSection />
    </div>
  );
}
