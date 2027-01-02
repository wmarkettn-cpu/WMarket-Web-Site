import { useCallback, useEffect, useState } from "react";
import { Show, useAuth, useClerk } from "@clerk/react";
import { Navigate, useSearchParams } from "react-router-dom";
import { useAuthedApi, tnd, can, ROLE_LABELS } from "@/lib/api";
import { useMe } from "@/hooks/useMe";
import AdminNav from "@/pages/admin/AdminNav";
import { viewsOf } from "@/pages/admin/views";
import AdminCatalogue from "@/pages/admin/AdminCatalogue";
import AdminOrders from "@/pages/admin/AdminOrders";
import AdminPreorders from "@/pages/admin/AdminPreorders";
import AdminWhatsapp from "@/pages/admin/AdminWhatsapp";
import AdminUsers from "@/pages/admin/AdminUsers";
import SiteSettings from "@/pages/admin/SiteSettings";
import AdminLinks from "@/pages/admin/AdminLinks";
import AdminLoyalty from "@/pages/admin/AdminLoyalty";
import AdminReviews from "@/pages/admin/AdminReviews";
import AdminCredits from "@/pages/admin/AdminCredits";
import AdminFinance from "@/pages/admin/AdminFinance";
import AdminPromos from "@/pages/admin/AdminPromos";
import AdminShipping from "@/pages/admin/AdminShipping";
import { ProductProvider } from "@/pages/admin/ProductLink";

// [key, label, permission needed]: each role only sees its own tabs (the server checks every request too)
const TABS = [["dashboard", "Tableau de bord"], ["products", "Stocks", "stock.manage"], ["orders", "Commandes", "orders.manage"],
  ["preorders", "Précommandes", "orders.manage"], ["shipping", "Livraisons", "shipping.manage"], ["credits", "Crédits", "credits.manage"], ["finance", "Finances", "finance.view"],
  ["messages", "WhatsApp", "messages.manage"], ["promos", "Codes promo", "promos.manage"], ["loyalty", "Fidélité", "loyalty.view"],
  ["reviews", "Avis", "reviews.manage"], ["users", "Utilisateurs", "users.view"], ["links", "Liens & QR Code", "settings.manage"], ["settings", "Paramètres du site", "settings.manage"]];

const Stats = () => {
  const api = useAuthedApi();
  const [s, setS] = useState(null);
  useEffect(() => { api("get", "/admin/stats").then(setS); }, [api]);
  if (!s) return null;
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-4" data-testid="admin-stats">
      {[["Produits en vente", s.products_active ?? s.products], ["Stock faible / épuisé", `${s.products_low_stock ?? 0} / ${s.products_out_of_stock ?? 0}`],
        ["Commandes", s.orders], ["En attente", s.pending], ...(s.revenue === undefined ? [] : [["Ventes confirmées", tnd(s.revenue)]]), ["Produits inactifs", s.products_inactive ?? 0], ["Avis à modérer", s.reviews_pending ?? 0]].map(([k, v]) => (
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
  const [picked, setPicked] = useState(""); // view chosen inside the tab, "" = its first one
  const [purchase, setPurchase] = useState(null); // supplier order opened in Produits
  const [chat, setChat] = useState("");
  const [unread, setUnread] = useState(0);
  const [preorders, setPreorders] = useState(0); // pre-orders waiting for the shop
  const [credit, setCredit] = useState(""); // credit opened from its order
  const [creditTodo, setCreditTodo] = useState(0); // requests to answer and late credits
  const openView = (v) => { setPurchase(null); setPicked(v); };
  const openTab = (k, v = "") => { setChat(""); setCredit(""); openView(v); setTab(k); };
  const openCredit = useCallback((id) => { setCredit(id); setPicked(""); setTab("credits"); }, []);
  const openChat = useCallback((phone) => { setChat(phone); setPicked(""); setTab("messages"); }, []);
  const staff = !!me && can(me, "admin.access") && !(me.mfa_required && !me.mfa_enabled);
  // The Messages tab refreshes the count itself
  useEffect(() => {
    if (!staff || !can(me, "messages.manage") || tab === "messages") return undefined;
    const check = () => { if (!document.hidden) api("get", "/admin/whatsapp/unread").then((r) => setUnread(r.unread)).catch(() => {}); };
    check();
    const timer = setInterval(check, 30000);
    return () => clearInterval(timer);
  }, [api, me, staff, tab]);
  // The Crédits tab refreshes the count itself
  useEffect(() => {
    if (!staff || !can(me, "credits.manage") || tab === "credits") return undefined;
    const check = () => { if (!document.hidden) api("get", "/admin/credits/todo").then((r) => setCreditTodo(r.todo)).catch(() => {}); };
    check();
    const timer = setInterval(check, 120000);
    return () => clearInterval(timer);
  }, [api, me, staff, tab]);
  // The Précommandes tab refreshes the count itself
  useEffect(() => {
    if (!staff || !can(me, "orders.manage") || tab === "preorders") return undefined;
    const check = () => { if (!document.hidden) api("get", "/admin/preorders/todo").then((r) => setPreorders(r.todo)).catch(() => {}); };
    check();
    const timer = setInterval(check, 60000);
    return () => clearInterval(timer);
  }, [api, me, staff, tab]);
  if (!isLoaded || !me) return <div className="wrap empty">Chargement…</div>;
  if (!can(me, "admin.access")) return <div className="wrap empty" data-testid="admin-forbidden">Accès réservé à l'administrateur.</div>;
  if (me.mfa_required && !me.mfa_enabled) return <MfaRequired />;
  const tabs = TABS.filter(([, , perm]) => !perm || can(me, perm));
  const shown = tabs.some(([k]) => k === tab) ? tab : "dashboard"; // a link to a tab this role does not have
  const views = Object.fromEntries(tabs.map(([k]) => [k, viewsOf(k, me)]));
  const view = views[shown].some(([k]) => k === picked) ? picked : views[shown][0]?.[0];
  const inner = { me, view, onView: openView };
  const chatLink = can(me, "messages.manage") ? openChat : undefined;
  const creditLink = can(me, "credits.manage") ? openCredit : undefined;
  return (
    <ProductProvider me={me}><div className="wrap admin-wrap" style={{ paddingTop: 48 }} data-testid="admin-page">
      <span className="eyebrow">Administration</span>
      <h1 className="section-title">Gérer WMARKET</h1>
      {/* <div className="meta mb-4" style={{ marginTop: -20 }} data-testid="admin-role">Connecté en tant que <span className={`status role-${me.role}`}>{ROLE_LABELS[me.role]}</span> {me.email}</div> */}
      <div className="admin-layout">
        <AdminNav tabs={tabs} views={views} active={shown} view={view} onSelect={openTab}
          counts={{ messages: { n: unread, testId: "admin-messages-unread" }, preorders: { n: preorders, testId: "admin-preorders-todo" },
            credits: { n: creditTodo, testId: "admin-credits-todo" } }} />
        <div className="admin-content">
          {shown === "dashboard" && <><Stats /><div className="mt-8"><AdminOrders compact me={me} onChat={chatLink} onCredit={creditLink} /></div></>}
          {shown === "products" && <AdminCatalogue {...inner} openId={purchase} setOpenId={setPurchase} />}
          {shown === "orders" && <AdminOrders me={me} onChat={chatLink} onCredit={creditLink} />}
          {shown === "preorders" && <AdminPreorders me={me} onTodo={setPreorders} />}
          {shown === "messages" && <AdminWhatsapp key={chat} {...inner} initial={chat} onUnread={setUnread} />}
          {shown === "shipping" && <AdminShipping {...inner} />}
          {shown === "credits" && <AdminCredits key={credit} {...inner} openId={credit} onTodo={setCreditTodo} />}
          {shown === "finance" && <AdminFinance {...inner} />}
          {shown === "promos" && <AdminPromos />}
          {shown === "loyalty" && <AdminLoyalty me={me} />}
          {shown === "reviews" && <AdminReviews />}
          {shown === "users" && <AdminUsers {...inner} />}
          {shown === "links" && <AdminLinks {...inner} />}
          {shown === "settings" && <SiteSettings />}
        </div>
      </div>
    </div></ProductProvider>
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
