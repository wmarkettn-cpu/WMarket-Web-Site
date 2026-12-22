import { useEffect, useState } from "react";
import { useUser } from "@clerk/react";
import { toast } from "sonner";
import { MapPin, Pencil, Plus, Star, Trash2 } from "lucide-react";
import { useAuthedApi, apiError, addressLine } from "@/lib/api";
import AddressForm from "@/components/account/AddressForm";

export default function AddressBook() {
  const api = useAuthedApi();
  const { user } = useUser();
  const [list, setList] = useState(null);
  const [editing, setEditing] = useState(null); // null, "new" or an address id
  const [saving, setSaving] = useState(false);

  useEffect(() => { api("get", "/addresses").then(setList).catch(() => setList([])); }, [api]);

  const run = async (fn, ok) => {
    setSaving(true);
    try { setList(await fn()); setEditing(null); if (ok) toast.success(ok); }
    catch (err) { toast.error(apiError(err, "Opération impossible")); }
    finally { setSaving(false); }
  };
  const save = (f) => run(() => (editing === "new" ? api("post", "/addresses", f) : api("put", `/addresses/${editing}`, f)),
    editing === "new" ? "Adresse ajoutée" : "Adresse modifiée");
  const remove = (a) => window.confirm(`Supprimer l'adresse « ${a.label || a.address} » ?`) && run(() => api("delete", `/addresses/${a.id}`), "Adresse supprimée");
  const makeDefault = (a) => run(() => api("post", `/addresses/${a.id}/default`), "Adresse par défaut mise à jour");

  if (!list) return <div className="meta">Chargement…</div>;

  return (
    <div className="grid gap-4" data-testid="address-book">
      {list.length === 0 && editing !== "new" && (
        <div className="empty" style={{ padding: "32px 0" }} data-testid="address-empty">Aucune adresse enregistrée. Ajoute-en une pour commander plus vite.</div>
      )}
      {list.map((a) => (
        <div key={a.id} className={`panel address-card ${a.is_default ? "is-default" : ""}`} data-testid={`address-card-${a.id}`}>
          {editing === a.id ? (
            <AddressForm initial={a} onSubmit={save} onCancel={() => setEditing(null)} saving={saving} />
          ) : (
            <div className="flex justify-between gap-4 flex-wrap">
              <div className="min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <MapPin size={15} className="y" /><b>{a.label || "Adresse"}</b>
                  {a.is_default && <span className="default-chip" data-testid="address-default-chip">Par défaut</span>}
                </div>
                <div>{a.full_name} · <span className="mono">{a.phone}</span></div>
                <div className="meta mt-1">{addressLine(a)}</div>
              </div>
              <div className="flex gap-2 items-start flex-wrap">
                {!a.is_default && <button className="btn btn-ghost btn-sm" disabled={saving} onClick={() => makeDefault(a)} data-testid={`address-make-default-${a.id}`}><Star size={13} /> Par défaut</button>}
                <button className="btn btn-ghost btn-sm" disabled={saving} onClick={() => setEditing(a.id)} data-testid={`address-edit-${a.id}`}><Pencil size={13} /> Modifier</button>
                <button className="btn btn-ghost btn-sm danger" disabled={saving} onClick={() => remove(a)} data-testid={`address-delete-${a.id}`}><Trash2 size={13} /> Supprimer</button>
              </div>
            </div>
          )}
        </div>
      ))}
      {editing === "new" ? (
        <div className="panel"><h3 className="display mb-4" style={{ fontSize: 18 }}>Nouvelle adresse</h3>
          <AddressForm defaultName={user?.fullName || ""} onSubmit={save} onCancel={() => setEditing(null)} saving={saving} />
        </div>
      ) : (
        <button className="btn btn-ghost w-fit" onClick={() => setEditing("new")} data-testid="address-add-button"><Plus size={14} /> Ajouter une adresse</button>
      )}
    </div>
  );
}
