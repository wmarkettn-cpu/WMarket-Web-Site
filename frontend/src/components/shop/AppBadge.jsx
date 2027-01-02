import { Link } from "react-router-dom";
import { MOBILE_APPS } from "@/lib/mobileApps";

const APPLE = "M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701";

export const PhoneLogo = ({ phone, size }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
    {phone === "iphone" ? <path d={APPLE} /> : <>
      <path d="M8.7 3.3 7.6 1.3M15.3 3.3l1.1-2" stroke="currentColor" strokeWidth=".7" strokeLinecap="round" />
      <path fillRule="evenodd" d="M6 8.2a6 5.7 0 0 1 12 0ZM9.4 5.1a.65.65 0 1 0 0 1.3.65.65 0 0 0 0-1.3Zm5.2 0a.65.65 0 1 0 0 1.3.65.65 0 0 0 0-1.3Z" />
      <path d="M6 9h12v8.3a1.2 1.2 0 0 1-1.2 1.2H7.2A1.2 1.2 0 0 1 6 17.3Z" />
      <rect x="2.9" y="8.9" width="2.3" height="7.2" rx="1.15" /><rect x="18.8" y="8.9" width="2.3" height="7.2" rx="1.15" />
      <rect x="8.1" y="16" width="2.5" height="7" rx="1.25" /><rect x="13.4" y="16" width="2.5" height="7" rx="1.25" />
    </>}
  </svg>
);

const TEXTS = { android: ["Télécharger", "APK Android"], iphone: ["Télécharger dans l'", "App Store"] };

/** Badge of one phone app. `direct`: downloads at once; otherwise it opens /application, where the steps are. */
export default function AppBadge({ phone, direct = false, testid }) {
  const url = MOBILE_APPS[phone];
  const [small, name] = TEXTS[phone];
  const inside = <><PhoneLogo phone={phone} size={28} /><span><small>{url ? small : "Bientôt dans l'"}</small><b>{name}</b></span></>;
  if (!direct) return <Link to="/application" className="app-badge" data-testid={testid}>{inside}</Link>;
  return url ? <a href={url} className="app-badge" data-testid={testid}>{inside}</a> : <span className="app-badge app-soon" data-testid={testid}>{inside}</span>;
}
