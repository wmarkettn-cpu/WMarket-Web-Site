import { useEffect, useState } from "react";
import { useAuthedApi, apiError } from "@/lib/api";

/** The client's phone number, kept in their WMARKET profile. Shown inside Clerk's account window, above the
 *  site's own messages: the result is written in the form. */
export default function PhoneForm() {
  const api = useAuthedApi();
  const [saved, setSaved] = useState(null); // null: not loaded yet
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null); // { ok, text }
  useEffect(() => {
    api("get", "/me").then((me) => { setSaved(me.phone); setPhone(me.phone); })
      .catch(() => setMessage({ ok: false, text: "Profil indisponible : ferme cette fenêtre et réessaie." }));
  }, [api]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setMessage(null);
    try {
      const r = await api("put", "/me/phone", { phone });
      setSaved(r.phone); setPhone(r.phone);
      setMessage({ ok: true, text: r.phone ? "Numéro enregistré." : "Numéro supprimé de ton profil." });
    } catch (err) { setMessage({ ok: false, text: apiError(err, "Enregistrement impossible") }); }
    finally { setBusy(false); }
  };

  return (
    <form onSubmit={submit} data-testid="profile-phone-form">
      <h2 className="mb-2" style={{ fontSize: 17, fontWeight: 700 }}>Téléphone</h2>
      <p className="meta mb-4">Il remplit tes commandes et tes précommandes, et nous permet de t'appeler pour les confirmer.</p>
      <div className="field"><label htmlFor="profile-phone">Numéro de téléphone</label>
        <input id="profile-phone" className="input" type="tel" autoComplete="tel" maxLength={20} placeholder="+216 20 000 000" value={phone} disabled={saved === null}
          onChange={(e) => { setPhone(e.target.value); setMessage(null); }} data-testid="profile-phone" />
      </div>
      <button className="btn btn-primary btn-sm" disabled={busy || saved === null || phone.trim() === saved} data-testid="profile-phone-save">{busy ? "Enregistrement…" : "Enregistrer"}</button>
      {message && <p className={`mt-3 text-sm ${message.ok ? "y" : ""}`} role={message.ok ? "status" : "alert"} data-testid="profile-phone-message">{message.text}</p>}
    </form>
  );
}
