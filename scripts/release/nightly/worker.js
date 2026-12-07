// Starts the nightly Preview build: dispatches release.yml on main in the `preview` mode
// just after 00:00 UTC. GitHub starts scheduled runs hours late and can drop them, so the
// workflow's own schedules are only fallbacks. The workflow's gate publishes at most one
// Preview build per UTC day, so a late fallback run after this one publishes nothing.
// GITHUB_TOKEN is a Worker secret: a fine-grained token for this repository only, with
// Actions read and write.
export default {
  async scheduled(controller, env) {
    const response = await fetch(
      `https://api.github.com/repos/${env.REPOSITORY}/actions/workflows/release.yml/dispatches`,
      {
        method: "POST",
        headers: {
          Accept: "application/vnd.github+json",
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          "User-Agent": "spot64-nightly-preview",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        body: JSON.stringify({
          ref: "main",
          inputs: { mode: env.MODE },
          return_run_details: true,
        }),
      },
    );
    if (!response.ok) {
      throw new Error(
        `Starting the ${env.MODE} Release run failed: HTTP ${response.status} ${await response.text()}`,
      );
    }
    const run = await response.json();
    console.log(
      `Started the ${env.MODE} Release run for ${new Date(controller.scheduledTime).toISOString()}: ${run.html_url}`,
    );
  },
};
