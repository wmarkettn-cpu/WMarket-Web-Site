import { useState } from "react";
import { ShoppingBag } from "lucide-react";

/** Photo of an article, kept on the site it comes from: a plain icon when there is none, or when it no longer answers. */
export default function CartPhoto({ src, small }) {
  const [broken, setBroken] = useState("");
  return (
    <span className={`cart-photo ${small ? "small" : ""}`}>
      {src && broken !== src ? <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(src)} /> : <ShoppingBag size={small ? 16 : 22} aria-hidden="true" />}
    </span>
  );
}
