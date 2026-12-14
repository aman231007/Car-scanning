<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.

## What Lovable manages

Rules outside this block are the project's own. Change the pieces below in
Lovable, not by hand. With the [Lovable MCP](https://mcp.lovable.dev)
connected, `send_message` asks Lovable to do it; otherwise ask the user to
use the editor.

- **Database.** Do not add or edit `supabase/migrations/` or `drizzle/`.
  Ask Lovable to change the schema.
- **Generated files.** Do not edit a file whose header says it is automatically
  generated.
- **AI gateway.** Keep model calls on Lovable's gateway, and keep
  `LOVABLE_API_KEY` out of browser code.
- **Connectors.** Lovable provides native connectors. `list_connectors` shows
  which are enabled; `get_connector_setup_url` only returns the dashboard link. When a
  connector is enabled, calls go through the connector gateway and need
  `LOVABLE_API_KEY`. When Lovable does not provide one, users can bring their
  own key and store it in Secrets.
- **Secrets.** Lovable manages them. Do not put secret values in the repo.
<!-- LOVABLE:END -->

## Project rules

- The Blitzer video API is external and called straight from the browser (`src/lib/blitzer-api.ts`), never proxied through server functions: uploads are up to 500 MB and the API may run on the user's own machine.
- API base URL: `VITE_API_URL`, falling back to `DEFAULT_API_URL` in `src/lib/config.ts`, because `.env` is generated and not editable.
- All API error text goes through `friendlyMessage` / `errorText`; never show raw API errors.
- Speed colour and summary rules live only in `src/lib/speed.ts` (tested in `src/test/speed.test.ts`); components never compare km/h to the limit themselves.
- History is the `analyses` table, read and written only through `src/lib/history.functions.ts` (publishable-key client, no sign-in).
- Chosen speed limit and file name travel between pages as URL search params (`src/lib/job-search.ts`), since the API result does not return them.
- Dates are formatted with a fixed Europe/Berlin time zone so server and browser render the same text.
