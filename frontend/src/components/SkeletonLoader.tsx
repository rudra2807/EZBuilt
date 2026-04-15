/**
 * Skeleton Loader Component
 * 
 * Displays animated skeleton placeholders while content is loading.
 * Improves perceived performance by showing structure before data arrives.
 */

interface SkeletonLoaderProps {
    variant?: 'text' | 'card' | 'terminal' | 'code';
    lines?: number;
    className?: string;
}

const textWidths = ['96%', '82%', '74%', '88%', '79%', '91%'];
const terminalWidths = ['78%', '64%', '86%', '59%', '72%', '68%', '90%', '55%'];
const codeWidths = ['92%', '74%', '58%', '81%', '67%', '88%', '52%', '76%', '61%', '84%'];

export function SkeletonLoader({
    variant = 'text',
    lines = 3,
    className = ''
}: SkeletonLoaderProps) {
    if (variant === 'text') {
        return (
            <div className={`space-y-3 ${className}`}>
                {Array.from({ length: lines }).map((_, i) => (
                    <div
                        key={i}
                        className="h-4 bg-slate-800/50 rounded animate-pulse"
                        style={{ width: textWidths[i % textWidths.length] }}
                    />
                ))}
            </div>
        );
    }

    if (variant === 'card') {
        return (
            <div className={`rounded-3xl border border-slate-800 bg-slate-900/80 p-5 space-y-4 ${className}`}>
                <div className="h-5 bg-slate-800/50 rounded animate-pulse w-1/3" />
                <div className="space-y-2">
                    <div className="h-4 bg-slate-800/50 rounded animate-pulse w-full" />
                    <div className="h-4 bg-slate-800/50 rounded animate-pulse w-5/6" />
                    <div className="h-4 bg-slate-800/50 rounded animate-pulse w-4/6" />
                </div>
            </div>
        );
    }

    if (variant === 'terminal') {
        return (
            <div className={`rounded-3xl border border-slate-800 bg-slate-900/90 p-6 space-y-3 ${className}`}>
                <div className="h-4 bg-slate-800/50 rounded animate-pulse w-1/4" />
                <div className="h-64 rounded-2xl border border-slate-800 bg-slate-950/80 p-4 space-y-2">
                    {Array.from({ length: 8 }).map((_, i) => (
                        <div
                            key={i}
                            className="h-3 bg-slate-800/30 rounded animate-pulse"
                            style={{ width: terminalWidths[i % terminalWidths.length] }}
                        />
                    ))}
                </div>
            </div>
        );
    }

    if (variant === 'code') {
        return (
            <div className={`h-60 rounded-2xl border border-slate-800 bg-slate-950/80 p-4 space-y-2 ${className}`}>
                {Array.from({ length: 10 }).map((_, i) => (
                    <div
                        key={i}
                        className="h-3 bg-slate-800/30 rounded animate-pulse"
                        style={{
                            width: codeWidths[i % codeWidths.length],
                            marginLeft: `${(i % 3) * 16}px`
                        }}
                    />
                ))}
            </div>
        );
    }

    return null;
}
