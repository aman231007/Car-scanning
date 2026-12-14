import { Link } from "@tanstack/react-router";

export function BlitzerMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true">
      <rect width="64" height="64" rx="16" className="fill-primary" />
      <path d="M36 8 16 36h13l-3 20 22-30H34z" className="fill-primary-foreground" />
    </svg>
  );
}

const navLink =
  "rounded-full px-3.5 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground data-[status=active]:bg-secondary data-[status=active]:text-foreground";

export function AppHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur-md">
      <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <Link to="/" className="flex items-center gap-2.5">
          <BlitzerMark className="size-8 shrink-0" />
          <span className="text-lg font-bold tracking-tight">Blitzer</span>
        </Link>
        <nav className="flex items-center gap-1" aria-label="Hauptnavigation">
          <Link to="/" className={navLink} activeOptions={{ exact: true }}>
            Auswerten
          </Link>
          <Link to="/verlauf" className={navLink}>
            Verlauf
          </Link>
        </nav>
      </div>
    </header>
  );
}
