/**
 * TerminalOutput component - displays streaming terraform plan output
 * with syntax highlighting and auto-scroll
 */

import React, { useEffect, useRef } from 'react';
import { CopyButton } from './CopyButton';
import { exportTerminalOutput } from '@/utils/export';

export interface TerminalLine {
    text: string;
    type: 'create' | 'update' | 'destroy' | 'info' | 'error' | 'default';
}

interface TerminalOutputProps {
    lines: TerminalLine[];
    isStreaming: boolean;
    className?: string;
    showCopyButton?: boolean;
}

export const TerminalOutput: React.FC<TerminalOutputProps> = ({
    lines,
    isStreaming,
    className = '',
    showCopyButton = true,
}) => {
    const bottomRef = useRef<HTMLDivElement>(null);
    const containerRef = useRef<HTMLDivElement>(null);

    // Auto-scroll to bottom when new lines arrive - scroll within container, not page
    useEffect(() => {
        if (isStreaming && bottomRef.current && containerRef.current) {
            // Scroll the terminal content div, not the whole page
            const contentDiv = containerRef.current.querySelector('.terminal-content');
            if (contentDiv) {
                contentDiv.scrollTop = contentDiv.scrollHeight;
            }
        }
    }, [lines, isStreaming]);

    const getLineColor = (type: TerminalLine['type']): string => {
        switch (type) {
            case 'create':
                return 'text-emerald-400';
            case 'update':
                return 'text-amber-400';
            case 'destroy':
                return 'text-red-400';
            case 'error':
                return 'text-red-300';
            case 'info':
                return 'text-indigo-300';
            default:
                return 'text-slate-300';
        }
    };

    // Get all terminal text for copying
    const getTerminalText = (): string => {
        return lines.map(line => line.text).join('\n');
    };

    return (
        <div
            ref={containerRef}
            className={`relative bg-slate-950 rounded-2xl border border-slate-800 ${className}`}
            style={{ width: '100%', maxWidth: '100%', overflow: 'hidden' }}
        >
            {/* Terminal header */}
            <div className="flex items-center justify-between px-4 py-2 border-b border-slate-800 bg-slate-900/50 flex-shrink-0">
                <div className="flex items-center gap-2">
                    <div className="flex gap-1.5">
                        <div className="w-3 h-3 rounded-full bg-red-500/80" />
                        <div className="w-3 h-3 rounded-full bg-amber-500/80" />
                        <div className="w-3 h-3 rounded-full bg-emerald-500/80" />
                    </div>
                    <span className="text-xs text-slate-400 ml-2">Terminal</span>
                </div>
                <div className="flex items-center gap-3">
                    {isStreaming && (
                        <div className="flex items-center gap-2">
                            <span className="relative flex h-2 w-2">
                                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                                <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                            </span>
                            <span className="text-xs text-emerald-400">Streaming...</span>
                        </div>
                    )}
                    {showCopyButton && lines.length > 0 && (
                        <>
                            <CopyButton
                                text={getTerminalText()}
                                label="Copy"
                                size="sm"
                                variant="ghost"
                            />
                            <button
                                onClick={() => exportTerminalOutput(lines)}
                                className="text-xs text-slate-400 hover:text-slate-200 px-2 py-1 flex items-center gap-1"
                                title="Export output"
                            >
                                <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                                </svg>
                            </button>
                        </>
                    )}
                </div>
            </div>

            {/* Terminal content - fixed height with internal scrolling */}
            <div
                className="terminal-content h-96 overflow-y-auto overflow-x-hidden p-4 font-mono text-xs leading-relaxed"
                style={{ width: '100%', maxWidth: '100%' }}
            >
                {lines.length === 0 ? (
                    <div className="flex items-center justify-center h-full text-slate-500">
                        <div className="text-center">
                            <svg
                                className="w-12 h-12 mx-auto mb-3 opacity-50"
                                fill="none"
                                stroke="currentColor"
                                viewBox="0 0 24 24"
                            >
                                <path
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                    strokeWidth={2}
                                    d="M8 9l3 3-3 3m5 0h3M5 20h14a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"
                                />
                            </svg>
                            <p className="text-sm">Waiting for output...</p>
                        </div>
                    </div>
                ) : (
                    <div style={{ width: '100%', maxWidth: '100%', overflow: 'hidden' }}>
                        {lines.map((line, index) => (
                            <div
                                key={index}
                                className={getLineColor(line.type)}
                                style={{
                                    wordBreak: 'break-all',
                                    overflowWrap: 'anywhere',
                                    whiteSpace: 'pre-wrap',
                                    maxWidth: '100%',
                                    width: '100%'
                                }}
                            >
                                {line.text}
                            </div>
                        ))}
                        <div ref={bottomRef} />
                        {isStreaming && (
                            <span className="inline-block w-2 h-4 bg-emerald-400 animate-pulse ml-1" />
                        )}
                    </div>
                )}
            </div>
        </div>
    );
};
