import { useState } from "react";
import AdminProducts from "@/pages/admin/AdminProducts";
import AdminPurchaseOrders from "@/pages/admin/AdminPurchaseOrders";

const VIEWS = [["products", "Produits"], ["purchases", "Bons de commande"]];

/** Admin > Produits: the product table and the supplier purchase orders, linked to each other. */
export default function AdminCatalogue() {
  const [view, setView] = useState("products");
  const [openId, setOpenId] = useState(null);
  const openPurchase = (id) => { setOpenId(id); setView("purchases"); };
  return (
    <>
      <div className="pills mb-5">
        {VIEWS.map(([k, l]) => (
          <button key={k} className={`pill ${view === k ? "active" : ""}`} onClick={() => { setView(k); setOpenId(null); }} data-testid={`admin-catalogue-${k}`}>{l}</button>
        ))}
      </div>
      {view === "products" ? <AdminProducts onOpenPurchase={openPurchase} /> : <AdminPurchaseOrders openId={openId} setOpenId={setOpenId} />}
    </>
  );
}
