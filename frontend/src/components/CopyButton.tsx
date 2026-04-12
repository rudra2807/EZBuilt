/**
 * Copy Button Component
 * 
 * Reusable button for copying text to clipboard with visual feedback.
 * Handles clipboard API with fallback for older browsers.
 */

import { useState } from 'react';

interface CopyButtonProps {
    text: string;
    label?: string;
    className?: string;
    size?: 'sm' | 'md' | 'lg';
    variant?: 'default' | 'ghost' | 'outline';
}

export function CopyButton({
    text,
    label = 'Copy',
    className = '',
    size = 'sm',
    variant = 'default'
}: CopyButtonProps) {
    const [copied, setCopied] = useState(false);
    const [error, setError] = useState(false);

    const handleCopy = async () => {
        try {
            // Try modern Clipboard API first
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(text);
                setCopied(true);
                setError(false);
            } else {
                // Fallback for older browsers
                const textArea = document.createElement('textarea');
                textArea.value = text;
                textArea.style.position = 'fixed';
                textArea.style.left = '-999999px';
                document.body.appendChild(textArea);
                textArea.select();

                try {
                    document.execCommand('copy');
                    setCopied(true);
                    setError(false);
                } catch (err) {
                    setError(true);
                } finally {
                    document.body.removeChild(textArea);
                }
            }

            // Reset after 2 seconds
            setTimeout(() => {
                setCopied(false);
                setError(false);
            }, 2000);
        } catch (err) {
            console.error('Failed to copy:', err);
            setError(true);
            setTimeout(() => setError(false), 2000);
        }
    };

    const sizeClasses = {
        sm: 'px-3 py-1 text-[11px]',
        md: 'px-4 py-2 text-xs',
        lg: 'px-5 py-2.5 text-sm'
    };

    const variantClasses = {
        default: 'border border-slate-700 bg-slate-900 text-slate-200 hover:border-indigo-400',
        ghost: 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50',
        outline: 'border border-slate-600 bg-transparent text-slate-300 hover:border-indigo-400 hover:bg-slate-800/30'
    };

    return (
        <button
            type="button"
            onClick={handleCopy}
            disabled={copied || error}
            className={`
        inline-flex items-center gap-1.5 rounded-full font-medium
        transition-all duration-200
        disabled:opacity-70 disabled:cursor-not-allowed
        ${sizeClasses[size]}
        ${variantClasses[variant]}
        ${className}
      `}
            title={copied ? 'Copied!' : error ? 'Failed to copy' : 'Copy to clipboard'}
        >
            {copied ? (
                <>
                    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                    </svg>
                    <span>Copied!</span>
                </>
            ) : error ? (
                <>
                    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                    </svg>
                    <span>Failed</span>
                </>
            ) : (
                <>
                    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                    </svg>
                    <span>{label}</span>
                </>
            )}
        </button>
    );
}
