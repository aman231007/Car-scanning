import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";

import { fetchAnalyses, insertAnalysis } from "./history.server";

export const listAnalyses = createServerFn({ method: "GET" }).handler(async () => fetchAnalyses());

const newAnalysis = z.object({
  jobId: z.string().min(1).max(200),
  fileName: z.string().max(300).nullable(),
  speedLimit: z.number().int().min(1).max(400),
  carCount: z.number().int().min(0).max(100000),
  maxKmh: z.number().min(0).max(1000).nullable(),
  thumbnailUrl: z.string().url().max(2000).nullable(),
});

export const recordAnalysis = createServerFn({ method: "POST" })
  .inputValidator((data) => newAnalysis.parse(data))
  .handler(async ({ data }) => insertAnalysis(data));
