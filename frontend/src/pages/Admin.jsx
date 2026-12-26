import { useCallback, useEffect, useState } from "react";
import { Show, useAuth, useClerk } from "@clerk/react";
import { Navigate, useSearchParams } from "react-router-dom";
import { useAuthedApi, tnd, can, ROLE_LABELS } from "@/lib/api";
import { useMe } from "@/hooks/useMe";
import AdminCatalogue from "@/pages/admin/AdminCatalogue";
import AdminOrders from "@/pages/admin/AdminOrders";
import AdminWhatsapp from "@/pages/admin/AdminWhatsapp";
import AdminUsers from "@/pages/admin/AdminUsers";
import SiteSettings from "@/pages/admin/SiteSettings";
import AdminLoyalty from "@/pages/admin/AdminLoyalty";
import AdminReviews from "@/pages/admin/AdminReviews";
import AdminShipping from "@/pages/admin/AdminShipping";

// [key, label, permission needed]: the site settings are for the super admin only
const TABS = [["dashboard", "Tableau de bord"], ["products", "Produits"], ["orders", "Commandes"], ["messages", "WhatsApp"], ["shipping", "Livraisons"], ["loyalty", "Fidélité"],
  ["reviews", "Avis"], ["users", "Utilisateurs", "users.view"], ["settings", "Paramètres du site", "settings.manage"]];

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

// ADMIN_REQUIRE_MFA on the server: staff accounts must turn on two-factor authentication before the back-office opens
const MfaRequired = () => {
  const { openUserProfile } = useClerk();
  return (
    <div className="wrap empty" data-testid="admin-mfa-required">
      <h2 className="display" style={{ fontSize: 22 }}>Double authentification requise</h2>
      <p className="meta" style={{ maxWidth: 520, margin: "12px auto" }}>
        Pour protéger l'administration, active la double authentification (application d'authentification) dans ton compte,
        puis recharge cette page.
      </p>
      <div className="flex gap-2 justify-center">
        <button className="btn btn-primary" onClick={() => openUserProfile()} data-testid="admin-mfa-setup">Activer la 2FA</button>
        <button className="btn" onClick={() => window.location.reload()}>Recharger</button>
      </div>
    </div>
  );
};

const Panel = () => {
  const me = useMe();
  const { isLoaded } = useAuth();
  const api = useAuthedApi();
  const [params] = useSearchParams(); // /admin?tab=messages: link of the « new WhatsApp message » e-mail
  const [tab, setTab] = useState(TABS.some(([k]) => k === params.get("tab")) ? params.get("tab") : "dashboard");
  const [chat, setChat] = useState("");
  const [unread, setUnread] = useState(0);
  const openTab = (k) => { setChat(""); setTab(k); };
  const openChat = useCallback((phone) => { setChat(phone); setTab("messages"); }, []);
  const staff = !!me && can(me, "admin.access") && !(me.mfa_required && !me.mfa_enabled);
  // The Messages tab refreshes the count itself
  useEffect(() => {
    if (!staff || tab === "messages") return undefined;
    const check = () => { if (!document.hidden) api("get", "/admin/whatsapp/unread").then((r) => setUnread(r.unread)).catch(() => {}); };
    check();
    const timer = setInterval(check, 30000);
    return () => clearInterval(timer);
  }, [api, staff, tab]);
  if (!isLoaded || !me) return <div className="wrap empty">Chargement…</div>;
  if (!can(me, "admin.access")) return <div className="wrap empty" data-testid="admin-forbidden">Accès réservé à l'administrateur.</div>;
  if (me.mfa_required && !me.mfa_enabled) return <MfaRequired />;
  const tabs = TABS.filter(([, , perm]) => !perm || can(me, perm));
  return (
    <div className="wrap" style={{ paddingTop: 48 }} data-testid="admin-page">
      <span className="eyebrow">Administration</span>
      <h1 className="section-title">Gérer WMARKET</h1>
      {/* <div className="meta mb-4" style={{ marginTop: -20 }} data-testid="admin-role">Connecté en tant que <span className={`status role-${me.role}`}>{ROLE_LABELS[me.role]}</span> {me.email}</div> */}
      <div className="tabs">
        {tabs.map(([k, l]) => (
          <button key={k} className={`pill ${tab === k ? "active" : ""}`} onClick={() => openTab(k)} data-testid={`admin-tab-${k}`}>{l}{k === "messages" && unread > 0 && <span className="pill-count" data-testid="admin-messages-unread">{unread}</span>}</button>
        ))}
      </div>
      {tab === "dashboard" && <><Stats /><div className="mt-8"><AdminOrders compact me={me} onChat={openChat} /></div></>}
      {tab === "products" && <AdminCatalogue />}
      {tab === "orders" && <AdminOrders me={me} onChat={openChat} />}
      {tab === "messages" && <AdminWhatsapp key={chat} me={me} initial={chat} onUnread={setUnread} />}
      {tab === "shipping" && <AdminShipping me={me} />}
      {tab === "loyalty" && <AdminLoyalty me={me} />}
      {tab === "reviews" && <AdminReviews />}
      {tab === "users" && can(me, "users.view") && <AdminUsers me={me} />}
      {tab === "settings" && can(me, "settings.manage") && <SiteSettings />}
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
