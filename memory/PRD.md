# WMARKET — PRD

## Original problem statement
General e-commerce store WMARKET (wmarket.tn, Tunisia, TND), slogan « Ça y est, WMarket débarque ! ». It reuses the visual identity of https://9achymodern.shop/ (dark #0a0a0a, yellow #FFD300, condensed uppercase headings, monospace labels/buttons, yellow price stickers, outline add-to-cart, pill filters, cart drawer, footer). Brand assets, code and images from the reference are not copied.

## User choices
- Cash on delivery only
- Admin panel with a secure login. Admin email: wmarket.tn@gmail.com (ADMIN_EMAIL)
- Customers need an account to order (Emergent-managed Clerk: email+password + Google)

## Architecture
- FastAPI + MongoDB (products, orders, users, files), Clerk auth (clerk_auth.py), roles admin/member, Emergent Object Storage for product images (storage.py)
- React + custom CSS design system (App.css), CartContext (localStorage), sonner toasts

## Implemented (2026-11-26)
- Home: hero, marquee, 6 category cards, free-delivery promo banner, catalogue with category/sort pills, search, steps, footer
- Product page, cart drawer (delivery 8 DT, free from 300 DT), checkout (24 gouvernorats), order success, "Mes commandes"
- Admin: stats, product CRUD with image upload (soft delete), orders with status changes, users & roles
- Fixes: atomic stock decrement (no overselling), regex-escaped search, return to checkout after sign-in

- 2026-11-27: "Chaussures" category + "Toutes les paires" section (filters: état Tous/Jamais porté/Occasion, pointure, marque), 8 sample shoes, product `condition` field, admin form État/Pointures

## Backlog
- P1: French Clerk localisation; restore stock when an order is cancelled; image type allowlist (no SVG)
- P1: unique order numbers; validate the chosen option
- P2: mobile toast placement over the drawer; order email/WhatsApp alerts; wishlist; promo codes
