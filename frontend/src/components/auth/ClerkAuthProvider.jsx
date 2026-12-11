import { useNavigate } from "react-router-dom";
import { ClerkProvider } from "@clerk/react";
import { dark } from "@clerk/ui/themes";

const appearance = {
  theme: dark,
  variables: {
    colorPrimary: "#FFD300",
    colorPrimaryForeground: "#0a0a0a",
    colorBackground: "#151515",
    colorForeground: "#f2f2f0",
    colorInput: "#0a0a0a",
    colorInputForeground: "#f2f2f0",
    colorBorder: "#2b2b2b",
    borderRadius: "2px",
  },
  captcha: { theme: "dark" },
};

// Public key from the Clerk dashboard (API keys). Baked in at build time.
const PUBLISHABLE_KEY = process.env.REACT_APP_CLERK_PUBLISHABLE_KEY;

export default function ClerkAuthProvider({ children }) {
  const navigate = useNavigate();

  if (!PUBLISHABLE_KEY) {
    return <p style={{ padding: 24 }}>Configuration manquante : REACT_APP_CLERK_PUBLISHABLE_KEY.</p>;
  }
  return (
    <ClerkProvider
      publishableKey={PUBLISHABLE_KEY}
      appearance={appearance}
      routerPush={(to) => navigate(to)}
      routerReplace={(to) => navigate(to, { replace: true })}
      signInUrl="/sign-in"
      signUpUrl="/sign-up"
      signInFallbackRedirectUrl="/"
      signUpFallbackRedirectUrl="/"
      afterSignOutUrl="/"
    >
      {children}
    </ClerkProvider>
  );
}
