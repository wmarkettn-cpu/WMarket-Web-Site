import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuthedApi, apiError, fmtDate } from "@/lib/api";
import { downloadCsv } from "@/pages/admin/orderUtils";
import PeriodPicker, { thisMonth, tick } from "@/pages/admin/PeriodPicker";

const SOURCES = { qr: "QR Code", direct: "Accès direct", instagram: "Instagram", facebook: "Facebook", tiktok: "TikTok", whatsapp: "WhatsApp", google: "Google", "autre-site": "Autre site", autre: "Autres campagnes" };
const DEVICES = { mobile: "Mobile", tablette: "Tablette", desktop: "Ordinateur" };
const STATES = { main: "bouton principal", hidden: "masqué", deleted: "supprimé" };
const num = (n) => Number(n).toLocaleString("fr-TN");
const share = (n, total) => (total ? `${Math.round((100 * n) / total)} %` : "0 %");

const Tip = ({ active, payload, label }) => (active && payload?.length ? (
  <div className="chart-tip"><b>{label.length === 7 ? tick(label) : fmtDate(label)}</b>{payload.map((p) => <div className="line" key={p.dataKey}><span><i style={{ background: p.color }} />{p.name}</span><b>{num(p.value)}</b></div>)}</div>
) : null);

/** rows: [key, label, count, detail] */
function Bars({ title, rows, empty, testid }) {
  const top = Math.max(...rows.map((r) => r[2]), 0);
  return (
    <div className="panel viz" data-testid={testid}>
      <h4 className="display mb-3" style={{ fontSize: 16 }}>{title}</h4>
      {rows.map(([k, label, n, detail]) => (
        <div key={k} className="mb-3" data-testid={`${testid}-${k}`}>
          <div className="line"><span>{label}</span><span>{num(n)}{detail && <span className="meta"> · {detail}</span>}</span></div>
          <div className="credit-bar wide"><i style={{ width: `${top ? (100 * n) / top : 0}%`, background: "var(--viz-1)" }} /></div>
        </div>
      ))}
      {!rows.length && <div className="meta">{empty}</div>}
    </div>
  );
}

/** Visits and clicks of the page /links, for the period chosen. */
export default function LinkStats() {
  const api = useAuthedApi();
  const [[start, end], setRange] = useState(thisMonth);
  const [s, setS] = useState(null);
  useEffect(() => {
    if (!start || !end) return undefined;
    let on = true;
    api("get", "/admin/links/stats", undefined, { params: { start, end } }).then((r) => on && setS(r)).catch((e) => on && toast.error(apiError(e)));
    return () => { on = false; };
  }, [api, start, end]);

  const title = (l) => (STATES[l.state] ? `${l.title} (${STATES[l.state]})` : l.title);
  const exportCsv = () => downloadCsv(`page-liens-${s.start}-${s.end}.csv`, [
    ["Du", s.start, "Au", s.end], [], ["Visites", s.views], ["Visiteurs uniques par jour", s.visitors], ["Visites par QR Code", s.qr], ["Clics", s.clicks], [],
    ["Bouton", "Clics"], ...s.links.map((l) => [title(l), l.clicks]), [],
    ["Provenance", "Visites", "Clics"], ...s.sources.map((x) => [SOURCES[x.source] || x.source, x.views, x.clicks]), [],
    ["Appareil", "Visites"], ...s.devices.map((d) => [DEVICES[d.device], d.views]), [],
    ["Date", "Visites", "Clics"], ...s.series.map((x) => [x.date, x.views, x.clicks]),
  ]);
  return (
    <div data-testid="links-stats">
      <div className="flex justify-between items-start gap-2 flex-wrap">
        <PeriodPicker range={[start, end]} setRange={setRange} />
        {s && <button className="btn btn-ghost btn-sm" onClick={exportCsv}><Download size={14} /> CSV</button>}
      </div>
      {!s ? <div className="empty">Chargement…</div> : <>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4" data-testid="links-tiles">
          {[["Visites", num(s.views), "ouvertures de la page"], ["Visiteurs uniques", num(s.visitors), "comptés une fois par jour"],
            ["Par QR Code", num(s.qr), `${share(s.qr, s.views)} des visites`], ["Clics", num(s.clicks), `dont ${num(s.shop_clicks)} vers la boutique`]].map(([k, v, sub]) => (
            <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>
          ))}
        </div>
        <div className="panel mb-4">
          <h4 className="display mb-3" style={{ fontSize: 16 }}>Visites et clics par {s.series[0]?.date.length === 7 ? "mois" : "jour"}</h4>
          <div className="viz" role="img" aria-label="Visites et clics de la page de liens">
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={s.series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barGap={2}>
                <CartesianGrid vertical={false} stroke="var(--ligne)" />
                <XAxis dataKey="date" tickFormatter={tick} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "var(--ligne-2)" }} minTickGap={16} />
                <YAxis allowDecimals={false} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={false} width={40} />
                <Tooltip content={<Tip />} cursor={{ fill: "var(--noir-3)" }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="views" name="Visites" fill="var(--viz-1)" radius={[4, 4, 0, 0]} maxBarSize={24} />
                <Bar dataKey="clicks" name="Clics" fill="var(--viz-2)" radius={[4, 4, 0, 0]} maxBarSize={24} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="grid lg:grid-cols-3 gap-4">
          <Bars testid="links-clicks" title="Clics par bouton" rows={s.links.map((l) => [l.id, title(l), l.clicks])} />
          <Bars testid="links-sources" title="Provenance des visites" rows={s.sources.map((x) => [x.source, SOURCES[x.source] || x.source, x.views, `${num(x.clicks)} clic(s)`])} empty="Aucune visite sur la période." />
          <Bars testid="links-devices" title="Appareils" rows={s.devices.map((d) => [d.device, DEVICES[d.device], d.views, share(d.views, s.views)])} />
        </div>
        <p className="meta mt-4">Mesure anonyme, sans cookie : ni adresse IP ni identité ne sont gardées. Une même personne qui revient un autre jour est donc comptée à nouveau.</p>
      </>}
    </div>
  );
}
