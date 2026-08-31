import { useEffect, useRef, useState } from "react";
import { clearScript, getScriptStatus, pasteScript, submitObjective, uploadScript } from "../../services/api";
import type { ScriptStatus } from "../../services/api";

const DEFAULT_OBJECTIVE = "Prepare this film for production.";

export default function NewAnalysisPage({
  running,
  onStarted,
  onProjectChanged,
}: {
  running: boolean;
  onStarted: () => void;
  /** Uploading or removing a screenplay changes which project is in
   *  focus, so the shell has to reload with it. Without this the header
   *  kept showing the removed film's name against the demo's data. */
  onProjectChanged: () => void;
}) {
  const [script, setScript] = useState<ScriptStatus | null>(null);
  const [objective, setObjective] = useState(DEFAULT_OBJECTIVE);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"upload" | "paste">("upload");
  const [pasted, setPasted] = useState("");
  const [chosenFile, setChosenFile] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const refresh = () => getScriptStatus().then(setScript).catch(() => setScript(null));
  useEffect(() => {
    refresh();
  }, []);

  const onPick = async (file: File | undefined) => {
    if (!file) return;
    setChosenFile(file.name);
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await uploadScript(file);
      setNotice(`Loaded ${result.filename} (${result.characters.toLocaleString()} characters).`);
      await refresh();
      onProjectChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      // Reset the input's value so re-picking the SAME file still fires
      // a change event; without this a retry after an error looks dead.
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const onPaste = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await pasteScript(pasted);
      setNotice(`Loaded ${result.characters.toLocaleString()} characters.`);
      setPasted("");
      await refresh();
      onProjectChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const onRemoveScript = async () => {
    setBusy(true);
    setError(null);
    try {
      await clearScript();
      setChosenFile(null);
      setNotice("Screenplay removed. Back to the bundled Project Aurora demo.");
      await refresh();
      onProjectChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const onStart = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await submitObjective(objective.trim() || DEFAULT_OBJECTIVE);
      if (!result.accepted) {
        setError(result.reason || "Could not start the analysis.");
        return;
      }
      onStarted();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  // Wider than it was, but still bounded: this page is a form, and a
  // single-column text input running the full 1700px of a desktop panel
  // is harder to use, not easier.
  return (
    <div className="grid" style={{ gap: 16, maxWidth: 1100 }}>
      <div className="panel">
        <p className="panel-title">1 · Screenplay</p>

        {script?.has_screenplay ? (
          <div>
            {/* The loaded file needs a visible, obvious way to remove it.
                Previously the only route back was a button labelled "Use
                the demo screenplay instead", which does clear the file but
                does not read as "remove what I just added". */}
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                flexWrap: "wrap",
                padding: "10px 12px",
                background: "var(--panel-raised)",
                border: "1px solid var(--border)",
                borderRadius: 8,
              }}
            >
              <span className="pill online">
                <span className="dot" />
                Loaded
              </span>
              {script.source_name && (
                <span className="mono" style={{ fontSize: 12 }}>{script.source_name}</span>
              )}
              <span className="mono" style={{ fontSize: 11, color: "var(--text-dim)" }}>
                {script.characters.toLocaleString()} characters
              </span>
              <button
                className="btn"
                style={{ marginLeft: "auto", padding: "4px 12px", fontSize: 11.5 }}
                onClick={onRemoveScript}
                disabled={busy}
                title="Remove this screenplay and go back to the demo film"
              >
                {busy ? "Removing…" : "Remove"}
              </button>
            </div>
            <pre
              style={{
                marginTop: 12,
                padding: 12,
                background: "var(--panel-raised)",
                borderRadius: 8,
                fontSize: 11,
                color: "var(--text-muted)",
                maxHeight: 150,
                overflow: "auto",
                whiteSpace: "pre-wrap",
              }}
            >
              {script.preview}
            </pre>
          </div>
        ) : (
          <div>
            <p style={{ margin: "0 0 14px", fontSize: 13, color: "var(--text-muted)", lineHeight: 1.6 }}>
              Upload your screenplay as a <strong>PDF</strong>, <strong>.txt</strong> or{" "}
              <strong>.fountain</strong> file, paste it directly, or run the analysis against the
              bundled Project Aurora demo.
            </p>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt,.fountain,.md"
              onChange={(e) => onPick(e.target.files?.[0])}
              disabled={busy}
              // Hidden: the native control cannot be styled to match the
              // rest of the interface, so a real button drives it instead.
              style={{ display: "none" }}
            />

            <div style={{ display: "flex", gap: 8, marginBottom: 14, flexWrap: "wrap" }}>
              <button
                className={`btn${mode === "upload" ? " btn-primary" : ""}`}
                style={{ padding: "6px 14px", fontSize: 12.5 }}
                onClick={() => {
                  setMode("upload");
                  setError(null);
                  fileRef.current?.click();
                }}
                disabled={busy}
              >
                {busy && mode === "upload" ? "Reading file..." : "Upload a file"}
              </button>
              <button
                className={`btn${mode === "paste" ? " btn-primary" : ""}`}
                style={{ padding: "6px 14px", fontSize: 12.5 }}
                onClick={() => {
                  setMode("paste");
                  setError(null);
                }}
                disabled={busy}
              >
                Paste text
              </button>
            </div>

            {mode === "upload" ? (
              <>
                {chosenFile && (
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                      padding: "8px 12px",
                      background: "var(--panel-raised)",
                      border: "1px solid var(--border)",
                      borderRadius: 8,
                      marginBottom: 10,
                    }}
                  >
                    <span style={{ color: "var(--amber-bright)", fontSize: 13 }}>&#9679;</span>
                    <span className="mono" style={{ fontSize: 12 }}>{chosenFile}</span>
                    <button
                      className="btn"
                      style={{ marginLeft: "auto", padding: "3px 10px", fontSize: 11 }}
                      onClick={() => {
                        setChosenFile(null);
                        setError(null);
                        fileRef.current?.click();
                      }}
                      disabled={busy}
                    >
                      Choose another
                    </button>
                    <button
                      className="btn"
                      style={{ padding: "3px 10px", fontSize: 11 }}
                      onClick={() => {
                        setChosenFile(null);
                        setError(null);
                      }}
                      disabled={busy}
                      title="Clear the selected file"
                    >
                      Clear
                    </button>
                  </div>
                )}
                <p style={{ margin: 0, fontSize: 11.5, color: "var(--text-dim)", lineHeight: 1.55 }}>
                  Text-based PDFs only. Scanned or image-only PDFs cannot be read and will be
                  rejected rather than analysed as an empty script.
                </p>
              </>
            ) : (
              <>
                <textarea
                  value={pasted}
                  onChange={(e) => setPasted(e.target.value)}
                  disabled={busy}
                  placeholder={
                    "INT. RADIO STATION - NIGHT\n\nVERA hunches over a console...\n\nPaste your screenplay here."
                  }
                  spellCheck={false}
                  style={{
                    width: "100%",
                    minHeight: 220,
                    padding: 12,
                    borderRadius: 8,
                    border: "1px solid var(--border)",
                    background: "var(--panel-raised)",
                    color: "var(--text)",
                    fontFamily: "var(--font-mono)",
                    fontSize: 12,
                    lineHeight: 1.6,
                    resize: "vertical",
                  }}
                />
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 12,
                    marginTop: 10,
                    flexWrap: "wrap",
                  }}
                >
                  <button
                    className="btn"
                    onClick={onPaste}
                    disabled={busy || pasted.trim().length < 400}
                  >
                    Load pasted screenplay
                  </button>
                  <span className="mono" style={{ fontSize: 11, color: "var(--text-dim)" }}>
                    {pasted.trim().length.toLocaleString()} / 400 characters minimum
                  </span>
                </div>
              </>
            )}
          </div>
        )}

        {notice && (
          <div style={{ marginTop: 12, fontSize: 12.5, color: "var(--teal)" }}>{notice}</div>
        )}
        {error && (
          <div
            style={{
              marginTop: 12,
              fontSize: 12.5,
              color: "var(--red-bright)",
              background: "var(--red-dim)",
              padding: "9px 12px",
              borderRadius: 8,
              lineHeight: 1.5,
            }}
          >
            {error}
          </div>
        )}
      </div>

      <div className="panel">
        <p className="panel-title">2 · Objective</p>
        <p style={{ margin: "0 0 10px", fontSize: 13, color: "var(--text-muted)", lineHeight: 1.6 }}>
          Tell the Studio Director what you want. It will decide which specialists to involve.
        </p>
        <input
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          disabled={busy || running}
          style={{
            width: "100%",
            padding: "10px 12px",
            borderRadius: 8,
            border: "1px solid var(--border)",
            background: "var(--panel-raised)",
            color: "var(--text)",
            fontFamily: "var(--font-body)",
            fontSize: 13,
          }}
        />
      </div>

      <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
        <button className="btn btn-primary" onClick={onStart} disabled={busy || running}>
          {running ? "Analysis running…" : "Start analysis"}
        </button>
        {running && (
          <span style={{ fontSize: 12.5, color: "var(--text-dim)" }}>
            Watch progress on Overview, or cancel from the header.
          </span>
        )}
      </div>
    </div>
  );
}
