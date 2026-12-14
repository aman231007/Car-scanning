CREATE TABLE public.analyses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id text NOT NULL UNIQUE,
  file_name text,
  speed_limit integer NOT NULL DEFAULT 50,
  car_count integer NOT NULL DEFAULT 0,
  max_kmh numeric,
  thumbnail_url text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX analyses_created_at_idx ON public.analyses (created_at DESC, id);
GRANT SELECT, INSERT ON public.analyses TO anon, authenticated;
GRANT ALL ON public.analyses TO service_role;
ALTER TABLE public.analyses ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Anyone can read analyses" ON public.analyses FOR SELECT TO anon, authenticated USING (true);
CREATE POLICY "Anyone can add analyses" ON public.analyses FOR INSERT TO anon, authenticated
  WITH CHECK (
    char_length(job_id) BETWEEN 1 AND 200
    AND (file_name IS NULL OR char_length(file_name) <= 300)
    AND (thumbnail_url IS NULL OR char_length(thumbnail_url) <= 2000)
    AND speed_limit BETWEEN 1 AND 400
    AND car_count BETWEEN 0 AND 100000
  );