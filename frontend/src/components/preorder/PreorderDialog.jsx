import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Show } from "@clerk/react";
import { toast } from "sonner";
import { X, Minus, Plus, CheckCircle2 } from "lucide-react";
import { useAuthedApi, apiError, imgUrl, tnd } from "@/lib/api";
import PreorderContact, { usePreorderContact } from "@/components/preorder/PreorderContact";

function Form({ product: p, option: initial, onDone }) {
  const api = useAuthedApi();
  const [contact, setContact, phoneOk] = usePreorderContact();
  const [option, setOption] = useState(initial || "");
  const [qty, setQty] = useState(1);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (!phoneOk) return toast.error("Numéro de téléphone invalide");
    setBusy(true);
    try { onDone(await api("post", "/preorders", { product_id: p.id, option, qty, customer: contact, note })); }
    catch (err) { toast.error(apiError(err, "Précommande impossible")); }
    finally { setBusy(false); }
  };

  return (
    <form onSubmit={submit} data-testid="preorder-form">
      <div className="flex gap-3 items-center mb-4">
        <img src={imgUrl(p.images?.[0])} alt="" className="w-14 h-14 object-cover rounded-sm bg-white" />
        <div><b>{p.name}</b><div className="meta">{tnd(p.price)} · actuellement épuisé</div></div>
      </div>
      <div className="flex gap-4 items-end flex-wrap mb-4">
        <div className="field flex-1 min-w-[140px]" style={{ marginBottom: 0 }}><label htmlFor="pre-option">{p.category === "chaussures" ? "Pointure" : "Taille, couleur…"}</label>
          <input id="pre-option" className="input" required={p.options?.length > 0} maxLength={80} value={option} onChange={(e) => setOption(e.target.value)} data-testid="preorder-option" />
        </div>
        <div className="qty">
          <button type="button" onClick={() => setQty(Math.max(1, qty - 1))} aria-label="Moins"><Minus size={13} /></button>
          <span data-testid="preorder-qty">{qty}</span>
          <button type="button" onClick={() => setQty(Math.min(50, qty + 1))} aria-label="Plus" data-testid="preorder-qty-plus"><Plus size={13} /></button>
        </div>
      </div>
      <PreorderContact contact={contact} onChange={setContact} />
      <div className="field"><label htmlFor="pre-note">Note (facultatif)</label><textarea id="pre-note" className="input" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} data-testid="preorder-note" /></div>
      <p className="meta mb-4">Ce n'est pas encore une commande : nous t'appelons quand l'article est disponible, et tu ne paies rien maintenant.</p>
      <button className="btn btn-primary w-full" disabled={busy} data-testid="preorder-submit">{busy ? "Envoi…" : "Envoyer ma précommande"}</button>
    </form>
  );
}

/** Pre-order of a product that is out of stock. */
export default function PreorderDialog({ product, option, onClose }) {
  const [done, setDone] = useState(null);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  const back = `/produit/${product.id}?${option ? `taille=${encodeURIComponent(option)}&` : ""}precommande=1`;
  return (
    <div className="modal">
      <div className="modal-box" role="dialog" aria-modal="true" aria-label="Précommander" data-testid="preorder-dialog">
        <div className="modal-head"><h3>Précommander</h3><button type="button" className="icon-btn" onClick={onClose} title="Fermer" aria-label="Fermer"><X size={16} /></button></div>
        <div style={{ padding: "18px 22px" }}>
          {done ? (
            <div className="text-center" data-testid="preorder-success">
              <CheckCircle2 size={40} className="y mx-auto mb-3" />
              <p>Ta précommande <b className="y mono">{done.number}</b> est enregistrée. Nous t'appelons au {done.customer.phone} dès que l'article est disponible.</p>
              <Link to="/compte?tab=precommandes" className="btn btn-primary mt-5">Mes précommandes</Link>
            </div>
          ) : (
            <>
              <Show when="signed-in"><Form product={product} option={option} onDone={setDone} /></Show>
              <Show when="signed-out">
                <p className="mb-4">Connecte-toi pour précommander <b>{product.name}</b> et suivre ta demande.</p>
                <Link to={`/sign-in?redirect_url=${encodeURIComponent(back)}`} className="btn btn-primary w-full" data-testid="preorder-signin">Se connecter</Link>
              </Show>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
