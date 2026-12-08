# Legacy special archives implementation plan

> Use `superpowers:executing-plans` for the main implementation; bounded parser/UI tasks may use `multi-agent-workflow`. No commit/push without an existing user instruction.

**Goal:** Restore the three lost legacy blocks on existing pages and support episode-level review of video-derived question drafts.

**Architecture:** A `card_collection` module contains static groups. An `episode_archive` module references separately stored `show_episodes`; public reads exclude drafts, editorial writes require editor/admin. An optional local media tool prepares drafts without adding STT dependencies to the application.

**Tech stack:** Existing FastAPI/Motor/Pydantic + React/Tailwind; optional isolated yt-dlp/FFmpeg/STT tooling.

**Spec:** `docs/ai/tasks/legacy-special-archives.md`.

## Constraints and review focus

- Preserve URLs, all unrelated fields/modules and every legacy duplicate; missing answers remain explicitly missing.
- Bind source/show identity; never overwrite a reviewed episode on retry; require revision on publication.
- Exclude drafts and internal raw provenance from public responses; keep archive writes editor/admin-only.
- Sanitize imported names/links, remap legacy images/internal paths, render `#` cards without a false link.
- Operate only on the modern local stack. Read classic sources; no Beget/SSH. Test backups/rollback before calling migration complete.

## Tasks

- [x] **1. Pure legacy parser — Luna/high.** Own `backend/services/legacy_special_archives.py`, `backend/tests/test_legacy_special_archives.py`. Test chunk arguments, recursive known includes, main/extra questions, duplicates/missing fields, all card groups and unsafe links; then implement pure parsing with stable source identities.
- [x] **2. Archive contract/API — primary Sol/high.** Add `backend/models/show_episode.py`, `backend/services/show_episodes.py`, `backend/routes/show_episodes.py`, relevant tests and server registration/indexes. Public episode lists/detail; editor/admin draft import/list/review/publish; idempotence, visibility and revision conflicts.
- [x] **3. Public/editor components — Luna/high.** New archive/card components and focused tests; main agent owns shared renderer/editor/registry/App/navigation integration. Verify episode selection/search, missing answer, static links and whole-episode publication.
- [x] **4. Guarded legacy migration — primary Sol/high.** Add export/import tool using existing MODX link mapping, private exact backups, target IDs, source fingerprint, dry-run, repeat and rollback. Apply only after parser/API/UI tests.
- [x] **5. Video pilot — primary Sol/high.** Resolve the supplied playlists; test actual captions/audio access; save timestamped transcript and structured draft from one episode per show; ingest as draft, never auto-publish. Record real blockers; do not claim a complete refresh from a subtitle listing alone.
- [x] **6. Integrate and verify — primary Sol/high.** Required backend/frontend checks, live API/UI on3000/8001, fixture cleanup and preserved data comparison. Update task context/index with exact results and remaining scope.

Pilot completed with a limit: Kontakty produced 5 questions; Gromkiy vopros produced 8 recoverable questions and explicit omission warnings. Both are private drafts. OCR and bulk playlist refresh remain future work; see the task context for exact verification and active rollback journal.
