import { useEffect, useState } from "react";
import { Show, useAuth } from "@clerk/react";
import { Navigate } from "react-router-dom";
import { useAuthedApi, tnd } from "@/lib/api";
import { useMe } from "@/hooks/useMe";
import AdminProducts from "@/pages/admin/AdminProducts";
import AdminOrders from "@/pages/admin/AdminOrders";
import AdminUsers from "@/pages/admin/AdminUsers";
import SiteSettings from "@/pages/admin/SiteSettings";
import AdminLoyalty from "@/pages/admin/AdminLoyalty";
import AdminReviews from "@/pages/admin/AdminReviews";

const TABS = [["dashboard", "Tableau de bord"], ["products", "Produits"], ["orders", "Commandes"], ["loyalty", "Fidélité"], ["reviews", "Avis"], ["users", "Utilisateurs"], ["settings", "Paramètres du site"]];

const Stats = () => {
  const api = useAuthedApi();
  const [s, setS] = useState(null);
  useEffect(() => { api("get", "/admin/stats").then(setS); }, [api]);
  if (!s) return null;
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-4" data-testid="admin-stats">
      {[["Produits en vente", s.products_active ?? s.products], ["Stock faible / épuisé", `${s.products_low_stock ?? 0} / ${s.products_out_of_stock ?? 0}`],
        ["Commandes", s.orders], ["En attente", s.pending], ["Chiffre d'affaires", tnd(s.revenue)], ["Produits inactifs", s.products_inactive ?? 0], ["Avis à modérer", s.reviews_pending ?? 0]].map(([k, v]) => (
        <div className="stat" key={k}><div className="k">{k}</div><div className="v">{v}</div></div>
      ))}
    </div>
  );
};

const Panel = () => {
  const me = useMe();
  const { isLoaded } = useAuth();
  const [tab, setTab] = useState("dashboard");
  if (!isLoaded || !me) return <div className="wrap empty">Chargement…</div>;
  if (me.role !== "admin") return <div className="wrap empty" data-testid="admin-forbidden">Accès réservé à l'administrateur.</div>;
  return (
    <div className="wrap" style={{ paddingTop: 48 }} data-testid="admin-page">
      <span className="eyebrow">Administration</span>
      <h1 className="section-title">Gérer WMARKET</h1>
      <div className="tabs">
        {TABS.map(([k, l]) => (
          <button key={k} className={`pill ${tab === k ? "active" : ""}`} onClick={() => setTab(k)} data-testid={`admin-tab-${k}`}>{l}</button>
        ))}
      </div>
      {tab === "dashboard" && <><Stats /><div className="mt-8"><AdminOrders compact /></div></>}
      {tab === "products" && <AdminProducts />}
      {tab === "orders" && <AdminOrders />}
      {tab === "loyalty" && <AdminLoyalty />}
      {tab === "reviews" && <AdminReviews />}
      {tab === "users" && <AdminUsers />}
      {tab === "settings" && <SiteSettings />}
    </div>
  );
};

export default function Admin() {
  return (
    <>
      <Show when="signed-in"><Panel /></Show>
      <Show when="signed-out"><Navigate to="/sign-in" replace /></Show>
    </>
  );
}
