export type JobSearch = { limit?: number; name?: string };

/** Search params that carry the chosen speed limit and file name between pages. */
export function parseJobSearch(search: Record<string, unknown>): JobSearch {
  const result: JobSearch = {};
  const limit = Number(search["limit"]);
  if (Number.isFinite(limit) && limit > 0) result.limit = Math.round(limit);
  const name = search["name"];
  if (typeof name === "string" && name.length > 0) result.name = name.slice(0, 200);
  return result;
}

export const DEFAULT_LIMIT_KMH = 50;
