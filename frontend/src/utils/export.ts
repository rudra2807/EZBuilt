/**
 * Export Utilities
 *
 * Functions for exporting data in various formats
 */

/**
 * Download text as a file
 */
export function downloadTextFile(
  content: string,
  filename: string,
  mimeType: string = "text/plain",
) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/**
 * Export terminal output as text file
 */
export function exportTerminalOutput(
  lines: Array<{ text: string }>,
  filename: string = "terraform-output.txt",
) {
  const content = lines.map((line) => line.text).join("\n");
  downloadTextFile(content, filename);
}

/**
 * Export terraform plan as text file
 */
export function exportTerraformPlan(
  code: string,
  filename: string = "main.tf",
) {
  downloadTextFile(code, filename, "text/plain");
}

/**
 * Export summary as JSON
 */
export function exportSummaryJSON(
  summary: any,
  filename: string = "terraform-summary.json",
) {
  const content = JSON.stringify(summary, null, 2);
  downloadTextFile(content, filename, "application/json");
}

/**
 * Export deployment history as CSV
 */
export function exportDeploymentHistoryCSV(
  deployments: any[],
  filename: string = "deployment-history.csv",
) {
  const headers = ["ID", "Status", "Operation", "Created At", "Completed At"];
  const rows = deployments.map((d) => [
    d.id,
    d.status,
    d.operation || "apply",
    d.created_at,
    d.completed_at || "N/A",
  ]);

  const csv = [headers.join(","), ...rows.map((row) => row.join(","))].join(
    "\n",
  );

  downloadTextFile(csv, filename, "text/csv");
}
