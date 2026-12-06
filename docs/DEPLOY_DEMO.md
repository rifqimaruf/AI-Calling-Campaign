# Host the assessment demo

GitHub Pages serves the static assessment landing page. Cloud Run serves the existing FastAPI dashboard with a fresh synthetic SQLite database per instance. The hosted app exposes the read-only dashboard and CSS routes. Its container has no Retell configuration, webhook route, or outbound entry point.

## 1. Prepare the Google Cloud project

1. Open [New Project](https://console.cloud.google.com/projectcreate), create a dedicated demo project, and note its **Project ID**.
2. In Google Cloud Console, select the project and link an active billing account under **Billing**. Cloud Run, Cloud Build, and Artifact Registry usage can incur charges.
3. In **APIs & Services**, enable **Cloud Run Admin API** if the Cloud Run page prompts for it. Follow the Cloud Build setup prompts for any other required APIs.

[Create a project](https://docs.cloud.google.com/resource-manager/docs/creating-managing-projects) · [Link billing](https://docs.cloud.google.com/billing/docs/how-to/modify-project)

## 2. Deploy the dashboard directly from GitHub

Verify that the reviewed release on GitHub includes the root [Dockerfile](../Dockerfile). In Google Cloud Console, select the demo project and open **Cloud Run → Services → Connect repository**.

1. Choose **Cloud Build**, then **Set up with Cloud Build**. Connect your GitHub account and grant the GitHub app access only to the assessment repository.
2. Select the repository. Under **Build configuration**, use branch `^main$`, build type **Dockerfile**, and source location `Dockerfile`. The Docker build context is the repository root.
3. Set the service name, such as `aicalling-api`, and choose **Jakarta (`asia-southeast2`)**. Use zero minimum instances and one maximum instance for the demo. The instance limit is separate from billing.
4. After approving public access for the synthetic dashboard, choose **Allow unauthenticated access**. Leave environment variables and secrets empty. Cloud Run supplies `PORT`.
5. Click **Create**, then check build and revision status. Future pushes to the selected branch can trigger new builds and revisions.

Open the HTTPS service URL in an incognito window. The overview should display **Simulation mode** and the synthetic seed. `/openapi.json` and `/webhooks/retell` should return 404. A new instance reseeds the dashboard. [Cloud Run GitHub deployment](https://docs.cloud.google.com/run/docs/continuous-deployment#set-up-with-cloud-build) · [Cloud Run regions](https://docs.cloud.google.com/run/docs/locations)

## 3. Publish the assessment landing page

1. Confirm the reviewed repository release is on GitHub and readable by the assessment audience.
2. In **Settings → Pages**, set **Source** to **GitHub Actions**.
3. In **Settings → Secrets and variables → Actions → Variables**, add `CLOUD_RUN_DEMO_URL` with the public Cloud Run `run.app` service URL.
4. In **Actions**, run **Publish assessment landing page** on the default branch. The workflow runs only when manually triggered. Without the variable, the site links to the static dashboard preview.
5. Test the published site in an incognito window. Check the demo button, validation JSON, and documentation links.

[Configure Pages publishing](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

## Local previews

From the project root, run the same dashboard app with a loopback bind:

```powershell
uv run --locked uvicorn scripts.run_cloud_demo:app --host 127.0.0.1 --port 8797 --no-access-log
```

Build the Pages preview in an isolated folder. Substitute the GitHub repository URL you plan to share:

```powershell
uv run --locked python -m scripts.build_assessment_site --output private/pages-preview --repository-url https://github.com/OWNER/REPOSITORY
uv run --locked python -m http.server 8798 --bind 127.0.0.1 --directory private/pages-preview
```

[Dashboard preview](http://127.0.0.1:8797/) · [Landing page preview](http://127.0.0.1:8798/)
