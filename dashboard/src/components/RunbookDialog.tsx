import { AlertTriangle } from 'lucide-react';
import type { Runbook } from '../data/types';

export function RunbookDialog({ runbook, onClose }: { runbook: Runbook; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="relative max-h-[80vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--color-border)] p-4">
          <div>
            <h2 className="text-sm font-bold">{runbook.title}</h2>
            <p className="text-xs text-[var(--color-text-secondary)]">{runbook.description}</p>
          </div>
          <button onClick={onClose} className="rounded-md px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]">Close</button>
        </div>
        <div className="space-y-4 p-4 text-xs">
          <section>
            <h3 className="mb-2 font-semibold text-[var(--color-text-muted)] uppercase text-[10px]">Symptoms</h3>
            <ul className="space-y-1">{runbook.symptoms.map((item, index) => <li key={index} className="flex items-start gap-2"><span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--color-warning)]" />{item}</li>)}</ul>
          </section>
          <section>
            <h3 className="mb-2 font-semibold text-[var(--color-text-muted)] uppercase text-[10px]">Required checks</h3>
            <ul className="space-y-1">{runbook.required_checks.map(check => <li key={check} className="font-mono text-[10px] rounded bg-[var(--color-bg)] px-2 py-1">{check}</li>)}</ul>
          </section>
          <section>
            <h3 className="mb-2 font-semibold text-[var(--color-text-muted)] uppercase text-[10px]">Diagnostic sequence</h3>
            <ol className="space-y-2">{runbook.steps.map((step, index) => <li key={index} className="rounded-md border border-[var(--color-border)] p-2">{step}</li>)}</ol>
          </section>
          <section>
            <h3 className="mb-2 font-semibold text-[var(--color-text-muted)] uppercase text-[10px]">Expected outputs</h3>
            <ul className="space-y-1">{runbook.expected_outputs.map((output, index) => <li key={index} className="flex items-start gap-2"><span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--color-info)]" />{output}</li>)}</ul>
          </section>
          <section>
            <h3 className="mb-2 font-semibold text-[var(--color-text-muted)] uppercase text-[10px]">Decision rules</h3>
            <ul className="space-y-1">{runbook.decision_rules.map((rule, index) => <li key={index} className="font-mono text-[10px] rounded bg-[var(--color-bg)] px-2 py-1">{rule}</li>)}</ul>
          </section>
          <section>
            <h3 className="mb-2 font-semibold text-[var(--color-text-muted)] uppercase text-[10px]">Remediation</h3>
            <p className="rounded-md border border-[var(--color-success)]/30 bg-[var(--color-success-bg)] p-3">{runbook.remediation}</p>
          </section>
          {runbook.warnings.length > 0 && (
            <section>
              <h3 className="mb-2 font-semibold text-[var(--color-warning)] uppercase text-[10px]">Warnings and prerequisites</h3>
              <ul className="space-y-1">{runbook.warnings.map((warning, index) => <li key={index} className="flex items-start gap-2 text-[var(--color-warning)]"><AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />{warning}</li>)}</ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
