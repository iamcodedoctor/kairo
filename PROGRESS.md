# Kairo development log

## 2026-12-14 — Phase 1, backend foundation and frontend scaffold

**Resume on 2026-12-15 at step 1.7.** The React and TypeScript project already exists. Keep npm and the existing package-lock.json for now. Skip Vite scaffolding and dependency selection until the current setup has been checked.

### Saved today

- Set up local PostgreSQL 17 in Compose with a separate application role and persistent volume.
- Configured the backend for Python 3.12 with uv, Django, REST Framework, Psycopg, drf-spectacular and Ruff. Split development and production settings and added environment loading.
- Added the custom UUID user, admin registration and first accounts migration.
- The developer confirmed Django checks passed, accounts.0001_initial was applied, and the database returned one user with a UUID primary key.
- React, TypeScript, Vite, React Router and TanStack Query are present. Frontend build and lint results are still unconfirmed.

### Next session

1. From the repository root, run the following on Senyu. Use npm ci first if dependencies are missing.

   ```bash
   cd frontend
   npm run build
   npm run lint
   npm run dev
   ```

2. Forward port 5173 if needed and verify the starter page in a browser. Port forwarding examples are in docs/helper_commands.txt.
3. Review the frontend choices before adding UI libraries. Next is step 1.8, connecting React to the first Django API endpoint.
4. Follow up on deferred Ruff findings, the shared DEBUG default, Django Admin login and ordinary-user permission checks. Two-user data isolation remains unverified.

Keep development and deployment on Senyu with LAN-only access. Work manually, one checkpoint at a time. The developer runs commands and delegates specific coding tasks. Keep credentials in the ignored root .env.
