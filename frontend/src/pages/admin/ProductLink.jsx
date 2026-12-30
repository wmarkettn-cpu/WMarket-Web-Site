import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ArchiveRestore, ExternalLink, X } from "lucide-react";
import { useAuthedApi, apiError, can, imgUrl, tnd, PRODUCT_STATUS_LABELS } from "@/lib/api";
import ProductForm from "@/pages/admin/ProductForm";

const ProductContext = createContext(() => {});

/** The product to read: for the members who may not edit it, and for the archived ones (to restore first). */
function ProductSheet({ p, canEdit, onRestore, onClose }) {
  const rows = [["Prix", tnd(p.effective_price)], ["Stock", p.stock], ["Statut", PRODUCT_STATUS_LABELS[p.status]], ["Options", (p.options || []).join(", ")]];
  return (
    <div className="modal" onClick={onClose}>
      <div className="modal-box" role="dialog" aria-modal="true" aria-label={p.name} onClick={(e) => e.stopPropagation()} data-testid="product-sheet">
        <div className="modal-head"><h3>Fiche produit</h3><button type="button" onClick={onClose} title="Fermer" data-testid="product-sheet-close"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <div className="flex gap-4 items-start mb-4">
            {p.images?.[0] && <img src={imgUrl(p.images[0])} alt="" className="w-24 h-24 object-cover rounded-sm bg-white" />}
            <div className="min-w-0"><div className="brand">{p.brand}</div><div className="od-name">{p.name}</div><div className="meta mt-1">{p.sku}</div></div>
          </div>
          {rows.filter(([, v]) => v !== "").map(([k, v]) => <div className="line" key={k}><span>{k}</span><span>{v}</span></div>)}
          {p.description && <p className="meta mt-3 whitespace-pre-line">{p.description}</p>}
          <div className="flex gap-2 mt-4 flex-wrap">
            {p.status === "active" && <a className="btn btn-ghost btn-sm" href={`/produit/${p.id}`} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Voir dans la boutique</a>}
            {canEdit && p.status === "archived" && <button className="btn btn-primary btn-sm" onClick={onRestore} data-testid="product-sheet-restore"><ArchiveRestore size={13} /> Restaurer (inactif) et modifier</button>}
          </div>
        </div>
      </div>
    </div>
  );
}

/** Opens a product over any page of the back-office: `ProductLink` below asks for it. */
export function ProductProvider({ me, children }) {
  const api = useAuthedApi();
  const [shown, setShown] = useState(null); // { product, cats, orders, subcategories }, product = null while it is read
  const saved = useRef(null); // what the page behind does once the product is changed
  const asked = useRef(0);
  const canEdit = can(me, "products.manage");

  const close = useCallback(() => { asked.current += 1; setShown(null); }, []);
  const open = useCallback(async (id, onSaved) => {
    const n = ++asked.current; // closed or replaced while loading: the answer is ignored
    saved.current = onSaved;
    setShown({ product: null });
    try {
      const [product, cats, orders, list] = await Promise.all([
        api("get", `/admin/products/${id}`),
        ...(canEdit ? [api("get", "/categories"), api("get", "/admin/purchase-orders/choices").catch(() => []),
          api("get", "/admin/products", undefined, { params: { page_size: 1 } })] : []),
      ]);
      if (n === asked.current) setShown({ product, cats, orders, subcategories: list?.subcategories });
    } catch (e) {
      if (n !== asked.current) return;
      setShown(null);
      toast.error(e.response?.status === 404 ? "Ce produit n'existe plus au catalogue" : apiError(e));
    }
  }, [api, canEdit]);

  // Escape must not close the window behind (an order, for example), nor lose what is typed in the form
  const p = shown?.product;
  const editing = !!p && canEdit && p.status !== "archived";
  const visible = !!shown;
  useEffect(() => {
    if (!visible) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      e.stopImmediatePropagation();
      if (!editing) close();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [visible, editing, close]);

  const restore = async () => {
    try {
      await api("patch", `/admin/products/${p.id}/status`, { status: "inactive" });
      toast.success("Produit restauré, inactif");
      saved.current?.();
      open(p.id, saved.current);
    } catch (e) { toast.error(apiError(e)); }
  };

  return (
    <ProductContext.Provider value={open}>
      {children}
      {shown && !p && <div className="modal" onClick={close}><div className="modal-box empty" role="status">Chargement…</div></div>}
      {editing && <ProductForm key={p.id} product={p} cats={shown.cats} purchaseOrders={shown.orders} subcategories={shown.subcategories}
        onClose={close} onSaved={() => { close(); saved.current?.(); }} />}
      {p && !editing && <ProductSheet p={p} canEdit={canEdit} onRestore={restore} onClose={close} />}
    </ProductContext.Provider>
  );
}

/** The name of a product (or `children`), which opens it. `onSaved`: read the page again after a change. Plain text without `id`. */
export default function ProductLink({ id, onSaved, className = "", children }) {
  const open = useContext(ProductContext);
  if (!id) return children;
  return (
    <button type="button" className={`product-link ${className}`} title="Ouvrir la fiche produit" data-testid={`product-link-${id}`}
      onClick={(e) => { e.stopPropagation(); open(id, onSaved); }}>{children}</button>
  );
}
