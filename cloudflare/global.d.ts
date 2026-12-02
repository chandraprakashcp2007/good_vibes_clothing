import type { D1Migration } from "cloudflare:test";

declare global {
  namespace Cloudflare {
    interface Env {
      DB: D1Database;
      ASSETS: Fetcher;
      APP_ENV: string;
      PRODUCT_IMAGES?: R2Bucket;
      PAYMENT_PROOFS?: R2Bucket;
      RAZORPAY_KEY_ID?: string;
      RAZORPAY_KEY_SECRET?: string;
      RAZORPAY_WEBHOOK_SECRET?: string;
      TEST_MIGRATIONS: D1Migration[];
    }
  }
}

export {};
