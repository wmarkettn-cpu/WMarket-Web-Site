import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { ClerkProvider } from "@clerk/react";
import { dark as darkTheme } from "@clerk/ui/themes";
import { useTheme } from "@/context/ThemeContext";
import { clerkVariables } from "@/lib/themes";

// Public key from the Clerk dashboard (API keys). Baked in at build time.
const PUBLISHABLE_KEY = process.env.REACT_APP_CLERK_PUBLISHABLE_KEY;

export default function ClerkAuthProvider({ children }) {
  const navigate = useNavigate();
  const { resolved } = useTheme();
  const dark = resolved.colors.dark;
  const appearance = useMemo(() => ({
    theme: dark ? darkTheme : undefined,
    variables: clerkVariables(resolved),
    captcha: { theme: dark ? "dark" : "light" },
  }), [resolved, dark]);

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
