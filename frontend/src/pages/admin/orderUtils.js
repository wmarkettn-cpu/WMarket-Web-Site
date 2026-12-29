import { imgUrl, tnd, cashDue, STATUS_LABELS, addressLine } from "@/lib/api";

// Normal path an order follows; "annulee" can be reached from any non-final step.
export const FLOW = ["en_attente", "confirmee", "en_preparation", "expediee", "livree"];
export const NEXT_STEP = { en_attente: "confirmee", confirmee: "expediee", en_preparation: "expediee", expediee: "livree" };
export const NEXT_LABEL = { en_attente: "Confirmer", confirmee: "Marquer expédiée", en_preparation: "Marquer expédiée", expediee: "Marquer livrée" };
export const nextLabel = (o) => (o.pickup_point && NEXT_STEP[o.status] === "expediee" ? (o.pickup_point.type === "boutique" ? "Marquer prête au retrait" : "Envoyer au point relais")
  : o.pickup_point && o.status === "expediee" ? "Marquer retirée" : NEXT_LABEL[o.status]);

// Same rule as backend/server.py product_ref(): unique, stable reference per product
export const productRef = (productId) => "P-" + String(productId || "").replace(/-/g, "").slice(0, 8).toUpperCase();
export const itemRef = (i) => i.ref || productRef(i.product_id);

// Tunisian numbers: 8 digits -> +216
export function waPhone(phone) {
  let d = String(phone || "").replace(/\D/g, "");
  if (d.startsWith("00")) d = d.slice(2);
  if (d.length === 8) d = `216${d}`;
  return d;
}

const WA_TEMPLATES = {
  en_attente: (o) => `Bonjour ${o.customer.full_name}, ici WMARKET 👋\nNous avons bien reçu ta commande ${o.number} (${tnd(o.total)}).\nPeux-tu nous confirmer la commande et l'adresse de livraison : ${addressLine(o.customer)} ?`,
  confirmee: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} est confirmée ✅\nNous la préparons pour l'expédition. Total à payer à la livraison : ${tnd(cashDue(o))}.`,
  en_preparation: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} est en cours de préparation 📦\nNous te prévenons dès qu'elle part. Total à payer à la livraison : ${tnd(cashDue(o))}.`,
  expediee: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} est en route 🚚\nLe livreur t'appellera avant de passer. Montant à préparer : ${tnd(cashDue(o))}.`,
  livree: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} a été livrée. Merci pour ta confiance ! 🙏`,
  annulee: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} a été annulée. N'hésite pas à nous écrire pour toute question.`,
};

// The client collects the order at the shop or at a relay point
const PICKUP_TEMPLATES = {
  en_attente: (o) => `Bonjour ${o.customer.full_name}, ici WMARKET 👋\nNous avons bien reçu ta commande ${o.number} (${tnd(o.total)}).\nPeux-tu nous la confirmer ? ${addressLine(o.customer)}.`,
  confirmee: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} est confirmée ✅\n${addressLine(o.customer)}.\nTotal à payer au retrait : ${tnd(cashDue(o))}.`,
  en_preparation: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} est en cours de préparation 📦\n${addressLine(o.customer)}.\nTotal à payer au retrait : ${tnd(cashDue(o))}.`,
  expediee: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} ${o.pickup_point.type === "boutique" ? "est prête, tu peux venir la retirer ✅" : "part vers ton point relais 🚚"}\n${[addressLine(o.customer), o.pickup_point.hours, o.pickup_point.phone].filter(Boolean).join(" · ")}\nMontant à préparer : ${tnd(cashDue(o))}.`,
  livree: (o) => `Bonjour ${o.customer.full_name}, ta commande WMARKET ${o.number} t'a été remise. Merci pour ta confiance ! 🙏`,
};

export const itemsText = (o) => o.items.map((i) => `• ${i.name}${i.option ? ` (${i.option})` : ""} × ${i.qty} — réf. ${itemRef(i)}`).join("\n");

export const waLink = (o, status = o.status, withItems = true) => {
  const text = ((o.pickup_point && PICKUP_TEMPLATES[status]) || WA_TEMPLATES[status])(o) + (withItems ? `\n\n${itemsText(o)}` : "");
  return `https://wa.me/${waPhone(o.customer.phone)}?text=${encodeURIComponent(text)}`;
};

// Results of the messages sent for an order (backend/notify.py)
export const channelLabel = (c) => ({ whatsapp: "WhatsApp", email: "e-mail" }[c] || c);
export const notifSentVia = (list) => [...new Set((list || []).filter((n) => n.ok).map((n) => channelLabel(n.channel)))].join(" et ");
export const notifFailures = (list) => (list || []).filter((n) => !n.ok).map((n) => `Client non prévenu par ${channelLabel(n.channel)} : ${n.error || "erreur inconnue"}`);

export const fmtDate = (iso) => new Date(iso).toLocaleString("fr-TN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

export function timeAgo(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  if (s < 86400 * 7) return `il y a ${Math.floor(s / 86400)} j`;
  return fmtDate(iso);
}

const csvCell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;

export function downloadCsv(name, rows) {
  const csv = "\uFEFF" + rows.map((r) => r.map((v) => csvCell(typeof v === "number" ? String(v).replace(".", ",") : v)).join(";")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

export function exportCsv(orders) {
  const head = ["Numéro", "Date", "Statut", "Client", "Téléphone", "E-mail", "Ville", "Adresse", "Articles", "Réfs", "Sous-total", "Livraison", "Réduction fidélité", "Code promo", "Réduction promo", "Remise", "Total", "Note client", "Note admin"];
  const rows = orders.map((o) => [
    o.number, fmtDate(o.created_at), STATUS_LABELS[o.status], o.customer.full_name, o.customer.phone, o.email, o.customer.city, o.customer.address,
    o.items.map((i) => `${i.name}${i.option ? ` (${i.option})` : ""} x${i.qty}`).join(" | "), o.items.map(itemRef).join(" | "),
    o.subtotal, o.delivery_fee, o.loyalty_discount || 0, o.promo?.code || "", o.promo_discount || 0, o.admin_discount || 0, o.total, o.customer.note, o.admin_note,
  ]);
  const csv = "﻿" + [head, ...rows].map((r) => r.map(csvCell).join(";")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  a.download = `commandes-wmarket-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const absImg = (src) => { const u = imgUrl(src) || ""; return u.startsWith("/") ? window.location.origin + u : u; };

// Printable delivery slip (bon de livraison), one page per order
export function printSlips(orders) {
  const pages = orders.map((o) => `
    <section>
      <header><div class="logo">WMARKET</div><div><b>${esc(o.number)}</b><br>${esc(fmtDate(o.created_at))}</div></header>
      <h2>${o.pickup_point ? "Bon de retrait" : "Bon de livraison"}</h2>
      <div class="cust"><b>${esc(o.customer.full_name)}</b><br>Tél : ${esc(o.customer.phone)}<br>${esc(addressLine(o.customer))}
      ${o.customer.note ? `<br><i>Note : ${esc(o.customer.note)}</i>` : ""}</div>
      <table><thead><tr><th></th><th>Article</th><th>Réf.</th><th>Qté</th><th>Prix</th></tr></thead><tbody>
      ${o.items.map((i) => `<tr><td><img src="${esc(absImg(i.image))}"></td><td>${esc(i.name)}${i.option ? ` · ${esc(i.option)}` : ""}<br><small>${esc(i.brand || "")}</small></td><td class="m">${esc(itemRef(i))}</td><td>${i.qty}</td><td class="r">${esc(tnd(i.price * i.qty))}</td></tr>`).join("")}
      </tbody></table>
      <div class="tot"><div>Sous-total : ${esc(tnd(o.subtotal))}</div><div>Livraison : ${esc(tnd(o.delivery_fee))}</div>${o.loyalty_discount ? `<div>Réduction fidélité : −${esc(tnd(o.loyalty_discount))}</div>` : ""}${o.promo_discount ? `<div>Code promo ${esc(o.promo?.code)} : −${esc(tnd(o.promo_discount))}</div>` : ""}${o.admin_discount ? `<div>Remise : −${esc(tnd(o.admin_discount))}</div>` : ""}${o.credit ? `<div>Payé à crédit (${esc(o.credit.number)}) : −${esc(tnd(o.credit.amount))}</div>` : ""}<div class="big">À encaisser : ${esc(tnd(cashDue(o)))}</div></div>
      <footer>Paiement ${o.pickup_point ? "au retrait" : "à la livraison"} · Merci pour votre commande !</footer>
    </section>`).join("");
  const w = window.open("", "_blank");
  if (!w) return false;
  w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>Bons de livraison</title><style>
    body{font-family:Arial,sans-serif;color:#111;margin:0} section{padding:28px;page-break-after:always;max-width:760px;margin:auto}
    header{display:flex;justify-content:space-between;align-items:center;border-bottom:3px solid #111;padding-bottom:10px;font-family:monospace}
    .logo{font-size:26px;font-weight:bold;background:#0a0a0a;color:#FFD300;padding:6px 12px} h2{text-transform:uppercase;font-size:18px}
    .cust{border:1px solid #ccc;padding:12px;margin-bottom:14px;line-height:1.5} table{width:100%;border-collapse:collapse}
    th,td{border-bottom:1px solid #ddd;padding:8px;text-align:left;font-size:13px;vertical-align:middle} img{width:54px;height:54px;object-fit:cover;border-radius:4px}
    .m{font-family:monospace} .r{text-align:right;white-space:nowrap} .tot{text-align:right;margin-top:14px;line-height:1.7}
    .big{font-size:20px;font-weight:bold} footer{margin-top:30px;font-size:12px;color:#666;text-align:center}
  </style></head><body>${pages}<script>window.onload=()=>{setTimeout(()=>window.print(),300)}</script></body></html>`);
  w.document.close();
  return true;
}
