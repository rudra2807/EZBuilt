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
