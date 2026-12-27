import { todayTn } from "@/lib/api";

const shift = (day, n) => new Date(Date.parse(`${day}T12:00:00Z`) + n * 86400e3).toISOString().slice(0, 10);
const PERIODS = [["today", "Aujourd'hui", (t) => [t, t]], ["week", "7 jours", (t) => [shift(t, -6), t]], ["month", "Ce mois", (t) => [`${t.slice(0, 8)}01`, t]],
  ["30", "30 jours", (t) => [shift(t, -29), t]], ["year", "Cette année", (t) => [`${t.slice(0, 5)}01-01`, t]]];

export const thisMonth = () => PERIODS[2][2](todayTn());
/** '2026-03' -> '03/26', '2026-03-05' -> '05/03': the dates of a chart axis. */
export const tick = (d) => (d.length === 7 ? `${d.slice(5)}/${d.slice(2, 4)}` : `${d.slice(8)}/${d.slice(5, 7)}`);

/** [start, end] of the figures below. `all`: also offers every date (["", ""]). */
export default function PeriodPicker({ range: [start, end], setRange, all = false }) {
  const today = todayTn();
  const periods = all ? [...PERIODS, ["all", "Tout", () => ["", ""]]] : PERIODS;
  return (
    <div className="flex gap-2 flex-wrap items-center mb-4">
      {periods.map(([k, l, fn]) => { const x = fn(today); return <button key={k} type="button" className={`pill pill-sm ${x[0] === start && x[1] === end ? "active" : ""}`} onClick={() => setRange(x)} data-testid={`finance-period-${k}`}>{l}</button>; })}
      <input type="date" className="input orders-select" value={start} max={end || undefined} onChange={(e) => setRange([e.target.value, end])} aria-label="Du" />
      <input type="date" className="input orders-select" value={end} min={start || undefined} onChange={(e) => setRange([start, e.target.value])} aria-label="Au" />
    </div>
  );
}
