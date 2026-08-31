import { useEffect, useState } from "react";
import { clearCrisis, getCrisisStatus, resetDemo, simulateCrisis, startRecovery } from "../../services/api";
import type { CrisisStatus } from "../../services/api";

/**
 * The demo centrepiece. The disruption injected here is real project
 * state, not an animation: the constraints it writes are the same ones
 * the agents already read, so the recovery that follows is the agents
 * genuinely solving a problem.
 */
export default function CrisisPanel({
  running,
  onStarted,
}: {
  running: boolean;
  onStarted: () => void;
}) {
  const [status, setStatus] = useState<CrisisStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string[] | null>(null);

  const load = () => getCrisisStatus().then(setStatus).catch(() => setStatus(null));
  useEffect(() => {
    load();
  }, [running]);

  const onSimulate = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await simulateCrisis();
      setResult(r.disruptions);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const onRecover = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await startRecovery();
      if (!r.accepted) setError(r.reason || "Could not start recovery.");
      else onStarted();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const onReset = async () => {
    setBusy(true);
    try {
      await clearCrisis();
      setResult(null);
      await load();
    } finally {
      setBusy(false);
    }
  };

  const onResetDemo = async () => {
    setBusy(true);
    setError(null);
    try {
      await resetDemo();
      setResult(null);
      await load();
      onStarted(); // nudge the shell to refresh derived views
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const active = status?.crisis_active;

  return (
    <div className="grid" style={{ gap: 16, maxWidth: 1100 }}>
      <div className="panel" style={active ? { borderColor: "rgba(242,85,91,0.45)" } : undefined}>
        <p className="panel-title" style={active ? { color: "var(--red-bright)" } : undefined}>
          {active ? "Production disruption active" : "Production crisis simulation"}
        </p>

        {!active && (
          <p style={{ margin: "0 0 16px", fontSize: 13, color: "var(--text-muted)", lineHeight: 1.65 }}>
            Injects a real disruption into the current shooting schedule: the lead actor becomes
            unavailable, the location is released early, and severe weather is forecast, all on the
            same shooting day. These are written as genuine constraints, so the agents have to solve
            an actual problem rather than replay a script.
          </p>
        )}

        {status && !status.has_schedule && !active && (
          <div
            style={{
              fontSize: 12.5,
              color: "var(--amber-bright)",
              background: "var(--amber-dim)",
              padding: "10px 12px",
              borderRadius: 8,
              marginBottom: 14,
              lineHeight: 1.55,
            }}
          >
            No shooting schedule exists yet. Run an analysis first, so the crisis has a real plan to
            disrupt.
          </div>
        )}

        {active && status && (
          <div style={{ marginBottom: 16 }}>
            {status.disruptions.map((d, i) => (
              <div key={i} style={{ fontSize: 12.5, color: "var(--red-bright)", marginTop: 4 }}>
                ! {d}
              </div>
            ))}
          </div>
        )}

        {result && !active && (
          <div style={{ marginBottom: 14 }}>
            {result.map((d, i) => (
              <div key={i} style={{ fontSize: 12.5, color: "var(--red-bright)" }}>! {d}</div>
            ))}
          </div>
        )}

        {error && (
          <div
            style={{
              fontSize: 12.5,
              color: "var(--red-bright)",
              background: "var(--red-dim)",
              padding: "10px 12px",
              borderRadius: 8,
              marginBottom: 14,
              lineHeight: 1.55,
            }}
          >
            {error}
          </div>
        )}

        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {!active ? (
            <button
              className="btn btn-primary"
              onClick={onSimulate}
              disabled={busy || running || !status?.has_schedule}
            >
              Simulate production crisis
            </button>
          ) : (
            <>
              <button className="btn btn-primary" onClick={onRecover} disabled={busy || running}>
                {running ? "Agents recovering…" : "Run agent recovery"}
              </button>
              <button className="btn" onClick={onReset} disabled={busy || running}>
                Clear disruption
              </button>
            </>
          )}
        </div>
      </div>

      <div className="panel">
        <p className="panel-title">Demo reset</p>
        <p style={{ margin: "0 0 14px", fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6 }}>
          Restores Project Aurora exactly as seeded and clears every schedule, budget, decision and
          run a previous demo produced, so the next run behaves the same as the rehearsal.
        </p>
        <button className="btn" onClick={onResetDemo} disabled={busy || running}>
          Reset demo to initial state
        </button>
      </div>

      {active && (
        <div className="panel">
          <p className="panel-title">What happens next</p>
          <ol style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.85 }}>
            <li>Scheduling re-plans around the new constraints and validates the result</li>
            <li>Continuity checks whether moving scenes creates contradictions</li>
            <li>Finance re-costs the revised schedule</li>
            <li>The Studio Director compares recovery options and proposes one</li>
            <li>You approve or reject it on the Decisions page</li>
          </ol>
        </div>
      )}
    </div>
  );
}
