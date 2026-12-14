import { useQuery } from "@tanstack/react-query";
import { Link, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useEffect } from "react";

import { ApiMissingNotice, ErrorNotice } from "@/components/Notice";
import { ProcessingView } from "@/components/ProcessingView";
import { Button } from "@/components/ui/button";
import { errorText, getApiBase, getJob, stepIndex } from "@/lib/blitzer-api";
import { parseJobSearch } from "@/lib/job-search";
import { formatEta } from "@/lib/speed";

export const Route = createFileRoute("/jobs/$id")({
  validateSearch: parseJobSearch,
  head: () => ({
    meta: [
      { title: "Auswertung läuft – Blitzer" },
      { name: "description", content: "Dein Video wird ausgewertet: Autos erkennen, Geschwindigkeit messen, Video rendern." },
      { property: "og:title", content: "Auswertung läuft – Blitzer" },
      { property: "og:description", content: "Dein Video wird ausgewertet." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: JobPage,
});

function JobPage() {
  const { id } = Route.useParams();
  const search = Route.useSearch();
  const navigate = useNavigate();
  const apiReady = getApiBase() !== null;

  const job = useQuery({
    queryKey: ["job", id],
    queryFn: () => getJob(id),
    enabled: apiReady,
    retry: false,
    // Poll every 2 s until the job is finished; keeps trying while the API is briefly unreachable.
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "done" || status === "error" ? false : 2000;
    },
  });

  const status = job.data?.status;
  useEffect(() => {
    if (status === "done") {
      void navigate({ to: "/ergebnis/$id", params: { id }, search, replace: true });
    }
  }, [status, id, search, navigate]);

  const newVideo = (
    <Button asChild>
      <Link to="/">Neues Video auswerten</Link>
    </Button>
  );

  if (!apiReady) return <div className="mx-auto max-w-2xl"><ApiMissingNotice /></div>;

  if (job.data?.status === "error") {
    return (
      <div className="mx-auto max-w-2xl">
        <ErrorNotice title={job.data.errorText ?? "Die Auswertung hat nicht geklappt."} action={newVideo}>
          Es wurde nichts gespeichert. Du kannst es mit einem anderen Video noch einmal versuchen.
        </ErrorNotice>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <ProcessingView
        progress={job.data?.progress ?? 0}
        activeStep={job.data ? stepIndex(job.data) : 1}
        etaText={job.data ? formatEta(job.data.etaSeconds) : "Status wird geladen …"}
        fileName={search.name}
      />
      {job.isError ? (
        <div className="mx-auto max-w-2xl">
          <ErrorNotice title={errorText(job.error)} action={newVideo}>
            Wir versuchen es automatisch weiter.
          </ErrorNotice>
        </div>
      ) : null}
    </div>
  );
}
