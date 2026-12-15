# Kairo frontend

The React and TypeScript client uses Vite and npm. Run these commands from `frontend/` on Senyu.

- `npm ci` installs dependencies from the lockfile.
- `npm run dev` starts the development server. Forward port 5173 for remote development.
- `npm run lint` runs ESLint.
- `npm run build` checks TypeScript and builds the client in `dist/`.

Shared design tokens and browser defaults live in [src/index.css](src/index.css). The starter screen uses [src/App.css](src/App.css).
