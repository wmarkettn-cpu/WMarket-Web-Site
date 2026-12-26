import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Send, Sparkles } from "lucide-react";
import { useAuthedApi, apiError } from "@/lib/api";

const NOTES = {
  gemini: "Gratuit dans la limite d'un quota. Google peut utiliser les photos envoyées pour améliorer ses produits, et des personnes peuvent les relire.",
  groq: "Gratuit : environ 100 analyses par jour. Lit les 2 premières photos seulement. À ne pas confondre avec Grok.",
  openrouter: "Gratuit : environ 50 analyses par jour. Le modèle change d'une analyse à l'autre, la qualité aussi. Selon le modèle, les photos peuvent servir à l'entraînement.",
  claude: "Payant : chaque analyse est facturée sur ton crédit Anthropic. Les photos sont conservées 30 jours.",
  grok: "Payant : chaque analyse est facturée sur ton crédit xAI. Les photos sont conservées 30 jours.",
};

// The AI that reads product photos in the product form. Its keys are server environment variables
export default function AiSettings() {
  const api = useAuthedApi();
  const [s, setS] = useState(null);
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    setFailed("");
    return api("get", "/admin/ai/settings").then(setS).catch((e) => setFailed(apiError(e, "Chargement impossible")));
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const choose = async (p) => {
    setBusy(`choose-${p.id}`);
    try {
      setS(await api("put", "/admin/ai/settings", { provider: p.id }));
      toast.success(`${p.name} lira les photos des produits`);
    } catch (e) { toast.error(apiError(e, "Enregistrement impossible")); }
    finally { setBusy(""); }
  };

  const test = async (p) => {
    setBusy(`test-${p.id}`);
    try {
      await api("post", "/admin/ai/test", { provider: p.id });
      toast.success(`${p.name} fonctionne`);
    } catch (e) { toast.error(apiError(e, "Test impossible")); }
    finally { setBusy(""); }
  };

  return (
    <section className="settings-section" data-testid="settings-ai">
      <h2 className="flex items-center gap-2"><Sparkles size={20} className="y" /> Analyse des photos de produits</h2>
      <p>Choisis l'IA qui remplit la fiche produit à partir des photos.</p>
      {failed && <div className="empty">{failed} <button className="btn btn-ghost btn-sm" onClick={load}>Réessayer</button></div>}
      {!s && !failed && <div className="empty">Chargement…</div>}
      {s && (
        <div className="grid md:grid-cols-2 gap-4">
          {s.providers.map((p) => {
            const used = s.provider === p.id;
            return (
              <div key={p.id} className="panel" style={{ padding: 16, ...(used ? { borderColor: "var(--jaune)" } : {}) }} data-testid={`ai-provider-${p.id}`}>
                <div className="flex items-center gap-2 flex-wrap">
                  <b>{p.name}</b>
                  {used && <span className="notif-chip ok">utilisée</span>}
                  {!p.configured && <span className="notif-chip ko">clé manquante</span>}
                </div>
                <div className="meta mt-2">{NOTES[p.id]}</div>
                <div className="meta mt-2" style={{ overflowWrap: "anywhere" }}>{p.configured ? `Modèle : ${p.model}` : `À définir sur le serveur : ${p.key}`}</div>
                <div className="flex gap-2 flex-wrap mt-3">
                  {!used && <button className="btn btn-primary btn-sm" disabled={!!busy || !p.configured} onClick={() => choose(p)} data-testid={`ai-choose-${p.id}`}>Utiliser cette IA</button>}
                  <button className="btn btn-ghost btn-sm" disabled={!!busy || !p.configured} onClick={() => test(p)} data-testid={`ai-test-${p.id}`}>
                    <Send size={13} /> {busy === `test-${p.id}` ? "Test en cours…" : "Tester"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
