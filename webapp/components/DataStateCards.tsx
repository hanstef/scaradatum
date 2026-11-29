import { AlertTriangle, Loader2, RotateCcw, Terminal } from "lucide-react";

export function LoadingCard({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <main className="loading-card">
      <Loader2 className="h-5 w-5 animate-spin text-sky-400" />
      <div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
    </main>
  );
}

export function ErrorCard({
  title,
  message,
  onRetry,
  commands,
  hint,
}: {
  title: string;
  message: string;
  onRetry: () => void;
  commands: string[];
  hint?: string;
}) {
  return (
    <main className="error-card">
      <div className="error-icon">
        <AlertTriangle className="h-5 w-5" />
      </div>
      <div>
        <h2>{title}</h2>
        <p>{message}</p>
        <button type="button" className="error-retry" onClick={onRetry}>
          <RotateCcw className="h-3.5 w-3.5" />
          Retry
        </button>
        {commands.map((command) => (
          <div key={command} className="command-box">
            <Terminal className="h-4 w-4" />
            <code>{command}</code>
          </div>
        ))}
        {hint ? <p className="error-hint">{hint}</p> : null}
      </div>
    </main>
  );
}
