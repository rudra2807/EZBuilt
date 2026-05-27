"use client";

import { useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { useAuth } from "../context/AuthContext";
import { TerminalOutput, TerminalLine } from "@/components/TerminalOutput";
import { useEventSource, SSEEvent } from "@/hooks/useEventSource";
import { SkeletonLoader } from "@/components/SkeletonLoader";
import { ConnectionEmptyState } from "@/components/EmptyState";
import { CopyButton } from "@/components/CopyButton";
import { ErrorMessage } from "@/components/ErrorMessage";
import { useCommonShortcuts } from "@/hooks/useKeyboardShortcut";
import { exportTerraformPlan } from "@/utils/export";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

type TerraformPlan = {
    user_id: string;
    terraformId: string;
    requirements: string;
    terraformCode: string;
    terraform_files?: Record<string, string>;
    s3_prefix?: string;
    validation?: {
        valid: boolean;
        errors?: string;
    } | null;
    status: string;
    created_at: string;
};

interface PlanSummary {
    add: number;
    change: number;
    destroy: number;
}

export default function PreviewPage() {
    const searchParams = useSearchParams();
    const router = useRouter();
    const { user } = useAuth();

    const terraformId = searchParams.get("terraformId");

    // Plan data
    const [plan, setPlan] = useState<TerraformPlan | null>(null);
    const [planLoading, setPlanLoading] = useState(true);
    const [planError, setPlanError] = useState<string | null>(null);

    // AWS connections
    const [awsConnections, setAwsConnections] = useState<any[]>([]);
    const [selectedConnectionId, setSelectedConnectionId] = useState<string>("");

    // Terminal streaming
    const [terminalLines, setTerminalLines] = useState<TerminalLine[]>([]);
    const [isStreaming, setIsStreaming] = useState(false);
    const [planSummary, setPlanSummary] = useState<PlanSummary | null>(null);
    const [planComplete, setPlanComplete] = useState(false);
    const [planSuccess, setPlanSuccess] = useState(false);
    const [shouldStartStream, setShouldStartStream] = useState(false);

    // File viewer
    const [selectedFile, setSelectedFile] = useState<string>("main.tf");
    const [isEditingCode, setIsEditingCode] = useState(false);
    const [editedCode, setEditedCode] = useState("");

    // Build SSE URL - only when we're ready to stream
    const sseUrl = shouldStartStream && selectedConnectionId && terraformId && user
        ? `${API_BASE_URL}/api/terraform-plan-stream?terraform_plan_id=${terraformId}&aws_connection_id=${selectedConnectionId}&user_id=${user.sub}`
        : null;

    // Handle SSE events
    const handleSSEEvent = (event: SSEEvent) => {
        switch (event.type) {
            case 'status':
                setTerminalLines(prev => [...prev, { text: `⚡ ${event.message}`, type: 'info' }]);
                break;
            case 'init_start':
                setTerminalLines(prev => [...prev, { text: '\n$ terraform init', type: 'info' }]);
                break;
            case 'plan_start':
                setTerminalLines(prev => [...prev, { text: '\n$ terraform plan -no-color -input=false', type: 'info' }]);
                break;
            case 'output':
                setTerminalLines(prev => [...prev, { text: event.line, type: event.line_type }]);
                break;
            case 'summary':
                setPlanSummary({ add: event.add, change: event.change, destroy: event.destroy });
                break;
            case 'complete':
                setPlanComplete(true);
                setPlanSuccess(event.success);
                setIsStreaming(false);
                break;
            case 'error':
                setTerminalLines(prev => [...prev, { text: `\n❌ Error: ${event.message}`, type: 'error' }]);
                setIsStreaming(false);
                setPlanComplete(true);
                setPlanSuccess(false);
                break;
        }
    };

    // Connect to SSE
    const { isReconnecting } = useEventSource(sseUrl, {
        onEvent: handleSSEEvent,
        onError: (err) => {
            setTerminalLines(prev => [...prev, { text: `\n❌ Connection error: ${err.message}`, type: 'error' }]);
            setIsStreaming(false);
            setPlanComplete(true);
            setPlanSuccess(false);
        },
        onComplete: () => {
            setIsStreaming(false);
        },
        autoConnect: true,
    });

    // Load terraform plan
    useEffect(() => {
        if (!terraformId || !user) return;

        (async () => {
            setPlanLoading(true);
            setPlanError(null);

            try {
                const url = new URL(`${API_BASE_URL}/api/terraform/${encodeURIComponent(terraformId)}`);
                url.searchParams.set("user_id", user.sub);

                const res = await fetch(url.toString());
                if (!res.ok) {
                    throw new Error("Failed to load Terraform plan");
                }

                const data = await res.json();
                const loadedPlan: TerraformPlan = {
                    user_id: data.user_id,
                    terraformId: data.terraformId,
                    requirements: data.requirements,
                    terraformCode: data.terraformCode || "",
                    terraform_files: data.terraform_files,
                    s3_prefix: data.s3_prefix,
                    validation: data.validation ?? null,
                    status: data.status,
                    created_at: data.created_at,
                };

                setPlan(loadedPlan);
                setEditedCode(loadedPlan.terraformCode);

                // Set default file if terraform_files exist
                if (loadedPlan.terraform_files) {
                    const files = Object.keys(loadedPlan.terraform_files);
                    if (files.length > 0) {
                        setSelectedFile(files[0]);
                    }
                }
            } catch (err: any) {
                setPlanError(err.message || "Failed to load plan");
            } finally {
                setPlanLoading(false);
            }
        })();
    }, [terraformId, user]);

    // Load AWS connections
    useEffect(() => {
        if (!user) return;

        let cancelled = false;

        (async () => {
            try {
                const response = await fetch(
                    `${API_BASE_URL}/api/user/${encodeURIComponent(user.sub)}/aws-connections`
                );

                if (!cancelled) {
                    if (response.ok) {
                        const data = await response.json();
                        // API returns {connections: [...]}
                        const allConnections = Array.isArray(data) ? data : (data.connections || []);
                        const connected = allConnections.filter((conn: any) => conn.status === "connected");
                        setAwsConnections(connected);

                        // Auto-select first connection
                        if (connected.length > 0) {
                            setSelectedConnectionId(connected[0].id);
                        } else {
                            // No connected accounts
                            setTerminalLines([{
                                text: "⚠️  No connected AWS accounts found. Please connect an AWS account first.",
                                type: 'error'
                            }]);
                        }
                    } else {
                        const errorData = await response.json().catch(() => null);
                        const errorMessage = errorData?.detail || errorData?.message || "Failed to load AWS connections";
                        setTerminalLines([{ text: `❌ ${errorMessage}`, type: 'error' }]);
                    }
                }
            } catch (err: any) {
                if (!cancelled) {
                    const errorMessage = err.message || "Failed to load AWS connections";
                    setTerminalLines([{ text: `❌ ${errorMessage}`, type: 'error' }]);
                }
            }
        })();

        return () => {
            cancelled = true;
        };
    }, [user]);

    // Auto-start streaming when connection is selected
    useEffect(() => {
        if (selectedConnectionId && !isStreaming && !planComplete) {
            setIsStreaming(true);
            setShouldStartStream(true);
            setTerminalLines([{ text: "🚀 Starting terraform plan preview...\n", type: 'info' }]);
        }
    }, [selectedConnectionId]);

    const handleDeploy = () => {
        if (!terraformId || !selectedConnectionId) return;
        router.push(`/deploy?terraformId=${terraformId}&awsConnectionId=${selectedConnectionId}`);
    };

    const getCurrentFileContent = (): string => {
        if (plan?.terraform_files && plan.terraform_files[selectedFile]) {
            return plan.terraform_files[selectedFile];
        }
        return plan?.terraformCode || "";
    };

    const fileList = plan?.terraform_files ? Object.keys(plan.terraform_files) : ["main.tf"];

    // Keyboard shortcuts
    useCommonShortcuts({
        onEnter: () => {
            // Ctrl/Cmd + Enter: Start preview or deploy
            if (!isStreaming && selectedConnectionId && !planComplete) {
                setShouldStartStream(true);
            } else if (planComplete && planSuccess) {
                handleDeploy();
            }
        },
        onEscape: () => {
            // Escape: Cancel editing
            if (isEditingCode) {
                setIsEditingCode(false);
            }
        }
    });

    return (
        <div className="min-h-screen bg-slate-950 text-slate-50">
            {/* Header */}
            <header className="border-b border-slate-800">
                <div className="max-w-[1800px] mx-auto flex items-center justify-between px-6 py-4">
                    <div className="flex items-center gap-3">
                        <div className="h-9 w-9 rounded-2xl bg-gradient-to-br from-indigo-400 to-fuchsia-500 flex items-center justify-center shadow-lg">
                            <span className="text-xl">🔍</span>
                        </div>
                        <div>
                            <h1 className="text-xl font-semibold tracking-tight">
                                Infrastructure Preview
                            </h1>
                            <p className="text-xs text-slate-400">
                                Review what will be created before deploying
                            </p>
                        </div>
                    </div>

                    {planSummary && (
                        <div className="hidden md:flex items-center gap-4 text-xs">
                            <div className="flex items-center gap-3 rounded-full border border-slate-700 bg-slate-900 px-4 py-2">
                                {planSummary.add > 0 && (
                                    <span className="text-emerald-400">
                                        +{planSummary.add} create
                                    </span>
                                )}
                                {planSummary.change > 0 && (
                                    <span className="text-amber-400">
                                        ~{planSummary.change} change
                                    </span>
                                )}
                                {planSummary.destroy > 0 && (
                                    <span className="text-red-400">
                                        -{planSummary.destroy} destroy
                                    </span>
                                )}
                                {planSummary.add === 0 && planSummary.change === 0 && planSummary.destroy === 0 && (
                                    <span className="text-slate-400">No changes</span>
                                )}
                            </div>
                        </div>
                    )}
                </div>
            </header>

            {/* Main Content */}
            <main className="max-w-[1800px] mx-auto px-6 py-8">
                {planLoading && (
                    <div className="grid lg:grid-cols-[400px_1fr] gap-6">
                        <aside className="space-y-6">
                            <SkeletonLoader variant="card" />
                            <SkeletonLoader variant="card" />
                        </aside>
                        <div className="space-y-6">
                            <SkeletonLoader variant="terminal" />
                        </div>
                    </div>
                )}

                {planError && (
                    <ErrorMessage
                        error={planError}
                        operation="plan"
                    />
                )}

                {plan && (
                    <div className="grid lg:grid-cols-[400px_1fr] gap-6">
                        {/* Left Sidebar */}
                        <aside className="space-y-6">
                            {/* Summary Card */}
                            <div className="rounded-3xl border border-slate-800 bg-slate-900/80 p-5 space-y-4">
                                <h2 className="text-sm font-semibold text-slate-200">Plan Summary</h2>

                                {planSummary ? (
                                    <div className="space-y-3">
                                        <div className="flex items-center justify-between text-sm">
                                            <span className="text-slate-400">Resources to create</span>
                                            <span className="font-mono text-emerald-400">+{planSummary.add}</span>
                                        </div>
                                        <div className="flex items-center justify-between text-sm">
                                            <span className="text-slate-400">Resources to change</span>
                                            <span className="font-mono text-amber-400">~{planSummary.change}</span>
                                        </div>
                                        <div className="flex items-center justify-between text-sm">
                                            <span className="text-slate-400">Resources to destroy</span>
                                            <span className="font-mono text-red-400">-{planSummary.destroy}</span>
                                        </div>
                                    </div>
                                ) : (
                                    <div className="text-sm text-slate-500">
                                        {isStreaming ? "Calculating..." : "No summary available"}
                                    </div>
                                )}
                            </div>

                            {/* Validation Warning */}
                            {plan.validation && !plan.validation.valid && (
                                <div className="rounded-2xl border border-amber-500/60 bg-amber-500/10 px-4 py-3 text-xs text-amber-100">
                                    <p className="font-medium mb-1">Terraform validate reported errors.</p>
                                    <pre className="whitespace-pre-wrap break-words text-[11px]">
                                        {plan.validation.errors || "Validator returned no error message."}
                                    </pre>
                                </div>
                            )}

                            {/* AWS Connection */}
                            <div className="rounded-3xl border border-slate-800 bg-slate-900/80 p-5 space-y-3">
                                <h2 className="text-sm font-semibold text-slate-200">AWS Connection</h2>

                                {awsConnections.length > 0 ? (
                                    <select
                                        value={selectedConnectionId}
                                        onChange={(e) => setSelectedConnectionId(e.target.value)}
                                        disabled={isStreaming}
                                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 disabled:opacity-50"
                                    >
                                        {awsConnections.map((conn) => (
                                            <option key={conn.id} value={conn.id}>
                                                {conn.aws_account_id || conn.id}
                                            </option>
                                        ))}
                                    </select>
                                ) : (
                                    <ConnectionEmptyState
                                        onConnect={() => router.push('/connect-aws')}
                                    />
                                )}
                            </div>

                            {/* Actions */}
                            <div className="space-y-3">
                                <button
                                    onClick={handleDeploy}
                                    disabled={!planSuccess || !planComplete}
                                    className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-500 px-5 py-3 text-sm font-semibold text-slate-950 shadow-lg hover:bg-emerald-400 disabled:opacity-50 disabled:cursor-not-allowed"
                                >
                                    <span>Deploy to AWS</span>
                                    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                                    </svg>
                                </button>

                                <button
                                    onClick={() => router.push(`/generate?terraformId=${terraformId}`)}
                                    className="w-full inline-flex items-center justify-center rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-sm font-medium text-slate-200 hover:border-indigo-400"
                                >
                                    Back to requirements
                                </button>
                            </div>
                        </aside>

                        {/* Right Content */}
                        <div className="space-y-6">
                            {/* Terminal Output */}
                            <TerminalOutput
                                lines={terminalLines}
                                isStreaming={isStreaming}
                            />

                            {/* Code Viewer */}
                            <div className="rounded-3xl border border-slate-800 bg-slate-900/80 overflow-hidden">
                                <div className="flex items-center justify-between px-5 py-3 border-b border-slate-800">
                                    <div className="flex items-center gap-3">
                                        <span className="text-sm font-semibold text-slate-200">Terraform Code</span>
                                        <select
                                            value={selectedFile}
                                            onChange={(e) => setSelectedFile(e.target.value)}
                                            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200"
                                        >
                                            {fileList.map((file) => (
                                                <option key={file} value={file}>
                                                    {file}
                                                </option>
                                            ))}
                                        </select>
                                    </div>

                                    <div className="flex items-center gap-2">
                                        <CopyButton
                                            text={getCurrentFileContent()}
                                            label="Copy"
                                            size="sm"
                                        />
                                        <button
                                            onClick={() => exportTerraformPlan(getCurrentFileContent(), selectedFile)}
                                            className="text-xs text-slate-400 hover:text-slate-200 px-2 py-1 flex items-center gap-1"
                                            title="Export file"
                                        >
                                            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                                            </svg>
                                        </button>
                                        <button
                                            onClick={() => setIsEditingCode(!isEditingCode)}
                                            className="text-xs text-indigo-400 hover:text-indigo-300 px-3 py-1"
                                        >
                                            {isEditingCode ? "Cancel" : "Edit"}
                                        </button>
                                    </div>
                                </div>

                                <div className="p-5">
                                    {isEditingCode ? (
                                        <textarea
                                            value={editedCode}
                                            onChange={(e) => setEditedCode(e.target.value)}
                                            className="w-full h-96 rounded-xl bg-slate-950 border border-slate-700 px-4 py-3 font-mono text-xs text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                                        />
                                    ) : (
                                        <pre className="h-96 overflow-auto rounded-xl bg-slate-950 px-4 py-3 font-mono text-xs text-slate-100 whitespace-pre-wrap">
                                            {getCurrentFileContent()}
                                        </pre>
                                    )}
                                </div>
                            </div>
                        </div>
                    </div>
                )}
            </main>
        </div>
    );
}
