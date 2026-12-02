import { bindings, defineConfig } from "cf/config";
import * as entrypoint from "../cloudflare/worker.ts" with { type: "cf-worker" };

const knownProductionDatabaseId = "6e647758-4d77-4e3c-87f4-38aa634150b9";
const localDatabaseId = "00000000-0000-4000-8000-000000000001";
const d1IdPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default defineConfig(({ mode }) => {
  if (mode === "production" || mode === undefined) {
    throw new Error("Production builds are intentionally disabled; use an approved staging mode.");
  }

  const isStaging = mode === "staging";
  const stagingDatabaseId = process.env.GV_STAGING_D1_ID;
  if (isStaging) {
    if (!stagingDatabaseId || !d1IdPattern.test(stagingDatabaseId)) {
      throw new Error("Set GV_STAGING_D1_ID to a separately approved staging D1 database UUID.");
    }
    if (stagingDatabaseId === knownProductionDatabaseId) {
      throw new Error("The existing GOOD VIBES production D1 database is not allowed in staging configuration.");
    }
  }

  const localMode = mode === "development" || mode === "test";
  if (!localMode && !isStaging) {
    throw new Error(`Unsupported Cloudflare mode: ${mode}`);
  }

  return {
    worker: {
      name: isStaging ? "good-vibes-store-staging" : mode === "test" ? "good-vibes-store-test" : "good-vibes-store-local",
      compatibilityDate: "2026-11-29",
      entrypoint,
      assets: {
        htmlHandling: "none",
        notFoundHandling: "404-page",
        runWorkerFirst: [
          "/",
          "/api/*",
          "/healthz",
          "/owner",
          "/owner/*",
          "/owner-login",
          "/owner-login.html",
          "/owner-login.js",
          "/track",
          "/my-orders",
          "/uploads/products/*"
        ]
      },
      env: {
        DB: bindings.d1({
          name: isStaging ? "GV_STAGING_DB" : "GV_DB",
          id: isStaging ? stagingDatabaseId : localDatabaseId,
          dev: { remote: false }
        }),
        ASSETS: bindings.assets(),
        APP_ENV: bindings.text(isStaging ? "staging" : mode)
      }
    }
  };
});
