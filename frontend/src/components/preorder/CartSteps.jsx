import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { cartProblem, linkIn } from "@/lib/webCarts";

/** A cart is asked for in three steps: where it is, its articles in detail, then who it is for.
 *  Returns {step, setStep, next, onRead, justMoved}; `justMoved()`: the second click of a double click must not send the request. `next(alone)`: from step 1, `alone` skips the articles and sends the link only. */
export function useCartSteps(site, cart, shop) {
  const [step, setStep] = useState(1);
  const moved = useRef(0);
  const [read, setRead] = useState(false); // articles have just been read: shown as soon as they are in the cart
  const problem = cart ? cartProblem(site, { ...cart, url: linkIn(cart.url) }, shop) : "";
  useEffect(() => {
    if (!read || !cart?.items.length) return;
    setRead(false);
    if (step !== 1) return;
    if (problem) toast.info(`Articles lus. Avant de les voir : ${problem.charAt(0).toLowerCase()}${problem.slice(1)}`);
    else setStep(2);
  }, [read, cart, step, problem]);
  const next = (alone) => {
    if (step === 2 && !cart.items.length) { toast.error("Ajoute au moins un article"); return; }
    if (problem) { toast.error(problem); if (/lien de ton panier|n'est pas un lien/.test(problem)) setStep(1); return; }
    if (step === 1 && !cart.items.length && !alone) { toast.error("Ajoute d'abord les articles du panier : copie, captures ou saisie à la main"); return; }
    moved.current = Date.now();
    setStep(step === 1 && !alone ? 2 : 3);
  };
  return { step, setStep, next, onRead: () => setRead(true), justMoved: () => Date.now() - moved.current < 700 };
}

/** Where the request is; goes back to the top of the page, or of the window, at each step. */
export function CartStepper({ step, last = "Confirmer" }) {
  const box = useRef(null);
  const before = useRef(step);
  useEffect(() => {
    if (before.current === step) return;
    before.current = step;
    const modal = box.current.closest(".modal");
    if (modal) modal.scrollTop = 0; else window.scrollTo(0, 0);
    box.current.focus({ preventScroll: true });
  }, [step]);
  return (
    <ol ref={box} tabIndex={-1} className="stepper cart-stepper" aria-label={`Étape ${step} sur 3`} data-testid="cart-stepper" data-step={step}>
      {["Panier", "Articles", last].map((label, k) => (
        <li key={label} className={`stepper-step ${k < step ? "done" : ""} ${k + 1 === step ? "current" : ""}`} aria-current={k + 1 === step ? "step" : undefined}><span className="dot">{k + 1}</span><span className="lbl">{label}</span></li>))}
    </ol>
  );
}
