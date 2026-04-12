/**
 * Enhanced Error Message Component
 * 
 * Displays terraform errors with context, tips, and better formatting
 */

import { parseTerraformError, getErrorBadgeColor, getErrorBadgeLabel } from '@/utils/errorParser';

interface ErrorMessageProps {
    error: string;
    operation?: 'init' | 'plan' | 'apply' | 'destroy';
    className?: string;
}

export function ErrorMessage({ error, operation, className = '' }: ErrorMessageProps) {
    const parsed = parseTerraformError(error, operation);
    const badgeColor = getErrorBadgeColor(parsed.type);
    const badgeLabel = getErrorBadgeLabel(parsed.type);

    return (
        <div className={`rounded-2xl border border-red-500/70 bg-red-500/10 p-5 space-y-4 ${className}`}>
            {/* Error Badge */}
            <div className="flex items-start gap-3">
                <div className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${badgeColor}`}>
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                    {badgeLabel}
                </div>
            </div>

            {/* Error Message */}
            <div className="space-y-2">
                <h3 className="text-sm font-semibold text-red-200">
                    {parsed.message}
                </h3>
                <p className="text-xs text-red-300/80">
                    {parsed.context}
                </p>
            </div>

            {/* Tip */}
            {parsed.tip && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3">
                    <div className="flex items-start gap-2">
                        <svg className="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                        </svg>
                        <div>
                            <p className="text-xs font-medium text-amber-200 mb-1">Tip</p>
                            <p className="text-xs text-amber-300/90">{parsed.tip}</p>
                        </div>
                    </div>
                </div>
            )}

            {/* Raw Error (Collapsible) */}
            <details className="group">
                <summary className="cursor-pointer text-xs text-red-300/60 hover:text-red-300 flex items-center gap-2">
                    <svg className="w-3 h-3 transition-transform group-open:rotate-90" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                    </svg>
                    View full error output
                </summary>
                <pre className="mt-3 text-xs text-red-200/80 whitespace-pre-wrap break-words bg-red-950/30 rounded-lg p-3 border border-red-500/20">
                    {error}
                </pre>
            </details>
        </div>
    );
}
