/** The W of the round logo, traced from logo-512.png, a little taller than the capitals of the surrounding text.
 * It takes the text colour; `outline` draws only its contour. Decorative: the caller gives the name to screen readers. */
export default function WMark({ outline = false }) {
  return (
    <svg className={outline ? "w-mark outline-only" : "w-mark"} viewBox="0 0 361 226" aria-hidden="true" focusable="false">
      <path d="M0 0H62L92 49L123 0H183L93 149ZM208 0H273L136 226L105 174ZM298 0H361L223 226L193 173Z" />
    </svg>
  );
}
