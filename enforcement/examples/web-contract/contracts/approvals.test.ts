// A consumer owns these expectations independently of the provider's types and helpers.
import { approve } from "../src/modules/approvals";

type Viewer = { account: string; role: "owner" | "viewer" };
type RecordState = {
  account: string;
  internalNote: string;
  approved: boolean;
  events: Array<{ type: "approved"; account: string }>;
};
type Response =
  | { status: 401; code: "SIGN_IN" }
  | { status: 404; code: "MISSING" }
  | { status: 403; code: "FORBIDDEN" }
  | { status: 200; approved: true };

const call: (viewer: Viewer | null, state: RecordState) => Promise<Response> = approve;

function fresh(): RecordState {
  return { account: "a", internalNote: "private", approved: false, events: [] };
}

function check(ok: boolean, reason: string) {
  if (!ok) throw new Error(reason);
}

async function verify() {
  // AC-1. A denial preserves the record and queue and discloses only the agreed fields.
  const denied: Array<[Viewer | null, number, string]> = [
    [null, 401, "SIGN_IN"],
    [{ account: "a", role: "viewer" }, 403, "FORBIDDEN"],
    [{ account: "b", role: "owner" }, 404, "MISSING"],
  ];
  for (const [viewer, status, code] of denied) {
    const state = fresh();
    const result = await call(viewer, state);
    check(result.status === status && "code" in result && result.code === code, code);
    check(Object.keys(result).sort().join(",") === "code,status", "unexpected error fields");
    check(JSON.stringify(state) === JSON.stringify(fresh()), "denial changed state or emitted an event");
  }

  // AC-2. The right owner succeeds. Retrying returns the same public result and emits one event.
  const state = fresh();
  for (let attempt = 0; attempt < 2; attempt++) {
    const result = await call({ account: "a", role: "owner" }, state);
    check(result.status === 200 && result.approved && state.approved, "approval failed");
    check(Object.keys(result).sort().join(",") === "approved,status", "unexpected success fields");
    check(state.events.length === 1 && state.events[0].type === "approved" &&
      state.events[0].account === "a", "wrong event or duplicate delivery");
  }
}

void verify().then(() => console.log("approval contract passed"));
