/**
 * Terminal Empty State
 * Specialized empty state for terminal output
 */
export function TerminalEmptyState({
    message = "No output yet",
    hint = "Start a preview or deployment to see terraform output here",
    className = ''
}: {
    message?: string;
    hint?: string;
    className?: string;
}) {
    return (
        <div className={`flex flex-col items-center justify-center h-64 text-center p-8 ${className}`}>
            <div className="text-4xl mb-3 opacity-40">
                💻
            </div>
            <p className="text-sm font-medium text-slate-300 mb-1">
                {message}
            </p>
            <p className="text-xs text-slate-500">
                {hint}
            </p>
        </div>
    );
}

/**
 * Connection Empty State
 * Specialized empty state for AWS connections
 */
export function ConnectionEmptyState({
    onConnect
}: {
    onConnect: () => void;
}) {
    return (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-4">
            <div className="flex items-start gap-3">
                <div className="text-2xl">⚠️</div>
                <div className="flex-1">
                    <p className="text-sm font-medium text-amber-200 mb-1">
                        No AWS connections found
                    </p>
                    <p className="text-xs text-amber-300/80 mb-3">
                        Connect your AWS account to preview and deploy infrastructure changes
                    </p>
                    <button
                        onClick={onConnect}
                        className="text-xs text-amber-400 hover:text-amber-300 underline font-medium"
                    >
                        Connect AWS Account →
                    </button>
                </div>
            </div>
        </div>
    );
}
