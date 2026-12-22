import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Search, ShoppingCart, User, LayoutDashboard, Heart } from "lucide-react";
import { Show, UserButton } from "@clerk/react";
import { useCart } from "@/context/CartContext";
import { useMe } from "@/hooks/useMe";
import { can } from "@/lib/api";
import { useWishlist } from "@/context/WishlistContext";
import NotificationBell from "@/components/shop/NotificationBell";

export const Logo = () => (
  <Link to="/" className="logo" data-testid="header-logo" aria-label="WMARKET - accueil">
    <img src="/logo-96.png" alt="" width="40" height="40" className="logo-mark" />
    <span className="logo-text"><b>W</b>MARKET</span>
  </Link>
);

const NavLinks = () => (
  <>
    <Link to="/#categories" data-testid="nav-categories">Catégories</Link>
    <Link to="/#catalogue" data-testid="nav-catalogue">Catalogue</Link>
    <Link to="/#contact" data-testid="nav-contact">Contact</Link>
  </>
);

export default function Header() {
  const { count, setOpen } = useCart();
  const me = useMe();
  const { count: wishCount } = useWishlist();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [q, setQ] = useState(params.get("q") || "");

  useEffect(() => { setQ(params.get("q") || ""); }, [params]);

  const submit = (e) => {
    e.preventDefault();
    navigate(q.trim() ? `/?q=${encodeURIComponent(q.trim())}#catalogue` : "/#catalogue");
  };

  return (
    <header className="site-header" data-testid="site-header">
      <div className="wrap inner">
        <Logo />
        <form className="search" onSubmit={submit}>
          <Search size={15} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher..." data-testid="header-search-input" />
        </form>
        <nav className="nav"><NavLinks /></nav>
        <div className="header-actions">
          {can(me, "admin.access") && (
            <Link to="/admin" className="icon-btn" title="Administration" data-testid="header-admin-link"><LayoutDashboard size={17} /></Link>
          )}
          <Show when="signed-out">
            <Link to="/sign-in" className="icon-btn" title="Se connecter" data-testid="header-signin-link"><User size={17} /></Link>
          </Show>
          <Show when="signed-in">
            <NotificationBell />
            <Link to="/compte?tab=favoris" className="icon-btn" title="Mes favoris" data-testid="header-wishlist-link">
              <Heart size={17} />
              {wishCount > 0 && <span className="badge-count" data-testid="header-wishlist-count">{wishCount}</span>}
            </Link>
            <Link to="/compte" className="icon-btn" title="Mon espace client" data-testid="header-account-link"><User size={17} /></Link>
            <UserButton />
          </Show>
          <button className="icon-btn" onClick={() => setOpen(true)} data-testid="header-cart-button" aria-label="Panier">
            <ShoppingCart size={17} />
            {count > 0 && <span className="badge-count" data-testid="header-cart-count">{count}</span>}
          </button>
        </div>
      </div>
      <nav className="mobile-nav"><NavLinks /></nav>
    </header>
  );
}
