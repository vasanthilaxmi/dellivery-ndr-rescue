# Manual deployment with Render and Neon

One Render web service serves Vue and FastAPI on the same URL. A separate Neon PostgreSQL database stores conversations and timers. No hosted service is created by downloading the project.

## 1. Publish the source

Create a new public GitHub repository for this round. Upload the extracted project contents, including the prebuilt frontend/app.js, render.yaml, README.md and ARCHITECTURE.md. Keep render.yaml at the root. Never upload .env, your virtual environment, the pilot ZIP, screenshots of the dashboard with real data, customer messages or credentials. Check the public repository from a signed-out browser. If using Git from the extracted directory, inspect the staged filenames before committing.

## 2. Create a free database

In the [Neon console](https://console.neon.tech/), choose Free, create a dedicated project and open Connect. Copy the PostgreSQL connection string with TLS settings into the hosting dashboard only. Use the database owner for the first schema setup. The database must start empty for a new deployment. Keep the connection string private.

## 3. Create the web service

In the [Render dashboard](https://dashboard.render.com/), create a Blueprint from the repository. Check the preview. It should contain one **Free** Python web service. Stop if a charge or paid resource appears. The Blueprint enables evaluation, polling and AI. Supply the five private values below. Existing services need new secret values added manually in Environment. Never put a secret in the repository.

| Variable | Value |
|---|---|
| DATABASE_URL | The Neon connection string including TLS settings. |
| APP_SECRET | A fresh Fernet key. Generate it below and retain it across deployments. |
| TMS_API_KEY | Dedicated staff sandbox key. The worker automatically creates chats from open NDRs. |
| GROQ_API_KEY | A fresh private provider key. Restrict spending at the provider. |
| OPS_PASSWORD | A new, long, random password for staff. Minimum 12 characters. |

Run this command privately in the extracted directory after installing the dependencies. Copy the resulting key into the APP_SECRET field only.

```powershell
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

For an isolated local demo leave the staff TMS key empty. With a configured staff key, verify a real open NDR appears once. For a private AI test use synthetic data. In a simulator the lost-response button exercises recovery. In sandbox mode use an existing open shipment instead. Avoid sharing the live desk password publicly. If a reviewer needs desk access, use a separate demo deployment or privately provided temporary credentials. The evaluation hooks require only the tester's own sandbox key.

## 4. Verify before submitting

1. Visit the HTTPS service URL and /health. Confirm unauthenticated visitors see staff sign-in. Sign in and verify the expected courier mode. Confirm that polling opens one chat per NDR and that a second scan sends no duplicate greeting.
2. Generate a customer link and open it in a private browser. Test staff takeover, staff reply, auto-refresh and STOP.
3. With RestFox, send both evaluation requests from the README using a disposable key and open AWB. Confirm exactly one matching courier event after a repeated Yes. Never put the key in a URL.
4. Close all tabs for at least 20 minutes. Measure the next request and confirm overdue reminders run once on wake. Recheck availability and quotas through 31 January. Do not lock a submission until these checks pass.

## Operational checks

A successful health request proves the server responds. Verify database access by signing in and opening the desk. Validate Groq with a synthetic question and check that a natural-language reply produces the expected confirmation in the same chat. Test with a known delivered AWB before treating the rescue rate as verified. Confirm that status and a timestamped timeline event are both DELIVERED and that delivery follows the verified recovery.

The worker creates and greets a web conversation. Sending the private link over an external messaging channel remains separate. A large backlog can exceed the 30-minute target under the shared courier quota. For a continuously running pilot, use an always-on service within an approved budget.

## Limits

[Render Free](https://render.com/docs/free) sleeps after 15 idle minutes. Restart may take about a minute. A paused service delays background jobs and can miss a short evaluator timeout. Render's free PostgreSQL expires after 30 days. This is why the blueprint uses a separately supplied [Neon Free](https://neon.com/docs/introduction/plans) database. Neon has monthly compute and data limits. This setup cannot guarantee always-on availability. Stay on the free tiers and do not enable paid upgrades under the ₹10 budget.

[FastAPI deployment reference](https://render.com/docs/deploy-fastapi) · [Blueprint specification](https://render.com/docs/blueprint-spec)
