import { useState } from "react";
import AdminCategories from "@/pages/admin/AdminCategories";
import AdminCatalogueStats from "@/pages/admin/AdminCatalogueStats";
import AdminProducts from "@/pages/admin/AdminProducts";
import AdminPurchaseOrders from "@/pages/admin/AdminPurchaseOrders";
import AdminStock from "@/pages/admin/AdminStock";
import { can } from "@/lib/api";

const VIEWS = [["products", "Produits", "products.manage"], ["categories", "Catégories", "products.manage"], ["purchases", "Bons de commande", "finance.view"], ["stock", "Stock", "stock.manage"], ["stats", "Statistiques", "finance.view"]];

/** Admin > Produits: the product table and the supplier purchase orders, linked to each other, and the stock. */
export default function AdminCatalogue({ me }) {
  const views = VIEWS.filter(([, , perm]) => can(me, perm));
  const [view, setView] = useState(views[0][0]);
  const [openId, setOpenId] = useState(null);
  const openPurchase = (id) => { setOpenId(id); setView("purchases"); };
  return (
    <>
      <div className="pills mb-5">
        {views.map(([k, l]) => (
          <button key={k} className={`pill ${view === k ? "active" : ""}`} onClick={() => { setView(k); setOpenId(null); }} data-testid={`admin-catalogue-${k}`}>{l}</button>
        ))}
      </div>
      {view === "products" && <AdminProducts onOpenPurchase={openPurchase} />}
      {view === "categories" && <AdminCategories />}
      {view === "purchases" && <AdminPurchaseOrders openId={openId} setOpenId={setOpenId} />}
      {view === "stats" && <AdminCatalogueStats />}
      {view === "stock" && <AdminStock me={me} />}
    </>
  );
}
