# Manual deployment with Render and Neon

One Render web service serves Vue and FastAPI on the same URL. A separate Neon PostgreSQL database stores conversations and timers. No hosted service is created by downloading the project.

## 1. Publish the source

Create a new public GitHub repository for this round. Upload the extracted project contents, including the prebuilt frontend/app.js, render.yaml, README.md and ARCHITECTURE.md. Keep render.yaml at the root. Never upload .env, your virtual environment, the pilot ZIP, screenshots of the dashboard with real data, customer messages or credentials. Check the public repository from a signed-out browser. If using Git from the extracted directory, inspect the staged filenames before committing.

## 2. Create a free database

In the [Neon console](https://console.neon.tech/), choose Free, create a dedicated project and open Connect. Copy the PostgreSQL connection string with TLS settings into the hosting dashboard only. Use the database owner for the first schema setup. The database must start empty for a new deployment. Keep the connection string private.

## 3. Create the web service

In the [Render dashboard](https://dashboard.render.com/), create a Blueprint from the repository. Check the preview. It should contain one **Free** Python web service. Stop if a charge or paid resource appears. The included render.yaml enables the evaluation routes and leaves automatic bulk polling off. It asks for three private variables.

| Variable | Value |
|---|---|
| DATABASE_URL | The Neon connection string including TLS settings. |
| APP_SECRET | A fresh Fernet key. Generate it below and retain it across deployments. |
| OPS_PASSWORD | A new, long, random password for staff. Minimum 12 characters. |

Run this command privately in the extracted directory after installing the dependencies. Copy the resulting key into the APP_SECRET field only.

```powershell
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep TMS_API_KEY unset for a staff simulator and isolated live evaluation requests. To operate the desk against a real sandbox tenant, add only that tenant's test key to Render's private environment and restart. Avoid sharing the live desk password publicly. If a reviewer needs desk access, use a separate demo deployment or privately provided temporary credentials. The evaluation hooks require only the tester's own sandbox key.

## 4. Verify before submitting

1. Visit the HTTPS service URL and /health. Confirm unauthenticated visitors see staff sign-in. Sign in and run the lost-response example.
2. Generate a customer link and open it in a private browser. Test staff takeover, staff reply, auto-refresh and STOP.
3. With RestFox, send both evaluation requests from the README using a disposable key and open AWB. Confirm exactly one matching courier event after a repeated Yes. Never put the key in a URL.
4. Close all tabs for at least 20 minutes. Measure the next request and confirm overdue reminders run once on wake. Recheck availability and quotas through 31 January. Do not lock a submission until these checks pass.

## Limits

[Render Free](https://render.com/docs/free) sleeps after 15 idle minutes. Restart may take about a minute. A paused service delays background jobs and can miss a short evaluator timeout. Render's free PostgreSQL expires after 30 days. This is why the blueprint uses a separately supplied [Neon Free](https://neon.com/docs/introduction/plans) database. Neon has monthly compute and data limits. This setup cannot guarantee always-on availability. Stay on the free tiers and do not enable paid upgrades under the ₹10 budget.

[FastAPI deployment reference](https://render.com/docs/deploy-fastapi) · [Blueprint specification](https://render.com/docs/blueprint-spec)
