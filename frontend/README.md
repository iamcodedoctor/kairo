# Kairo web client

React, TypeScript, Vite and TanStack Query power the tracker. Follow the [root setup](../README.md#run-the-demo) to start PostgreSQL and Django first. From this directory run `npm ci` and `npm run dev`. The browser connects to [localhost:5173](http://localhost:5173/) and Vite proxies `/api/` to Django on port 8000.

- [Routes](src/app/router.tsx) define the workspace pages.
- [App layout](src/layouts/AppLayout.tsx) loads records, switches workspaces and refreshes tracker data.
- [Overview](src/pages/DashboardPage.tsx) presents stages, tasks and messages that need attention.
- [Tracker components](src/features/tracker/) handle application details, timelines and corrections.
- [Settings](src/pages/SettingsPage.tsx) exposes Gmail controls and display preferences.

Run `npm run lint` and `npm run build` to check the client and generate `dist/`. [View screenshots](../docs/TOUR.md).
