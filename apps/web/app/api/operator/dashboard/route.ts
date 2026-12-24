import { getOperatorDashboard } from "../../../../lib/operator-api";

export const dynamic = "force-dynamic";

/** Server-side BFF: it never forwards the operator token to the browser. */
export async function GET() {
  return Response.json(await getOperatorDashboard(), { headers: { "Cache-Control": "no-store" } });
}
