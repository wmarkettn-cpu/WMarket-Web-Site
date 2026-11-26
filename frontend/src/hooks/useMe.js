import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { useAuthedApi } from "@/lib/api";

export function useMe() {
  const { isSignedIn } = useAuth();
  const api = useAuthedApi();
  const [me, setMe] = useState(null);
  useEffect(() => {
    if (!isSignedIn) { setMe(null); return; }
    api("get", "/me").then(setMe).catch(() => setMe(null));
  }, [isSignedIn, api]);
  return me;
}
