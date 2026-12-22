import { useEffect, useState } from "react";
import axios from "axios";
import { API, fmtDate } from "@/lib/api";
import { Stars } from "@/components/reviews/Stars";

const PAGE = 6;

// US-06.3: the server only ever returns approved reviews; this section shows them with their statistics
export default function Reviews() {
  const [rating, setRating] = useState(0);
  const [data, setData] = useState(null);
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    axios.get(`${API}/v1/reviews`, { params: { rating: rating || undefined, page, limit: PAGE } })
      .then((r) => { if (!alive) return; setData(r.data); setItems((prev) => (page === 1 ? r.data.items : [...prev, ...r.data.items])); })
      .catch(() => alive && setData((d) => d || { items: [], total: 0, stats: { count: 0 } }))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [rating, page]);

  const pick = (r) => { setRating(r === rating ? 0 : r); setPage(1); };
  const stats = data?.stats;
  if (!stats || stats.count === 0) return null; // nothing approved yet: no empty section on the home page

  return (
    <section className="section" id="avis" data-testid="reviews-section">
      <div className="wrap">
        <span className="eyebrow">Ils ont commandé</span>
        <h2 className="section-title">Avis clients</h2>
        <div className="reviews-grid">
          <aside className="panel reviews-summary" data-testid="reviews-stats">
            <div className="reviews-avg">{stats.average.toLocaleString("fr-TN", { minimumFractionDigits: 1 })}<small>/5</small></div>
            <Stars value={stats.average} size={20} label={`Moyenne ${stats.average} sur 5`} />
            <div className="meta mt-2">{stats.count} avis vérifié{stats.count > 1 ? "s" : ""} · commandes livrées</div>
            <div className="reviews-dist mt-5">
              {stats.distribution.map((d) => (
                <button key={d.rating} className={`dist-row ${rating === d.rating ? "active" : ""}`} onClick={() => pick(d.rating)}
                  disabled={!d.count} aria-pressed={rating === d.rating} data-testid={`reviews-dist-${d.rating}`}>
                  <span className="mono">{d.rating} ★</span>
                  <span className="dist-bar"><span style={{ width: `${d.percent}%` }} /></span>
                  <span className="mono dist-n">{d.count}</span>
                </button>
              ))}
            </div>
          </aside>
          <div>
            <div className="pills mb-4" data-testid="reviews-filter">
              <button className={`pill pill-sm ${!rating ? "active" : ""}`} onClick={() => pick(0)}>Toutes</button>
              {[5, 4, 3, 2, 1].map((r) => (
                <button key={r} className={`pill pill-sm ${rating === r ? "active" : ""}`} onClick={() => pick(r)} data-testid={`reviews-filter-${r}`}>{r} ★</button>
              ))}
            </div>
            {!loading && items.length === 0 && <div className="empty" style={{ padding: "30px 0" }}>Aucun avis avec cette note.</div>}
            <div className="reviews-list" data-testid="reviews-list">
              {items.map((r) => (
                <article key={r.id} className="review-card">
                  <div className="flex justify-between items-center gap-3">
                    <Stars value={r.rating} />
                    <span className="meta">{fmtDate(r.created_at)}</span>
                  </div>
                  {r.comment ? <p className="review-comment">{r.comment}</p> : <p className="review-comment meta">Note sans commentaire.</p>}
                  <div className="review-author">{r.author}</div>
                </article>
              ))}
            </div>
            {data && page < data.pages && (
              <div className="text-center mt-5">
                <button className="btn btn-ghost btn-sm" disabled={loading} onClick={() => setPage(page + 1)} data-testid="reviews-more">
                  {loading ? "Chargement…" : "Voir plus d'avis"}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
