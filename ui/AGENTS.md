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
  which are enabled; `add_connector` only returns the dashboard link. When a
  connector is enabled, calls go through the connector gateway and need
  `LOVABLE_API_KEY`. When Lovable does not provide one, users can bring their
  own key and store it in Secrets.
- **Secrets.** Lovable manages them. Do not put secret values in the repo.
<!-- LOVABLE:END -->

## Project rules

- Homepage 3D lives in `src/components/scene/`; one fixed R3F canvas is driven by scroll through the shared `story` object in `story.ts` (viewport-heights, never React state) — keeps 60fps and lets HTML sections and the camera stay in sync. Each homepage section is exactly one viewport tall and maps to one camera keyframe; add a section and a keyframe together.
- Device physics and Monte Carlo live in pure TS (`src/lib/sim/device.ts`, tested) and are shared by the 3D chips, homepage graphs and workspace — one source of truth for leakage math.
- Sample data from the original Qlarity package is preprocessed: wafers as compact JSON in `public/data/` (fetched), run/benchmark/oracle summaries in `src/data/` (imported). The workspace route is `ssr: false` so its loader can fetch relative URLs.
- `window.__story` exists in dev only so automated screenshots can jump the camera without waiting for scroll smoothing.
- The homepage loading screen (`src/components/home/LoadingScreen.tsx`) is server-rendered so it covers first paint, shows once per full page load (module flag), and exits after a minimum time once the 3D canvas sets `data-scene-ready` (with a max timeout) — so a slow or failed 3D load never blocks the page.
