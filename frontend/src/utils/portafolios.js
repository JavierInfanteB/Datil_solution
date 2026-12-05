import { useCallback, useEffect, useState } from "react";
import apiClient from "../api/client";

// Portafolios de un cliente (RF-01): cada uno con su propio efectivo y sus posiciones; la cartera total es su suma.
// `client`: cuando el admin o el consultor miran los de un cliente; sin él, los propios.

/** [lista de portafolios (activos y cerrados, el Principal primero; null mientras carga), recargar]. */
export function usePortafolios(client) {
  const [portafolios, setPortafolios] = useState(null);
  const recargar = useCallback(
    () =>
      apiClient
        .get("/api/portfolios", { params: client ? { client } : undefined })
        .then(({ data }) => setPortafolios(data.portfolios))
        // Sin la lista la pantalla sigue como siempre: todo se opera en el Principal y se ve el total.
        .catch(() => setPortafolios([])),
    [client],
  );
  useEffect(() => {
    recargar();
  }, [recargar]);
  return [portafolios, recargar];
}

export const activos = (portafolios) => (portafolios ?? []).filter((p) => p.status === "activa");

export const nombresDe = (cuentas) => Object.fromEntries((cuentas ?? []).map((k) => [k.id, k.name]));

/** En qué portafolios está una fila del total: «Principal», o «Principal 10 · Retiro 5» si está en varios. */
export function enPortafolios(fila, nombres) {
  const partes = fila.accounts ?? [];
  return partes.map((a) => (partes.length > 1 ? `${nombres[a.account_id]} ${a.quantity}` : nombres[a.account_id])).join(" · ");
}
