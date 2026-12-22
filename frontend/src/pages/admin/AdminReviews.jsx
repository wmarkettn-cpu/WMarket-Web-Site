import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Check, X, History, ChevronLeft, ChevronRight } from "lucide-react";
import { useAuthedApi, apiError, fmtDateTime, REVIEW_STATUS_LABELS } from "@/lib/api";
import { Stars } from "@/components/reviews/Stars";

const STATUS_TABS = ["pending", "approved", "rejected"];

function Moderation({ review, onDone }) {
  const api = useAuthedApi();
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const decide = async (decision) => {
    setBusy(true);
    try {
      const r = await api("patch", `/v1/admin/reviews/${review.id}/moderation`, { decision, reason });
      toast.success(decision === "approved" ? "Avis publié" : "Avis rejeté");
      setRejecting(false); setReason("");
      onDone(r);
    } catch (err) { toast.error(apiError(err, "Décision refusée")); }
    finally { setBusy(false); }
  };
  if (rejecting) {
    return (
      <form className="flex gap-2 items-center flex-wrap" onSubmit={(e) => { e.preventDefault(); decide("rejected"); }}>
        <input className="input" style={{ width: 240, padding: "8px 10px", fontSize: 13 }} required minLength={3} maxLength={300} autoFocus
          placeholder="Motif du rejet (interne)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`admin-review-reason-${review.id}`} />
        <button className="btn btn-sm btn-ghost danger" disabled={busy} data-testid={`admin-review-reject-confirm-${review.id}`}>Rejeter</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setRejecting(false)}>Annuler</button>
      </form>
    );
  }
  return (
    <span className="flex gap-2">
      {review.status !== "approved" && (
        <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => decide("approved")} data-testid={`admin-review-approve-${review.id}`}><Check size={13} /> Approuver</button>
      )}
      {review.status !== "rejected" && (
        <button className="btn btn-sm btn-ghost danger" disabled={busy} onClick={() => setRejecting(true)} data-testid={`admin-review-reject-${review.id}`}><X size={13} /> Rejeter</button>
      )}
    </span>
  );
}

// US-06.2: moderation queue; nothing is public before an administrator approves it
export default function AdminReviews() {
  const api = useAuthedApi();
  const [status, setStatus] = useState("pending");
  const [rating, setRating] = useState(0);
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);

  const load = useCallback(() => {
    api("get", "/v1/admin/reviews", null, { params: { status: status || undefined, rating: rating || undefined, page } })
      .then(setData).catch((e) => toast.error(apiError(e, "Avis indisponibles")));
  }, [api, status, rating, page]);
  useEffect(load, [load]);

  if (!data) return <div className="meta">Chargement…</div>;
  const s = data.stats;
  return (
    <div className="grid gap-5" data-testid="admin-reviews">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {[["À modérer", data.counts.pending], ["Publiés", data.counts.approved], ["Rejetés", data.counts.rejected],
          ["Note moyenne publiée", s.count ? `${s.average}/5` : "—"]].map(([k, v]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v">{v}</div></div>
        ))}
      </div>
      <div className="flex gap-3 flex-wrap justify-between">
        <div className="pills">
          {STATUS_TABS.map((k) => (
            <button key={k} className={`pill ${status === k ? "active" : ""}`} onClick={() => { setStatus(k); setPage(1); }} data-testid={`admin-reviews-status-${k}`}>
              {REVIEW_STATUS_LABELS[k]}<span className="pill-count">{data.counts[k]}</span>
            </button>
          ))}
          <button className={`pill ${!status ? "active" : ""}`} onClick={() => { setStatus(""); setPage(1); }}>Tous</button>
        </div>
        <div className="pills">
          {[0, 5, 4, 3, 2, 1].map((r) => (
            <button key={r} className={`pill pill-sm ${rating === r ? "active" : ""}`} onClick={() => { setRating(r); setPage(1); }}>{r ? `${r} ★` : "Toutes notes"}</button>
          ))}
        </div>
      </div>

      {data.items.length === 0 && <div className="empty">{status === "pending" ? "Aucun avis à modérer." : "Aucun avis."}</div>}
      {data.items.map((r) => (
        <div key={r.id} className="panel" data-testid={`admin-review-${r.id}`}>
          <div className="flex justify-between items-start gap-3 flex-wrap">
            <div className="grid gap-1">
              <div className="flex items-center gap-3 flex-wrap">
                <Stars value={r.rating} />
                <span className={`status review-${r.status}`}>{REVIEW_STATUS_LABELS[r.status]}</span>
                <span className="mono y">{r.order_number}</span>
              </div>
              <div className="meta">{r.author} · {r.email} · {fmtDateTime(r.created_at)}</div>
            </div>
            <Moderation review={r} onDone={load} />
          </div>
          {r.comment ? <p className="review-comment mt-3">{r.comment}</p> : <p className="meta mt-3">Note sans commentaire.</p>}
          <button className="track-toggle mt-3" onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
            <History size={13} /> Historique de modération ({r.moderation.length})
          </button>
          {open === r.id && (
            <ol className="timeline mt-2">
              {[...r.moderation].reverse().map((m, k) => (
                <li key={k}>
                  <span className={`status review-${m.to}`}>{REVIEW_STATUS_LABELS[m.to]}</span>{" "}
                  <span className="meta">{fmtDateTime(m.at)} · {m.by === "client" ? "avis déposé par le client" : m.by}{m.reason && ` · « ${m.reason} »`}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      ))}
      {data.pages > 1 && (
        <div className="flex gap-3 items-center justify-center">
          <button className="icon-btn" disabled={page <= 1} onClick={() => setPage(page - 1)} title="Précédent"><ChevronLeft size={16} /></button>
          <span className="meta">Page {page} / {data.pages}</span>
          <button className="icon-btn" disabled={page >= data.pages} onClick={() => setPage(page + 1)} title="Suivant"><ChevronRight size={16} /></button>
        </div>
      )}
    </div>
  );
}
