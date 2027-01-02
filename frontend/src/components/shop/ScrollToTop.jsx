import { useEffect } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

// A new page opens at its top. Going back keeps the browser's position, and a link with # goes to its section.
export default function ScrollToTop() {
  const { pathname, hash } = useLocation();
  const type = useNavigationType();
  useEffect(() => {
    if (type !== "POP" && !hash) window.scrollTo(0, 0);
  }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
