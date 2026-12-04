import { WakeNotice } from "@/components/WakeNotice";

// Streamed at once while a server-rendered page waits for the API (every route below app/).
export default function Loading() {
  return <WakeNotice />;
}
