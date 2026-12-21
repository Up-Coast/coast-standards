// Small in-memory example. Production code obtains actors from trusted sessions and
// commits the approval, idempotency key and outbox row in one database transaction.
export type Actor = { account: string; role: "owner" | "viewer" };
export type State = {
  account: string;
  internalNote: string;
  approved: boolean;
  events: Array<{ type: "approved"; account: string }>;
};

export async function approve(actor: Actor | null, state: State) {
  if (!actor) return { status: 401, code: "SIGN_IN" } as const;
  if (actor.account !== state.account) return { status: 404, code: "MISSING" } as const;
  if (actor.role !== "owner") return { status: 403, code: "FORBIDDEN" } as const;
  if (!state.approved) {
    state.approved = true;
    state.events.push({ type: "approved", account: state.account });
  }
  return { status: 200, approved: true } as const;
}
