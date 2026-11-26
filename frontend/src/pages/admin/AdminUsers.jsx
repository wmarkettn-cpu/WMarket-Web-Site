import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuthedApi } from "@/lib/api";

export default function AdminUsers() {
  const api = useAuthedApi();
  const [data, setData] = useState({ roles: [], users: [] });
  const load = useCallback(() => api("get", "/users").then(setData), [api]);
  useEffect(() => { load(); }, [load]);

  const change = async (u, role) => {
    try {
      await api("patch", `/users/${u.user_id}/role`, { role });
      toast.success("Rôle mis à jour");
    } catch (err) {
      toast.error(err.response?.status === 409 ? "Il faut garder au moins un admin" : "Action refusée");
    }
    load();
  };

  return (
    <div className="panel overflow-x-auto" style={{ padding: 0 }} data-testid="admin-users">
      <table className="table">
        <thead><tr><th>Email</th><th>Nom</th><th>Inscrit le</th><th>Rôle</th></tr></thead>
        <tbody>
          {data.users.map((u) => (
            <tr key={u.user_id} data-testid={`admin-user-row-${u.user_id}`}>
              <td>{u.email || u.user_id}</td>
              <td>{u.name || "—"}</td>
              <td className="meta">{u.created_at ? new Date(u.created_at).toLocaleDateString("fr-TN") : "—"}</td>
              <td>
                <select className="input" style={{ width: 140, padding: "7px 10px", fontSize: 13 }} value={u.role} onChange={(e) => change(u, e.target.value)} data-testid={`admin-user-role-select-${u.user_id}`}>
                  {data.roles.map((r) => <option key={r} value={r}>{r === "admin" ? "Admin" : "Client"}</option>)}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
