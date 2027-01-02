import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Search, ShoppingCart, User, LayoutDashboard, Heart, BookOpen, Phone } from "lucide-react";
import { Show, UserButton } from "@clerk/react";
import { useCart } from "@/context/CartContext";
import { useMe } from "@/hooks/useMe";
import { can } from "@/lib/api";
import { useWishlist } from "@/context/WishlistContext";
import NotificationBell from "@/components/shop/NotificationBell";
import WMark from "@/components/shop/WMark";
import PhoneForm from "@/components/account/PhoneForm";

export const Logo = () => (
  <Link to="/" className="logo" data-testid="header-logo" aria-label="WMARKET - accueil">
    <img src="/logo-96.png" alt="" width="40" height="40" className="logo-mark" />
    <span className="logo-text"><b><WMark /></b>MARKET</span>
  </Link>
);

// Client guides (PDF in public/guides), opened in a new tab from the account menu
const openGuide = (lang) => window.open(`/guides/guide-client-${lang}.pdf`, "_blank", "noopener");

const NavLinks = () => (
  <>
    <Link to="/precommande" data-testid="nav-preorder">Précommande</Link>
    <Link to="/#categories" data-testid="nav-categories">Catégories</Link>
    <Link to="/#catalogue" data-testid="nav-catalogue">Catalogue</Link>
    <Link to="/#contact" data-testid="nav-contact">Contact</Link>
  </>
);

// Header search box, hidden for now: the catalogue filters do the job. Put true to show it again.
const SHOW_SEARCH = false;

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
        {SHOW_SEARCH && <form className="search" onSubmit={submit}>
          <Search size={15} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher..." data-testid="header-search-input" />
        </form>}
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
            <UserButton>
              <UserButton.MenuItems>
                <UserButton.Link label="Mon espace client" labelIcon={<User size={15} />} href="/compte" />
                <UserButton.Action label="Guide d'utilisation" labelIcon={<BookOpen size={15} />} onClick={() => openGuide("fr")} />
                <UserButton.Action label="الدليل" labelIcon={<BookOpen size={15} />} onClick={() => openGuide("ar")} />
                <UserButton.Action label="manageAccount" />
                <UserButton.Action label="signOut" />
              </UserButton.MenuItems>
              <UserButton.UserProfilePage label="Téléphone" url="telephone" labelIcon={<Phone size={15} />}><PhoneForm /></UserButton.UserProfilePage>
            </UserButton>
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
