"use client";

import { useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { TerminalOutput, TerminalLine } from "@/components/TerminalOutput";
import { useEventSource, SSEEvent } from "@/hooks/useEventSource";

// TerraformPlan type definition
type TerraformPlan = {
    user_id: string;
    terraformId: string;
    requirements: string;
    structured_requirements?: any;
    terraformCode: string;
    terraform_files?: Record<string, string>;
    s3_prefix?: string;
    validation?: {
        valid: boolean;
        errors?: string;
    } | null;
    status: string;
    created_at: string;
    updatedAt?: string;
    latest_deployment?: {
        id: string;
        status: string;
        output: string | null;
        error_message: string | null;
        created_at: string | null;
        completed_at: string | null;
    } | null;
};

async function loadTerraformPlanFromApi(
    terraformId: string,
    userId: string | null
): Promise<TerraformPlan | null> {
    const url = new URL(
        `${API_BASE_URL}/api/terraform/${encodeURIComponent(terraformId)}`
    );
    if (userId) url.searchParams.set("user_id", userId);
    const res = await fetch(url.toString());
    if (!res.ok) return null;
    const data = await res.json();

    // Map backend response to frontend type
    return {
        user_id: data.user_id,
        terraformId: data.terraformId,
        requirements: data.requirements,
        structured_requirements: data.structured_requirements,
        terraformCode: data.terraformCode || "",
        terraform_files: data.terraform_files,
        s3_prefix: data.s3_prefix,
        validation: data.validation ?? null,
        status: data.status,
        created_at: data.created_at,
        updatedAt: data.updatedAt,
        latest_deployment: data.latest_deployment ?? null,
    };
}
import { useAuth } from "../context/AuthContext";

function parsePlanSummary(output: string): string | null {
    const planMatch = output.match(/Plan: (\d+ to add, \d+ to change, \d+ to destroy\.)/);
    if (planMatch) return planMatch[1];
    if (output.includes("No changes. Your infrastructure matches the configuration."))
        return "No changes. Your infrastructure matches the configuration.";
    if (output.includes("No changes. Infrastructure is up-to-date."))
        return "No changes. Infrastructure is up-to-date.";
    return null;
}

const API_BASE_URL =
    process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

type Operation = "apply" | "destroy";

export default function DeployPage() {
    const searchParams = useSearchParams();
    const router = useRouter();

    const terraformId = searchParams.get("terraformId");

    const [plan, setPlan] = useState<TerraformPlan | null>(null);
    const [planLoading, setPlanLoading] = useState(true);
    const [planError, setPlanError] = useState<string | null>(null);

    const [deploymentId, setDeploymentId] = useState<string | null>(null);
    const [deploymentStatus, setDeploymentStatus] = useState<string | null>(null);
    const [deploymentError, setDeploymentError] = useState<string | null>(null);
    const [startingDeployment, setStartingDeployment] = useState(false);

    // SSE streaming state
    const [deploymentLines, setDeploymentLines] = useState<TerminalLine[]>([]);
    const [isStreaming, setIsStreaming] = useState(false);
    const [streamUrl, setStreamUrl] = useState<string | null>(null);

    const [operation, setOperation] = useState<Operation>("apply");

    const [isEditingCode, setIsEditingCode] = useState(false);
    const [editedCode, setEditedCode] = useState("");
    const [savingEdit, setSavingEdit] = useState(false);
    const [editError, setEditError] = useState<string | null>(null);
    const [editSuccess, setEditSuccess] = useState<string | null>(null);

    const [startingDestroy, setStartingDestroy] = useState(false);

    // AWS connection state
    const [awsConnections, setAwsConnections] = useState<any[]>([]);
    const [selectedConnectionId, setSelectedConnectionId] = useState<string>("");
    const [awsConnectionError, setAwsConnectionError] = useState<string | null>(null);

    // Plan preview state
    const [planPreviewOutput, setPlanPreviewOutput] = useState<string | null>(null);
    const [planPreviewSuccess, setPlanPreviewSuccess] = useState<boolean | null>(null);
    const [previewLoading, setPreviewLoading] = useState(false);
    const [previewError, setPreviewError] = useState<string | null>(null);

    const { user } = useAuth();
    const userId = user?.sub || null;

    // SSE event handler
    const { error: streamError } = useEventSource(
        streamUrl,
        {
            onEvent: (data: SSEEvent) => {
                switch (data.type) {
                    case 'status':
                        // Optional: could show status messages
                        console.log('Status:', data.message);
                        break;

                    case 'init_start':
                        console.log('Terraform init starting...');
                        break;

                    case 'apply_start':
                    case 'destroy_start':
                        console.log(`Terraform ${operation} starting...`);
                        break;

                    case 'output':
                        // Add line to terminal
                        setDeploymentLines(prev => [
                            ...prev,
                            { text: data.line, type: data.line_type }
                        ]);
                        break;

                    case 'complete':
                        setIsStreaming(false);
                        setStreamUrl(null);
                        if (data.success) {
                            setDeploymentStatus(operation === 'destroy' ? 'destroyed' : 'success');
                        } else {
                            setDeploymentStatus(operation === 'destroy' ? 'destroy_failed' : 'failed');
                        }
                        break;

                    case 'error':
                        setDeploymentError(data.message);
                        setDeploymentLines(prev => [
                            ...prev,
                            { text: `Error: ${data.message}`, type: 'error' }
                        ]);
                        setIsStreaming(false);
                        setStreamUrl(null);
                        break;
                }
            },
            onError: (error: Error) => {
                console.error('SSE connection error:', error);
                setDeploymentError('Connection lost. Please refresh the page.');
                setIsStreaming(false);
                setStreamUrl(null);
            }
        }
    );

    // Handle SSE errors
    useEffect(() => {
        if (streamError) {
            setDeploymentError('Failed to connect to deployment stream');
            setIsStreaming(false);
        }
    }, [streamError]);

    // Load plan from backend API
    useEffect(() => {
        if (!terraformId) {
            setPlanError("Missing terraformId in URL.");
            setPlanLoading(false);
            return;
        }

        let cancelled = false;

        (async () => {
            try {
                const loaded = await loadTerraformPlanFromApi(terraformId, userId);
                if (cancelled) return;
                if (!loaded) {
                    setPlanError(
                        "Could not find Terraform plan. Try generating it again."
                    );
                } else {
                    setPlan(loaded);
                    setEditedCode(loaded.terraformCode || "");

                    // Use latest_deployment from the API response
                    if (loaded.latest_deployment) {
                        setDeploymentId(loaded.latest_deployment.id);
                        console.log("Deployment status: " + loaded.latest_deployment.status)
                        setDeploymentStatus(loaded.latest_deployment.status);
                        if (loaded.latest_deployment.error_message) {
                            setDeploymentError(loaded.latest_deployment.error_message);
                        }

                        // If deployment is still running, reconnect to SSE stream
                        if (loaded.latest_deployment.status === 'running' || loaded.latest_deployment.status === 'started') {
                            const op = loaded.latest_deployment.status.includes('destroy') ? 'destroy' : 'apply';
                            setOperation(op);
                            const url = `${API_BASE_URL}/api/deployment-stream?deployment_id=${loaded.latest_deployment.id}&operation=${op}&user_id=${encodeURIComponent(userId || '')}`;
                            setStreamUrl(url);
                            setIsStreaming(true);
                        }
                    }
                }
            } catch (err: any) {
                if (!cancelled) {
                    setPlanError(
                        err.message || "Failed to load Terraform plan."
                    );
                }
            } finally {
                if (!cancelled) setPlanLoading(false);
            }
        })();

        return () => {
            cancelled = true;
        };
    }, [terraformId, userId, user]);

    // Load AWS connections from backend API
    useEffect(() => {
        if (!user) return;

        let cancelled = false;

        (async () => {
            try {
                setAwsConnectionError(null);

                const response = await fetch(`${API_BASE_URL}/api/user/${user.sub}/aws-connections`);

                if (cancelled) return;

                if (response.ok) {
                    const data = await response.json();
                    setAwsConnections(data.connections || []);
                    if (data.connections?.length > 0) {
                        setSelectedConnectionId(data.connections[0].id);
                    }
                } else {
                    const errorData = await response.json().catch(() => null);
                    const errorMessage = errorData?.detail || errorData?.message || 'Failed to load AWS connections';
                    setAwsConnectionError(errorMessage);
                }
            } catch (err: any) {
                if (!cancelled) {
                    setAwsConnectionError(err.message || 'Failed to load AWS connections');
                }
            }
        })();

        return () => {
            cancelled = true;
        };
    }, [user]);

    // Start apply
    const handleStartDeployment = async () => {
        if (!terraformId || !selectedConnectionId || !user) return;
        setOperation("apply");
        setStartingDeployment(true);
        setDeploymentError(null);
        setDeploymentLines([]); // Clear previous output
        setDeploymentStatus(null);

        try {
            const res = await fetch(`${API_BASE_URL}/api/deploy`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({
                    user_id: user.sub,
                    terraform_plan_id: terraformId,
                    aws_connection_id: selectedConnectionId,
                }),
            });

            if (!res.ok) {
                const data = await res.json().catch(() => null);
                const msg =
                    data?.detail ||
                    data?.message ||
                    "Failed to start deployment. Check connection and try again.";
                throw new Error(msg);
            }

            const data = await res.json();
            const depId = data.deployment_id as string;
            console.log(data.message);

            setDeploymentId(depId);
            setDeploymentStatus(data.status || "started");

            // Start SSE streaming
            const url = `${API_BASE_URL}/api/deployment-stream?deployment_id=${depId}&operation=apply&user_id=${encodeURIComponent(user.sub)}`;
            setStreamUrl(url);
            setIsStreaming(true);
        } catch (err: any) {
            setDeploymentError(
                err.message || "Unexpected error while starting deployment."
            );
        } finally {
            setStartingDeployment(false);
        }
    };

    // Start destroy
    const handleStartDestroy = async () => {
        if (!deploymentId || !user) return;
        setOperation("destroy");
        setStartingDestroy(true);
        setDeploymentError(null);
        setDeploymentLines([]); // Clear previous output
        setDeploymentStatus(null);

        try {
            const res = await fetch(`${API_BASE_URL}/api/destroy`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({
                    user_id: user.sub,  // Pass user_id in body as workaround
                    deployment_id: deploymentId,
                }),
            });

            if (!res.ok) {
                const data = await res.json().catch(() => null);
                const msg =
                    data?.detail ||
                    data?.message ||
                    "Failed to start destroy. Check connection and try again.";
                throw new Error(msg);
            }

            const data = await res.json();
            const depId = data.deployment_id as string;

            setDeploymentId(depId);
            setDeploymentStatus(data.status || "started");

            // Start SSE streaming
            const url = `${API_BASE_URL}/api/deployment-stream?deployment_id=${depId}&operation=destroy&user_id=${encodeURIComponent(user.sub)}`;
            setStreamUrl(url);
            setIsStreaming(true);
        } catch (err: any) {
            setDeploymentError(
                err.message || "Unexpected error while starting destroy."
            );
        } finally {
            setStartingDestroy(false);
        }
    };

    const statusBadge = (() => {
        if (!deploymentId) {
            return {
                text: "No deployment yet",
                tone: "idle" as const,
            };
        }

        if (operation === "destroy") {
            if (deploymentStatus === "destroyed")
                return { text: "Destroy succeeded", tone: "success" as const };
            if (deploymentStatus === "destroy_failed")
                return { text: "Destroy failed", tone: "error" as const };
            if (deploymentStatus === "started" || deploymentStatus === "running")
                return { text: "Destroy in progress", tone: "running" as const };
            return { text: "Ready to destroy", tone: "idle" as const };
        }

        if (deploymentStatus === "success")
            return { text: "Deployment succeeded", tone: "success" as const };
        if (deploymentStatus === "failed")
            return { text: "Deployment failed", tone: "error" as const };
        if (deploymentStatus === "started" || deploymentStatus === "running")
            return { text: "Deployment in progress", tone: "running" as const };
        return { text: "Ready to deploy", tone: "idle" as const };
    })();

    const statusClasses = (() => {
        switch (statusBadge.tone) {
            case "success":
                return "border-emerald-500/70 bg-emerald-500/10 text-emerald-100";
            case "error":
                return "border-red-500/70 bg-red-500/10 text-red-100";
            case "running":
                return "border-amber-500/70 bg-amber-500/10 text-amber-100";
            default:
                return "border-slate-700 bg-slate-900 text-slate-200";
        }
    })();

    const canDeploy =
        !!plan &&
        !!terraformId &&
        !!selectedConnectionId &&
        !!user &&
        !startingDeployment &&
        (!deploymentId || deploymentStatus === 'destroyed' || deploymentStatus === 'destroy_failed') &&  // Can deploy if no deployment OR after destroy
        (!plan.validation || plan.validation.valid);

    const canDestroy =
        !!deploymentId &&
        deploymentStatus === 'success' &&
        !startingDestroy;

    // Debug logging
    console.log('Button state debug:', {
        deploymentId,
        deploymentStatus,
        canDeploy,
        canDestroy,
        hasDeploymentId: !!deploymentId,
        statusCheck: deploymentStatus === 'destroyed' || deploymentStatus === 'destroy_failed'
    });
    const handleCopyCode = async () => {
        const codeToCopy = isEditingCode ? editedCode : plan?.terraformCode;
        if (!codeToCopy) return;
        try {
            await navigator.clipboard.writeText(codeToCopy);
        } catch {
            // ignore
        }
    };

    const handleSaveEditedCode = async () => {
        if (!plan || !terraformId || !userId) return;
        setSavingEdit(true);
        setEditError(null);
        setEditSuccess(null);

        try {
            const res = await fetch(`${API_BASE_URL}/api/update-terraform`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({
                    user_id: userId,
                    terraform_id: terraformId,
                    code: editedCode,
                }),
            });

            if (!res.ok) {
                const data = await res.json().catch(() => null);
                const msg =
                    data?.detail ||
                    data?.message ||
                    "Failed to update Terraform code.";
                throw new Error(msg);
            }

            const data = await res.json();
            const newValidation = data.validation || null;

            setPlan((prev) =>
                prev
                    ? {
                        ...prev,
                        terraformCode: editedCode,
                        validation: newValidation,
                        status: newValidation?.valid ? "validated" : "generated",
                    }
                    : prev
            );

            setIsEditingCode(false);
            setEditSuccess("Terraform code updated and revalidated.");
            setPlanPreviewOutput(null);
        } catch (err: any) {
            setEditError(err.message || "Error while saving edited code.");
        } finally {
            setSavingEdit(false);
        }
    };

    const handlePreview = async () => {
        if (!terraformId || !selectedConnectionId || !user) return;
        setPreviewLoading(true);
        setPreviewError(null);
        setPlanPreviewOutput(null);
        setPlanPreviewSuccess(null);

        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 150_000);

        try {
            const res = await fetch(`${API_BASE_URL}/api/terraform-plan-preview`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    user_id: user.sub,
                    terraform_plan_id: terraformId,
                    aws_connection_id: selectedConnectionId,
                }),
                signal: controller.signal,
            });

            if (!res.ok) {
                const data = await res.json().catch(() => null);
                throw new Error(data?.detail || data?.message || "Preview request failed.");
            }

            const data = await res.json();
            setPlanPreviewOutput(data.plan_output);
            setPlanPreviewSuccess(data.success);
        } catch (err: any) {
            if (err.name === "AbortError") {
                setPreviewError("Preview timed out. The plan may be taking too long.");
            } else {
                setPreviewError(err.message || "Preview could not be completed.");
            }
        } finally {
            clearTimeout(timeoutId);
            setPreviewLoading(false);
        }
    };

    return (
        <div className="min-h-screen bg-slate-950 text-slate-50">
            {/* Modern Header - only show status badge when deployment is active */}
            <header className="border-b border-slate-800">
                <div className="max-w-[1800px] mx-auto flex items-center justify-between px-6 py-4">
                    <div className="flex items-center gap-3">
                        <div className="h-9 w-9 rounded-2xl bg-gradient-to-br from-emerald-400 to-cyan-500 flex items-center justify-center shadow-lg">
                            <span className="text-xl">🚀</span>
                        </div>
                        <div>
                            <h1 className="text-xl font-semibold tracking-tight">
                                Deploy Infrastructure
                            </h1>
                            <p className="text-xs text-slate-400">
                                Apply or destroy your Terraform configuration
                            </p>
                        </div>
                    </div>

                    {/* Status badge - only show when deployment is active */}
                    {deploymentId && (deploymentStatus === "started" || deploymentStatus === "running") && (
                        <div
                            className={`flex items-center gap-3 rounded-full border px-4 py-2 ${statusClasses}`}
                        >
                            <span className="h-1.5 w-1.5 rounded-full bg-current animate-pulse" />
                            <span className="text-xs">{statusBadge.text}</span>
                        </div>
                    )}
                </div>
            </header>

            {/* Main */}
            <main className="max-w-[1800px] mx-auto px-6 py-10 lg:py-14">
                <div className="grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] gap-10 items-start">
                    {/* Left - summary and controls */}
                    <section className="space-y-6">
                        <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs text-indigo-200">
                            <span>Review plan, edit, and manage lifecycle</span>
                        </div>

                        <div className="space-y-3">
                            <h2 className="text-3xl md:text-4xl font-semibold tracking-tight">
                                Review or fine tune your Terraform before EZBuilt applies or
                                destroys it
                            </h2>
                            <p className="text-sm md:text-base text-slate-300 max-w-xl">
                                You can tweak the generated code if you want full control.
                                EZBuilt will revalidate the edited Terraform before apply or
                                destroy, using the same state and role.
                            </p>
                        </div>

                        {/* Plan state */}
                        {planLoading && (
                            <p className="text-xs text-slate-400">
                                Loading Terraform plan from backend API.
                            </p>
                        )}

                        {planError && (
                            <div className="rounded-2xl border border-red-500/70 bg-red-500/10 px-4 py-3 text-xs text-red-100">
                                {planError}
                            </div>
                        )}

                        {plan && (
                            <div className="space-y-4">
                                {/* Plan meta */}
                                <div className="rounded-3xl border border-slate-800 bg-slate-900/80 p-5 space-y-3">
                                    <div className="flex items-center justify-between text-xs">
                                        <p className="font-medium text-slate-200">
                                            Plan id:{" "}
                                            <span className="font-mono text-slate-100">
                                                {terraformId}
                                            </span>
                                        </p>
                                        {plan.status && (
                                            <span className="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-[11px] text-slate-300">
                                                Status: {plan.status}
                                            </span>
                                        )}
                                    </div>

                                    {plan.validation && (
                                        <div
                                            className={`rounded-2xl border px-4 py-3 text-xs ${plan.validation.valid
                                                ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-100"
                                                : "border-amber-500/60 bg-amber-500/10 text-amber-100"
                                                }`}
                                        >
                                            {plan.validation.valid ? (
                                                <p>Terraform validate succeeded for this plan.</p>
                                            ) : (
                                                <>
                                                    <p className="font-medium mb-1">
                                                        Terraform validate reported errors.
                                                    </p>
                                                    <pre className="whitespace-pre-wrap break-words text-[11px]">
                                                        {plan.validation.errors ||
                                                            "Validator returned no error message."}
                                                    </pre>
                                                </>
                                            )}
                                        </div>
                                    )}

                                    <div className="space-y-2">
                                        <p className="text-xs font-medium text-slate-200">
                                            Requirements summary
                                        </p>
                                        <p className="text-xs text-slate-300 whitespace-pre-line">
                                            {plan.requirements}
                                        </p>
                                    </div>

                                    <div className="space-y-2">
                                        <div className="flex items-center justify-between text-xs">
                                            <p className="font-medium text-slate-200">
                                                Terraform for this plan
                                            </p>
                                            <div className="flex items-center gap-2">
                                                <button
                                                    type="button"
                                                    onClick={() => {
                                                        setIsEditingCode((prev) => !prev);
                                                        setEditError(null);
                                                        setEditSuccess(null);
                                                    }}
                                                    className="inline-flex items-center justify-center rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-[11px] text-slate-200 hover:border-indigo-400"
                                                >
                                                    {isEditingCode ? "Cancel edit" : "Edit Terraform"}
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={handleCopyCode}
                                                    className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-[11px] text-slate-200 hover:border-indigo-400"
                                                >
                                                    Copy
                                                </button>
                                            </div>
                                        </div>

                                        <div className="h-60 rounded-2xl border border-slate-800 bg-slate-950/80 overflow-hidden">
                                            {isEditingCode ? (
                                                <textarea
                                                    value={editedCode}
                                                    onChange={(e) => setEditedCode(e.target.value)}
                                                    className="h-full w-full resize-none bg-transparent px-4 py-3 text-[11px] leading-relaxed font-mono text-slate-100 focus:outline-none"
                                                />
                                            ) : (
                                                <pre className="h-full w-full overflow-auto px-4 py-3 text-[11px] leading-relaxed font-mono text-slate-100">
                                                    {plan.terraformCode}
                                                </pre>
                                            )}
                                        </div>

                                        {isEditingCode && (
                                            <div className="flex flex-wrap items-center gap-3 pt-2 text-xs">
                                                <button
                                                    type="button"
                                                    onClick={handleSaveEditedCode}
                                                    disabled={savingEdit}
                                                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-500 px-4 py-2 text-xs font-semibold text-white shadow hover:bg-indigo-400 disabled:opacity-60 disabled:cursor-not-allowed"
                                                >
                                                    {savingEdit ? (
                                                        <>
                                                            <span className="h-3 w-3 rounded-full border-2 border-white/30 border-t-white animate-spin" />
                                                            <span>Saving changes</span>
                                                        </>
                                                    ) : (
                                                        <span>Save and revalidate</span>
                                                    )}
                                                </button>
                                                {editError && (
                                                    <span className="text-red-200 text-[11px]">
                                                        {editError}
                                                    </span>
                                                )}
                                                {editSuccess && (
                                                    <span className="text-emerald-200 text-[11px]">
                                                        {editSuccess}
                                                    </span>
                                                )}
                                            </div>
                                        )}
                                    </div>
                                </div>

                                {/* AWS Connection Selector */}
                                <div className="rounded-3xl border border-slate-800 bg-slate-900/80 p-5 space-y-3">
                                    <h2 className="text-sm font-semibold text-slate-200">AWS Connection</h2>

                                    {awsConnections.length > 0 ? (
                                        <select
                                            value={selectedConnectionId}
                                            onChange={(e) => setSelectedConnectionId(e.target.value)}
                                            disabled={deploymentStatus === "running" || deploymentStatus === "started"}
                                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 disabled:opacity-50 focus:border-indigo-400 focus:outline-none"
                                        >
                                            {awsConnections.map((conn) => (
                                                <option key={conn.id} value={conn.id}>
                                                    {conn.aws_account_id || conn.external_id || conn.id}
                                                </option>
                                            ))}
                                        </select>
                                    ) : (
                                        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3">
                                            <p className="text-xs text-amber-300 mb-2">No AWS connections found</p>
                                            <button
                                                onClick={() => router.push("/aws-integration")}
                                                className="text-xs text-amber-400 hover:text-amber-300 underline"
                                            >
                                                Connect AWS Account
                                            </button>
                                        </div>
                                    )}

                                    {awsConnectionError && (
                                        <div className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-300">
                                            {awsConnectionError}
                                        </div>
                                    )}
                                </div>

                                {/* Apply and destroy controls */}
                                <div className="space-y-3">
                                    {plan.validation && !plan.validation.valid && (
                                        <p className="text-xs text-amber-200">
                                            Validation failed. You can still attempt to deploy or
                                            destroy, but Terraform will probably fail. Recommended to
                                            rework the code or go back and adjust your requirements.
                                        </p>
                                    )}

                                    {deploymentError && (
                                        <div className="rounded-2xl border border-red-500/70 bg-red-500/10 px-4 py-3 text-xs text-red-100">
                                            {deploymentError}
                                        </div>
                                    )}

                                    <div className="flex flex-wrap items-center gap-3">
                                        <button
                                            type="button"
                                            onClick={handleStartDeployment}
                                            disabled={!canDeploy}
                                            className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-500 px-5 py-2.5 text-sm font-semibold text-slate-950 shadow-lg hover:bg-emerald-400 disabled:opacity-50 disabled:cursor-not-allowed"
                                        >
                                            {startingDeployment ? (
                                                <>
                                                    <span className="h-3 w-3 rounded-full border-2 border-slate-900/40 border-t-slate-900 animate-spin" />
                                                    <span>Starting deployment</span>
                                                </>
                                            ) : (
                                                <span>Deploy to AWS</span>
                                            )}
                                        </button>

                                        <button
                                            type="button"
                                            onClick={handlePreview}
                                            disabled={!selectedConnectionId || previewLoading}
                                            className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-600 bg-slate-800 px-5 py-2.5 text-sm font-semibold text-slate-100 shadow hover:border-indigo-400 hover:bg-slate-700 disabled:opacity-50 disabled:cursor-not-allowed"
                                        >
                                            {previewLoading ? (
                                                <>
                                                    <span className="h-3 w-3 rounded-full border-2 border-slate-400/40 border-t-slate-200 animate-spin" />
                                                    <span>Previewing…</span>
                                                </>
                                            ) : (
                                                <span>Preview changes</span>
                                            )}
                                        </button>

                                        <button
                                            type="button"
                                            onClick={handleStartDestroy}
                                            disabled={!canDestroy}
                                            className="inline-flex items-center justify-center gap-2 rounded-xl bg-red-500 px-5 py-2.5 text-sm font-semibold text-slate-50 shadow-lg hover:bg-red-400 disabled:opacity-50 disabled:cursor-not-allowed"
                                        >
                                            {startingDestroy ? (
                                                <>
                                                    <span className="h-3 w-3 rounded-full border-2 border-slate-100/40 border-t-slate-100 animate-spin" />
                                                    <span>Starting destroy</span>
                                                </>
                                            ) : (
                                                <span>Destroy resources</span>
                                            )}
                                        </button>

                                        <button
                                            type="button"
                                            onClick={() =>
                                                router.push(
                                                    terraformId
                                                        ? `/generate?terraformId=${encodeURIComponent(
                                                            terraformId
                                                        )}`
                                                        : "/generate"
                                                )
                                            }
                                            className="inline-flex items-center justify-center rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 hover:border-indigo-400"
                                        >
                                            Back to requirements
                                        </button>

                                        <p className="text-[11px] text-slate-500">
                                            EZBuilt runs Terraform with the same plan id and state so
                                            you can trace every apply and destroy.
                                        </p>
                                    </div>
                                </div>

                                {/* Preview error */}
                                {previewError && (
                                    <div className="rounded-2xl border border-red-500/70 bg-red-500/10 px-4 py-3 text-xs text-red-100">
                                        {previewError}
                                    </div>
                                )}

                                {/* PreviewPanel */}
                                {planPreviewOutput !== null && (
                                    <div
                                        className={`rounded-3xl border p-5 space-y-3 ${planPreviewSuccess
                                            ? "border-slate-700 bg-slate-900/80"
                                            : "border-red-500/70 bg-red-500/10"
                                            }`}
                                    >
                                        <p className="text-xs font-medium text-slate-200">Plan preview</p>
                                        {parsePlanSummary(planPreviewOutput) && (
                                            <p className="text-xs text-slate-300">
                                                {parsePlanSummary(planPreviewOutput)}
                                            </p>
                                        )}
                                        <pre className="h-72 overflow-auto rounded-2xl bg-slate-950/80 px-4 py-3 text-[11px] leading-relaxed font-mono text-slate-100 whitespace-pre-wrap">
                                            {planPreviewOutput}
                                        </pre>
                                    </div>
                                )}
                            </div>
                        )}
                    </section>

                    {/* Right - logs for apply or destroy */}
                    <section>
                        <div className="relative">
                            <div className="pointer-events-none absolute inset-0 blur-3xl bg-gradient-to-br from-emerald-500/30 via-indigo-500/20 to-sky-500/20 opacity-40" />
                            <div className="relative rounded-3xl border border-slate-800 bg-slate-900/90 backdrop-blur-md shadow-2xl p-6 md:p-7 space-y-5">
                                <div
                                    className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${statusClasses}`}
                                >
                                    <span className="h-1.5 w-1.5 rounded-full bg-current" />
                                    <span>{statusBadge.text}</span>
                                </div>

                                {deploymentId && (
                                    <p className="text-[11px] text-slate-500">
                                        {operation === "destroy" ? "Destroy id: " : "Deployment id: "}
                                        <span className="font-mono">{deploymentId}</span>
                                    </p>
                                )}

                                <div className="space-y-2">
                                    <div className="flex items-center justify-between text-xs">
                                        <p className="font-medium text-slate-200">
                                            {operation === "destroy"
                                                ? "Terraform destroy output"
                                                : "Terraform apply output"}
                                        </p>
                                        {isStreaming && (
                                            <span className="text-[11px] text-slate-400">
                                                Streaming in real-time
                                            </span>
                                        )}
                                    </div>

                                    <TerminalOutput
                                        lines={deploymentLines}
                                        isStreaming={isStreaming}
                                        className="flex-1"
                                    />

                                    {!deploymentLines.length && !deploymentId && (
                                        <p className="text-xs text-slate-500 text-center mt-4">
                                            Click "Deploy to AWS" on the left to start Terraform apply
                                        </p>
                                    )}
                                </div>

                                {operation === "apply" && deploymentStatus === "success" && (
                                    <p className="text-xs text-emerald-200">
                                        Resources created successfully. You can now either move to
                                        the final step or destroy them from this same screen.
                                    </p>
                                )}
                                {operation === "destroy" &&
                                    deploymentStatus === "destroyed" && (
                                        <p className="text-xs text-emerald-200">
                                            Resources destroyed successfully. Your account is clean
                                            for this plan.
                                        </p>
                                    )}
                                {deploymentStatus === "failed" ||
                                    deploymentStatus === "destroy_failed" ? (
                                    <p className="text-xs text-amber-200">
                                        Operation failed. Check the logs for details. You can adjust
                                        the Terraform code or your AWS role and try again.
                                    </p>
                                ) : null}
                            </div>
                        </div>
                    </section>
                </div>
            </main>
        </div>
    );
}