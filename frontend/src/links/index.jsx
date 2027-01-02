// Entry of the /links page. It has its own bundle (craco.config.js): nothing of the shop is loaded after a scan of the QR code.
import React from "react";
import ReactDOM from "react-dom/client";
import "@/links/links.css";
import LinksPage from "@/links/LinksPage";
import { initAnalytics, trackPageView } from "@/lib/analytics";

initAnalytics({ cookies: false });
trackPageView(window.location.pathname + window.location.search);

ReactDOM.createRoot(document.getElementById("root")).render(<React.StrictMode><LinksPage /></React.StrictMode>);
