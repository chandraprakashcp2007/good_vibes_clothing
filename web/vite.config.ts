import { readdirSync, readFileSync } from "node:fs";
import { relative, resolve, sep } from "node:path";
import { cloudflare } from "@cloudflare/vite-plugin";
import { defineConfig } from "vite";

const webRoot = import.meta.dirname;

function staticFiles(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = `${directory}/${entry.name}`;
    if (entry.isDirectory()) return entry.name.startsWith(".") || entry.name === "public" ? [] : staticFiles(path);
    const extension = entry.name.split(".").pop()?.toLowerCase();
    return entry.isFile() && extension && ["css", "js", "jpg", "jpeg", "png", "webp", "svg", "woff", "woff2"].includes(extension)
      ? [path]
      : [];
  });
}

export default defineConfig({
  publicDir: resolve(webRoot, "public"),
  plugins: [
    cloudflare(),
    {
      name: "good-vibes-static-assets",
      apply: "build",
      applyToEnvironment(environment) {
        return environment.name === "client";
      },
      generateBundle() {
        for (const file of staticFiles(webRoot)) {
          const fileName = relative(webRoot, file).split(sep).join("/");
          this.emitFile({ type: "asset", fileName, source: readFileSync(file) });
        }
      }
    }
  ],
  environments: {
    client: {
      build: {
        rollupOptions: {
          input: {
            index: `${webRoot}/index.html`,
            tracking: `${webRoot}/tracking.html`,
            myOrders: `${webRoot}/my-orders.html`,
            ownerLogin: `${webRoot}/owner-login.html`,
            ownerDashboard: `${webRoot}/owner/dashboard.html`
          }
        }
      }
    }
  }
});
