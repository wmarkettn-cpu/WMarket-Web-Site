import { useEffect } from "react";
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Show, SignIn, SignUp } from "@clerk/react";
import { Toaster } from "sonner";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import InAppBrowserNotice from "@/components/auth/InAppBrowserNotice";
import { isInAppBrowser } from "@/lib/inAppBrowser";
import { CartProvider } from "@/context/CartContext";
import { WishlistProvider } from "@/context/WishlistContext";
import { ThemeProvider, useTheme } from "@/context/ThemeContext";
import Header from "@/components/shop/Header";
import Footer from "@/components/shop/Footer";
import ScrollToTop from "@/components/shop/ScrollToTop";
import CartDrawer from "@/components/shop/CartDrawer";
import Home from "@/pages/Home";
import ProductPage from "@/pages/ProductPage";
import Checkout from "@/pages/Checkout";
import Account from "@/pages/Account";
import Admin from "@/pages/Admin";
import WebPreorder from "@/pages/WebPreorder";
import MobileApps from "@/pages/MobileApps";
import { initAnalytics, trackPageView } from "@/lib/analytics";

initAnalytics();

// Sends a GA page view on each route change (single-page app)
const PageViews = () => {
  const { pathname, search } = useLocation();
  useEffect(() => { trackPageView(pathname + search); }, [pathname, search]);
  return null;
};

const ThemedToaster = () => {
  const { resolved } = useTheme();
  return (
    <Toaster theme={resolved.colors.dark ? "dark" : "light"} position="bottom-center"
      toastOptions={{ style: { background: "var(--noir-2)", border: "1px solid var(--ligne)", color: "var(--blanc)", fontFamily: "var(--mono)" } }} />
  );
};

const Protected = ({ children }) => (
  <>
    <Show when="signed-in">{children}</Show>
    <Show when="signed-out"><RedirectToLogin /></Show>
  </>
);

const RedirectToLogin = () => {
  const { pathname } = useLocation();
  return <Navigate to={`/sign-in?redirect_url=${encodeURIComponent(pathname)}`} replace />;
};

const IN_APP = isInAppBrowser();
// Google always fails there: only the e-mail form is offered
const AUTH_APPEARANCE = IN_APP ? { elements: { socialButtonsRoot: { display: "none" }, dividerRow: { display: "none" } } } : undefined;

const AuthPage = ({ children }) => {
  useEffect(() => { window.scrollTo(0, 0); }, []);
  return (
  <div className="wrap flex flex-col gap-4 items-center justify-center" style={{ minHeight: "70vh", padding: "48px 16px" }}>
    {IN_APP && <InAppBrowserNotice />}
    {children}
  </div>
  );
};

function App() {
  return (
    <BrowserRouter>
      <PageViews />
      <ScrollToTop />
      <ThemeProvider>
      <ClerkAuthProvider>
        <CartProvider>
        <WishlistProvider>
          <Header />
          <main style={{ minHeight: "60vh" }}>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/produit/:id" element={<ProductPage />} />
              <Route path="/commande" element={<Protected><Checkout /></Protected>} />
              <Route path="/precommande" element={<Protected><WebPreorder /></Protected>} />
              <Route path="/compte" element={<Protected><Account /></Protected>} />
              <Route path="/application" element={<MobileApps />} />
              <Route path="/admin" element={<Admin />} />
              <Route path="/sign-in/*" element={<AuthPage><SignIn appearance={AUTH_APPEARANCE} routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp /></AuthPage>} />
              <Route path="/sign-up/*" element={<AuthPage><SignUp appearance={AUTH_APPEARANCE} routing="path" path="/sign-up" signInUrl="/sign-in" /></AuthPage>} />
            </Routes>
          </main>
          <Footer />
          <CartDrawer />
          <ThemedToaster />
        </WishlistProvider>
        </CartProvider>
      </ClerkAuthProvider>
      </ThemeProvider>
    </BrowserRouter>
  );
}

export default App;
