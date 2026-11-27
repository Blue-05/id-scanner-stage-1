# College ID Scanner – Role-based authentication (Stage 1)

## Frontend routes
- `/` – shared login page
- `/guard/` – existing QR scanner (guard role)
- `/admin/` – temporary authenticated admin landing page; the supplied dashboard is integrated in Stage 2

## Backend setup
Install dependencies:

```bash
pip install -r requirements.txt
```

Configure these environment variables before starting the backend:

```bash
JWT_SECRET_KEY=<a-long-random-secret>
GUARD_USERNAME=guard
GUARD_PASSWORD=<choose-a-strong-password>
ADMIN_USERNAME=admin
ADMIN_PASSWORD=<choose-a-strong-password>
```

On startup, the backend creates the two accounts if they do not already exist. Existing account passwords are not overwritten on restart. To change a password, update the corresponding `users.password_hash` through a controlled password-reset procedure; do not store plaintext passwords in the database.

Run locally from the project root:

```bash
uvicorn backend.main:app --reload
```

The frontend JavaScript currently points to the deployed Render API URL. For local testing, change `API_URL` in `frontend/login.js` and `frontend/script.js` to `http://127.0.0.1:8000`.

## Important deployment settings
Set the four account environment variables and `JWT_SECRET_KEY` in Render's environment settings. Keep `ENVIRONMENT=production`. The backend refuses to start in production if `JWT_SECRET_KEY` is missing.

The current CORS allowlist is the existing Netlify site. If the frontend hostname changes, update `allow_origins` in `backend/main.py`.

## Security notes
- The login endpoint returns a short-lived JWT (30 minutes by default).
- The browser stores the token in `sessionStorage`, not persistent local storage.
- Backend endpoints enforce roles; hiding a page in the frontend is not treated as authorization.
- `/api/scan` and `/api/settings/exit-time` require the guard role.
- `/api/auth/me` requires a valid token.
- Logout clears the browser's session token. Because JWTs are stateless, a token already copied elsewhere remains valid until it expires.
