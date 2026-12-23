import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { api, type Page } from "./api";

/**
 * Server-side pagination over an API list endpoint.
 *
 * The endpoint already returns `{ items, total, limit, offset }`; this hook keeps
 * the page index in sync and appends `limit`/`offset` to the path. Use it for
 * endpoint-backed tables. For locally filtered lists, use {@link useClientPagination}.
 */
export function usePagedQuery<T>(
  key: readonly unknown[],
  path: string,
  pageSize = 20,
  options: { enabled?: boolean; retry?: boolean | number } = {},
) {
  const [page, setPage] = useState(0);
  const separator = path.includes("?") ? "&" : "?";

  const query = useQuery<Page<T>>({
    queryKey: [...key, page, pageSize],
    queryFn: () =>
      api<Page<T>>(
        `${path}${separator}limit=${pageSize}&offset=${page * pageSize}`,
      ),
    enabled: options.enabled,
    retry: options.retry,
  });

  const total = query.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));

  useEffect(() => {
    // Clamp after deletes/revocations shrink the collection below the current page.
    if (page > pageCount - 1) setPage(pageCount - 1);
  }, [page, pageCount]);

  return {
    ...query,
    page,
    setPage,
    pageSize,
    total,
  };
}

/**
 * Client-side pagination over an already fetched, locally filtered array.
 *
 * `resetKey` should change whenever the filter changes, so the view jumps back
 * to the first page instead of showing an empty window.
 */
export function useClientPagination<T>(
  items: T[],
  pageSize = 10,
  resetKey: unknown = items.length,
) {
  const [page, setPage] = useState(0);

  useEffect(() => {
    setPage(0);
  }, [resetKey]);

  const pageCount = Math.max(1, Math.ceil(items.length / pageSize));
  const current = Math.min(page, pageCount - 1);

  return {
    items: items.slice(current * pageSize, current * pageSize + pageSize),
    page: current,
    setPage,
    pageSize,
    total: items.length,
  };
}
