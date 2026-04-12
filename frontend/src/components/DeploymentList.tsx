/**
 * DeploymentList component - displays all deployments for a TerraformPlan
 * Requirements: 3.2, 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5, 7.6, 8.2
 */

import React from 'react';
import { useRouter } from 'next/navigation';
import { Deployment } from '@/types/deployment';
import { StatusBadge } from './StatusBadge';
import { formatRelativeTime, calculateDuration, calculateElapsedTime } from '@/lib/timeUtils';

interface DeploymentListProps {
    deployments: Deployment[];
    planId: string;
}

export const DeploymentList: React.FC<DeploymentListProps> = ({ deployments, planId }) => {
    const router = useRouter();

    // Smart navigation: route to preview for new deployments, deploy page for viewing existing
    const handleNavigate = (deployment?: Deployment) => {
        if (!deployment) {
            // No deployment yet - go to preview to start new deployment
            router.push(`/preview?terraformId=${planId}`);
        } else if (deployment.aws_connection_id && ['running', 'started', 'success', 'failed', 'destroyed', 'destroy_failed', 'rolling_back', 'rolled_back', 'rollback_failed'].includes(deployment.status)) {
            // Deployment exists with AWS connection - go to deploy page with connection ID
            router.push(`/deploy?terraformId=${planId}&awsConnectionId=${deployment.aws_connection_id}`);
        } else {
            // No AWS connection ID stored or other status - go to preview
            router.push(`/preview?terraformId=${planId}`);
        }
    };

    // Handle empty state (Requirement 8.2)
    if (deployments.length === 0) {
        return (
            <div className="px-6 py-8 flex items-center justify-between">
                <span className="text-slate-400 text-sm">No deployments yet for this plan</span>
                <button
                    onClick={() => handleNavigate()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 hover:bg-indigo-500/20 px-3 py-1.5 text-xs font-medium text-indigo-300 transition-all duration-150"
                >
                    <svg width="11" height="11" viewBox="0 0 11 11" fill="none"><path d="M5.5 1v9M1 5.5h9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>
                    Deploy
                </button>
            </div>
        );
    }

    return (
        <div className="px-6 pb-6 space-y-3">
            {deployments.map((deployment) => {
                // Calculate time display based on status (Requirements 5.1, 5.2, 5.3, 5.4, 5.5)
                const relativeTime = formatRelativeTime(deployment.created_at);

                let durationDisplay = '';
                if (deployment.status === 'success' || deployment.status === 'destroyed') {
                    const completedTime = deployment.completed_at || deployment.updated_at;
                    durationDisplay = calculateDuration(deployment.created_at, completedTime);
                } else if (['failed', 'destroy_failed', 'rolled_back', 'rollback_failed'].includes(deployment.status)) {
                    const failedTime = deployment.completed_at || deployment.updated_at;
                    durationDisplay = calculateDuration(deployment.created_at, failedTime);
                } else if (['running', 'started', 'rolling_back'].includes(deployment.status)) {
                    durationDisplay = calculateElapsedTime(deployment.created_at);
                }

                return (
                    <div
                        key={deployment.id}
                        className="bg-slate-900/50 border border-slate-800 rounded-2xl p-4"
                    >
                        <div className="flex items-start justify-between gap-4">
                            <div className="flex-1 min-w-0">
                                <div className="flex items-center gap-3 mb-2">
                                    <StatusBadge status={deployment.status} size="sm" />
                                    <span className="text-sm text-slate-300">
                                        {relativeTime}
                                    </span>
                                </div>

                                {durationDisplay && (
                                    <div className="text-sm text-slate-400 mb-2">
                                        {durationDisplay}
                                    </div>
                                )}

                                {(deployment.status === 'failed' || deployment.status === 'destroy_failed' || deployment.status === 'rollback_failed') &&
                                    deployment.error_message && (
                                        <div className="mt-2 text-sm text-red-300 bg-red-500/10 border border-red-500/30 rounded-lg p-3">
                                            <span className="font-medium">Error: </span>
                                            {deployment.error_message}
                                        </div>
                                    )}
                            </div>

                            {/* Smart navigation button */}
                            <button
                                onClick={() => handleNavigate(deployment)}
                                className="shrink-0 inline-flex items-center gap-1.5 rounded-lg bg-white/[0.03] border border-white/8 hover:bg-white/[0.06] hover:border-white/15 px-3 py-1.5 text-xs font-medium text-slate-400 hover:text-slate-200 transition-all duration-150"
                                title={['running', 'started', 'success', 'failed', 'destroyed', 'destroy_failed'].includes(deployment.status) ? "View deployment logs" : "Start new deployment"}
                            >
                                {['running', 'started'].includes(deployment.status) ? 'View Logs' : 'Open'}
                                <svg width="10" height="10" viewBox="0 0 10 10" fill="none"><path d="M1.5 8.5 8.5 1.5M8.5 1.5H4M8.5 1.5V6" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" /></svg>
                            </button>
                        </div>
                    </div>
                );
            })}
        </div>
    );
};
