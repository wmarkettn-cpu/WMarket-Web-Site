import { useCallback, useEffect, useRef, useState } from "react";
import { useUser } from "@clerk/react";
import { useAuthedApi, GOUVERNORATS } from "@/lib/api";

const validPhone = (phone) => /^[0-9+\s]{8,20}$/.test(phone);

/** What the account knows of the client: the default saved address, else the last order, else the profile.
 *  The phone number of the profile, when there is one, comes first. */
async function accountContact(api, user) {
  const [me, [address]] = await Promise.all([api("get", "/me").catch(() => ({})), api("get", "/addresses").catch(() => [])]);
  const found = { full_name: user?.fullName || "", phone: me.phone || user?.primaryPhoneNumber?.phoneNumber || "", city: "" };
  if (address) return { full_name: address.full_name, phone: me.phone || address.phone, city: address.gouvernorat };
  const [order] = await api("get", "/orders/me").catch(() => []);
  const c = order?.customer;
  return c ? { full_name: c.full_name || found.full_name, phone: found.phone || c.phone, city: c.city } : found;
}

/** Who to call back, filled from the account. Returns [contact, setContact, isValid]. */
export function usePreorderContact() {
  const api = useAuthedApi();
  const { user, isLoaded } = useUser();
  const [contact, setContact] = useState({ full_name: "", phone: "", city: "Tunis" });
  const typed = useRef(false);
  const change = useCallback((next) => { typed.current = true; setContact(next); }, []);
  useEffect(() => {
    if (!isLoaded) return undefined;
    let live = true;
    accountContact(api, user).then((c) => {
      if (live && !typed.current) setContact({ ...c, city: GOUVERNORATS.includes(c.city) ? c.city : "Tunis" }); // never over what was typed
    });
    return () => { live = false; };
  }, [api, isLoaded, user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  return [contact, change, validPhone(contact.phone)];
}

export default function PreorderContact({ contact, onChange }) {
  const { user } = useUser();
  const email = user?.primaryEmailAddress?.emailAddress;
  const set = (k) => (e) => onChange({ ...contact, [k]: e.target.value });
  return (
    <>
      <div className="grid sm:grid-cols-2 gap-x-4">
        <div className="field"><label htmlFor="pre-name">Nom complet</label><input id="pre-name" className="input" required minLength={2} maxLength={120} value={contact.full_name} onChange={set("full_name")} data-testid="preorder-name" /></div>
        <div className="field"><label htmlFor="pre-phone">Téléphone</label><input id="pre-phone" className="input" type="tel" required placeholder="+216 20 000 000" value={contact.phone} onChange={set("phone")} data-testid="preorder-phone" /></div>
        <div className="field"><label htmlFor="pre-city">Gouvernorat</label>
          <select id="pre-city" className="input" value={contact.city} onChange={set("city")} data-testid="preorder-city">
            {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
          </select>
        </div>
      </div>
      {email && <p className="meta mb-4">E-mail du compte : {email}</p>}
    </>
  );
}
