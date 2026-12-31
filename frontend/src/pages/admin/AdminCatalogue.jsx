import AdminCategories from "@/pages/admin/AdminCategories";
import AdminCatalogueStats from "@/pages/admin/AdminCatalogueStats";
import AdminProducts from "@/pages/admin/AdminProducts";
import AdminPurchaseOrders from "@/pages/admin/AdminPurchaseOrders";
import AdminStock from "@/pages/admin/AdminStock";
import { viewsOf } from "@/pages/admin/views";
import { can } from "@/lib/api";

/** Admin > Produits: the product table and the supplier purchase orders, linked to each other, and the stock. */
export default function AdminCatalogue({ me, view, onView, openId, setOpenId }) {
  const openPurchase = (id) => { onView("purchases"); setOpenId(id); };
  return (
    <>
      <div className="pills mb-5">
        {viewsOf("products", me).map(([k, l]) => (
          <button key={k} className={`pill ${view === k ? "active" : ""}`} onClick={() => onView(k)} data-testid={`admin-catalogue-${k}`}>{l}</button>
        ))}
      </div>
      {view === "products" && <AdminProducts onOpenPurchase={openPurchase} costs={can(me, "finance.view")} />}
      {view === "categories" && <AdminCategories />}
      {view === "purchases" && <AdminPurchaseOrders openId={openId} setOpenId={setOpenId} />}
      {view === "stats" && <AdminCatalogueStats />}
      {view === "stock" && <AdminStock me={me} />}
    </>
  );
}
