// The public read-only demo. NEXT_PUBLIC_ variables are inlined at build time, so this is a
// constant in both server and client components. The API enforces the same rules on its own
// (DEMO_MODE=true): this flag only changes what the UI offers.
export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";
