# ODA Marketing: Docker Setup
 
Runs the **ODA Marketing** Frappe app (`oda_marketing`) on **Frappe v16.34.0** in Docker. The stack contains only Frappe and `oda_marketing`; it does not include ERPNext, HRMS or other apps.
 
The first start creates the site and installs the app automatically. No manual `bench` commands are needed.
 
## Prerequisites
 
- Docker Desktop (Windows/macOS) or Docker Engine (Linux), with **Docker Compose v2** (`docker compose version` should work)
- About 4 GB of free RAM for Docker and about 5 GB of free disk space
- Internet access on the first run, to pull the images
- Free port **8081** (changeable, see below)
 
## Files you need
 
Keep these two files in the same folder:
 
| File | Purpose |
|---|---|
| `compose.yaml` | Defines all services |
| `.env.example` | Template for the configuration |
 
## Quick start
 
1. Copy the example config to `.env`:
 
   Windows (PowerShell):
   ```powershell
   Copy-Item .env.example .env
   ```
   Linux/macOS:
   ```bash
   cp .env.example .env
   ```
 
2. Open `.env` and set at least the two passwords (see [Configuration](#configuration)).
 
3. Start the stack from this folder:
   ```bash
   docker compose up -d
   ```
   The first start pulls the image and creates the site. This takes a few minutes.
 
4. Wait until site creation finishes:
   ```bash
   docker compose logs -f create-site
   ```
   When it ends without errors, press `Ctrl+C`.
 
5. Open **http://localhost:8081** and log in:
   - Username: `Administrator`
   - Password: the `ADMIN_PASSWORD` value from your `.env`
 
## Port
 
| Port | Service |
|---|---|
| **8081** (default) | Web UI (nginx frontend, port 8080 inside the container) |
 
Only this port is published. The database and Redis are not reachable from outside the Docker network.
 
To use a different port, change `HTTP_PORT` in `.env` and run `docker compose up -d` again.
 
## Configuration
 
All settings are in `.env`:
 
| Variable | Default | Description |
|---|---|---|
| `IMAGE` | `0ptimumdataanalytics/oda-marketing` | Docker image name |
| `IMAGE_TAG` | `16.34.0` | Image tag |
| `SITE_NAME` | `dev.localhost` | Frappe site name. Use your real domain for a hosted setup |
| `HTTP_PORT` | `8081` | Port on your machine |
| `DB_ROOT_PASSWORD` | `change-me-db` | MariaDB root password |
| `ADMIN_PASSWORD` | `change-me-admin` | Password for the `Administrator` user |
 
**Important:**
 
- Set `DB_ROOT_PASSWORD` and `ADMIN_PASSWORD` **before the first `docker compose up -d`**. They are applied only when the database and site are first created. Changing them later in `.env` does not change the existing database or admin password.
- Use alphanumeric passwords. Characters such as `$`, `#` and quotes can break the compose variable handling.
- Do not commit your `.env` to git.
 
## Check that it works
 
```bash
docker compose ps -a
docker compose exec backend bench version
docker compose exec backend bench --site dev.localhost list-apps
```
 
Expected output:
 
- `create-site` and `configurator` show **Exited (0)**. Every other service is **Up**.
- `bench version` shows `frappe 16.34.0` and `oda_marketing`.
- `list-apps` shows `frappe` and `oda_marketing`.
 
If you changed `SITE_NAME`, use that name in the last command.
 
## Everyday commands
 
| Task | Command |
|---|---|
| Stop (keeps data) | `docker compose stop` |
| Start again | `docker compose start` |
| Stop and remove containers (keeps data) | `docker compose down` |
| View logs | `docker compose logs -f backend` |
| Open a shell in the app container | `docker compose exec backend bash` |
 
## Reset everything
 
This **deletes the database and the site data**:
 
```bash
docker compose down -v
docker compose up -d
```
 
Use this when you want to change the database or admin password after the first run.
 
## Updating to a new image version
 
1. Set the new tag in `.env` (`IMAGE_TAG=<new-tag>`).
2. Pull and recreate:
   ```bash
   docker compose pull
   docker compose up -d
   ```
3. Run the database migration:
   ```bash
   docker compose exec backend bench --site dev.localhost migrate
   ```
 
Take a backup first:
```bash
docker compose exec backend bench --site dev.localhost backup --with-files
```
 
## Troubleshooting
 
| Problem | What to check |
|---|---|
| Page does not load | `docker compose ps -a`. Wait for `create-site` to finish (`docker compose logs create-site`) |
| Port already in use | Change `HTTP_PORT` in `.env`, then `docker compose up -d` |
| Login fails with the password in `.env` | The password in `.env` was changed after the first run. Use the original one, or reset (see above) |
| `create-site` fails | Read `docker compose logs create-site` and send the output to the app owner |
| Site not found / wrong site opens | `SITE_NAME` in `.env` must match the site that was created |
| Containers keep restarting | `docker compose logs <service>` for the service that restarts |
| Image cannot be pulled | Check internet access and that `IMAGE` and `IMAGE_TAG` in `.env` are correct |
 
## Notes
 
- Data is stored in Docker volumes (`sites`, `logs`, `db-data`, `redis-queue-data`) and survives `docker compose down`. It is removed only by `down -v`.