import { createClient } from "@supabase/supabase-js";

import type { Database } from "@/integrations/supabase/types";

function publicClient() {
  const key = process.env["SUPABASE_PUBLISHABLE_KEY"]!;
  return createClient<Database>(process.env["SUPABASE_URL"]!, key, {
    auth: { storage: undefined, persistSession: false, autoRefreshToken: false },
    global: {
      fetch: (input, init) => {
        const headers = new Headers(init?.headers);
        if (key.startsWith("sb_") && headers.get("Authorization") === `Bearer ${key}`) {
          headers.delete("Authorization");
        }
        headers.set("apikey", key);
        return fetch(input, { ...init, headers });
      },
    },
  });
}

export type Analysis = {
  id: string;
  jobId: string;
  fileName: string | null;
  speedLimit: number;
  carCount: number;
  maxKmh: number | null;
  thumbnailUrl: string | null;
  createdAt: string;
};

export async function fetchAnalyses(): Promise<{ items: Analysis[]; failed: boolean }> {
  const { data, error } = await publicClient()
    .from("analyses")
    .select("id, job_id, file_name, speed_limit, car_count, max_kmh, thumbnail_url, created_at")
    .order("created_at", { ascending: false })
    .order("id")
    .limit(100);
  if (error) {
    console.error("fetchAnalyses", error.message);
    return { items: [], failed: true };
  }
  return {
    failed: false,
    items: data.map((row) => ({
      id: row.id,
      jobId: row.job_id,
      fileName: row.file_name,
      speedLimit: row.speed_limit,
      carCount: row.car_count,
      maxKmh: row.max_kmh,
      thumbnailUrl: row.thumbnail_url,
      createdAt: row.created_at,
    })),
  };
}

export type NewAnalysis = {
  jobId: string;
  fileName: string | null;
  speedLimit: number;
  carCount: number;
  maxKmh: number | null;
  thumbnailUrl: string | null;
};

/** A job is stored once; opening its result again changes nothing. */
export async function insertAnalysis(input: NewAnalysis): Promise<{ ok: boolean }> {
  const { error } = await publicClient().from("analyses").upsert(
    {
      job_id: input.jobId,
      file_name: input.fileName,
      speed_limit: input.speedLimit,
      car_count: input.carCount,
      max_kmh: input.maxKmh,
      thumbnail_url: input.thumbnailUrl,
    },
    { onConflict: "job_id", ignoreDuplicates: true },
  );
  if (error) console.error("insertAnalysis", error.message);
  return { ok: !error };
}
