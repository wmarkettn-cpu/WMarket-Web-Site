import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { MessageSquare, Send } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, REVIEW_STATUS_LABELS } from "@/lib/api";
import { Stars, StarInput } from "@/components/reviews/Stars";
import { refreshNotifications } from "@/components/shop/NotificationBell";

const MAX = 1000;
const OWN_STATUS_HINT = {
  pending: "En attente de validation par WMARKET avant publication.",
  approved: "Publié sur le site. Merci !",
  rejected: "Non publié.",
};

// US-06.1: one review per delivered order (rating required, comment optional)
export default function OrderReview({ order, review, onCreated, autoOpen = false, initialRating = 0 }) {
  const api = useAuthedApi();
  const [open, setOpen] = useState(autoOpen);
  const [rating, setRating] = useState(initialRating);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef(null);
  useEffect(() => { if (autoOpen) ref.current?.scrollIntoView({ behavior: "smooth", block: "center" }); }, [autoOpen]);

  if (order.status !== "livree" && !review) return null;
  if (review) {
    return (
      <div className="review-own mt-4" data-testid={`account-order-review-${order.number}`}>
        <div className="flex items-center gap-3 flex-wrap">
          <span className="od-title" style={{ margin: 0 }}>Ton avis</span>
          <Stars value={review.rating} />
          <span className={`status review-${review.status}`}>{REVIEW_STATUS_LABELS[review.status]}</span>
          <span className="meta">{fmtDate(review.created_at)}</span>
        </div>
        {review.comment && <p className="review-comment mt-2">{review.comment}</p>}
        <div className="meta mt-1">{OWN_STATUS_HINT[review.status]}</div>
      </div>
    );
  }

  const submit = async (e) => {
    e.preventDefault();
    if (!rating) return toast.error("Choisis une note de 1 à 5 étoiles");
    setBusy(true);
    try {
      const r = await api("post", "/v1/reviews", { order_id: order.id, rating, comment: comment.trim() || null });
      toast.success("Merci pour ton avis ! Il sera publié après validation.");
      onCreated(r);
      refreshNotifications(); // the « rate your order » notification is now closed
    } catch (err) {
      toast.error(apiError(err, "Impossible d'envoyer ton avis"));
    } finally { setBusy(false); }
  };

  return (
    <div ref={ref} className="review-ask mt-4" data-testid={`account-order-review-${order.number}`}>
      {!open ? (
        <div className="flex justify-between items-center gap-3 flex-wrap">
          <span><MessageSquare size={15} className="inline y mr-2" />Ta commande est livrée : comment s'est-elle passée ?</span>
          <button className="btn btn-primary btn-sm" onClick={() => setOpen(true)} data-testid={`account-order-review-open-${order.number}`}>Donner mon avis</button>
        </div>
      ) : (
        <form onSubmit={submit}>
          <h4 className="od-title" style={{ marginTop: 0 }}>Ton avis sur la commande {order.number}</h4>
          <StarInput value={rating} onChange={setRating} name={`note-${order.id}`} />
          <div className="field mt-3">
            <label htmlFor={`review-${order.id}`}>Commentaire (facultatif)</label>
            <textarea id={`review-${order.id}`} className="input" maxLength={MAX} value={comment} onChange={(e) => setComment(e.target.value)}
              placeholder="Produits, livraison, accueil…" data-testid={`account-order-review-comment-${order.number}`} />
            <span className="meta text-right">{comment.length}/{MAX}</span>
          </div>
          <div className="flex gap-3 justify-end">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>Plus tard</button>
            <button className="btn btn-primary btn-sm" disabled={busy || !rating} data-testid={`account-order-review-send-${order.number}`}>
              <Send size={13} /> {busy ? "Envoi…" : "Envoyer"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
