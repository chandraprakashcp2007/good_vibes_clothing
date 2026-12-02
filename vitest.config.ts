import { resolve } from "node:path";
import { cloudflareTest, readD1Migrations } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [
    cloudflareTest(async () => ({
      config: resolve(import.meta.dirname, "web/cloudflare.config.ts"),
      miniflare: {
        bindings: {
          TEST_MIGRATIONS: await readD1Migrations(resolve(import.meta.dirname, "cloudflare/migrations"))
        }
      }
    }))
  ],
  test: {
    include: ["cloudflare/**/*.test.ts"],
    setupFiles: ["./cloudflare/test-setup.ts"],
    testTimeout: 30_000
  }
});
