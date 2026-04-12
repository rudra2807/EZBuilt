/**
 * Error Parser Utility
 *
 * Parses terraform errors and provides context and helpful tips
 */

export interface ParsedError {
  type:
    | "init"
    | "plan"
    | "apply"
    | "destroy"
    | "connection"
    | "timeout"
    | "unknown";
  message: string;
  context: string;
  tip?: string;
}

/**
 * Parse terraform error output and provide context
 */
export function parseTerraformError(
  output: string,
  operation?: string,
): ParsedError {
  const lowerOutput = output.toLowerCase();

  // Init errors - check operation first, then content
  if (
    operation === "init" ||
    lowerOutput.includes("terraform init") ||
    lowerOutput.includes("initializing")
  ) {
    if (lowerOutput.includes("backend")) {
      return {
        type: "init",
        message: "Backend initialization failed",
        context: "Terraform could not initialize the backend configuration",
        tip: "Check your backend configuration in the terraform files. Ensure S3 bucket exists and is accessible.",
      };
    }
    if (lowerOutput.includes("provider")) {
      return {
        type: "init",
        message: "Provider initialization failed",
        context:
          "Terraform could not download or initialize required providers",
        tip: "Check your internet connection and provider configuration. The provider registry might be temporarily unavailable.",
      };
    }
    if (operation === "init") {
      return {
        type: "init",
        message: "Initialization failed",
        context: "Terraform init command failed",
        tip: "Check your AWS credentials and backend configuration. Ensure all required providers are accessible.",
      };
    }
  }

  // AWS credential errors
  if (
    lowerOutput.includes("credentials") ||
    lowerOutput.includes("accessdenied") ||
    lowerOutput.includes("unauthorized") ||
    lowerOutput.includes("authentication")
  ) {
    return {
      type: "connection",
      message: "AWS authentication failed",
      context: "Could not authenticate with AWS using the provided credentials",
      tip: "Verify your AWS connection is active and has the necessary permissions. Try reconnecting your AWS account.",
    };
  }

  // Permission errors
  if (
    lowerOutput.includes("forbidden") ||
    lowerOutput.includes("not authorized") ||
    lowerOutput.includes("insufficient permissions")
  ) {
    return {
      type: "connection",
      message: "Insufficient AWS permissions",
      context:
        "The AWS role does not have required permissions for this operation",
      tip: "Check that your AWS IAM role has the necessary permissions for the resources you're trying to create/modify.",
    };
  }

  // Resource already exists
  if (
    lowerOutput.includes("already exists") ||
    lowerOutput.includes("alreadyexists") ||
    lowerOutput.includes("duplicate")
  ) {
    return {
      type: operation === "apply" ? "apply" : "plan",
      message: "Resource conflict detected",
      context: "A resource with this name already exists in your AWS account",
      tip: "Either destroy the existing resource first, or modify your terraform code to use a different name.",
    };
  }

  // Timeout errors - check before connection errors
  if (lowerOutput.includes("timeout") || lowerOutput.includes("timed out")) {
    return {
      type: "timeout",
      message: "Operation timed out",
      context: "The operation took too long to complete",
      tip: "Try again or increase timeout settings. This might be due to slow network or AWS API throttling.",
    };
  }

  // Connection errors
  if (
    lowerOutput.includes("connection") ||
    lowerOutput.includes("network") ||
    lowerOutput.includes("unreachable")
  ) {
    return {
      type: "connection",
      message: "Connection error",
      context: "Could not connect to AWS or required services",
      tip: "Check your network connection and AWS service status. The issue might be temporary.",
    };
  }

  // Plan errors - check operation or content
  if (
    operation === "plan" ||
    lowerOutput.includes("terraform plan") ||
    lowerOutput.includes("plan")
  ) {
    if (
      lowerOutput.includes("invalid") ||
      lowerOutput.includes("syntax error")
    ) {
      return {
        type: "plan",
        message: "Invalid terraform configuration",
        context: "The terraform code contains syntax or configuration errors",
        tip: "Review the terraform code for syntax errors. Check variable names and resource references.",
      };
    }
    return {
      type: "plan",
      message: "Plan generation failed",
      context: "Terraform could not generate an execution plan",
      tip: "Review your terraform configuration files. Check for syntax errors and invalid resource references.",
    };
  }

  // Apply errors - check operation or content
  if (
    operation === "apply" ||
    lowerOutput.includes("terraform apply") ||
    lowerOutput.includes("apply")
  ) {
    if (
      lowerOutput.includes("error creating") ||
      lowerOutput.includes("error updating")
    ) {
      return {
        type: "apply",
        message: "Resource creation/update failed",
        context: "AWS could not create or update the requested resource",
        tip: "Check the error details above. Common issues: resource limits, invalid configurations, or dependency failures.",
      };
    }
    return {
      type: "apply",
      message: "Apply operation failed",
      context: "Terraform could not apply the changes to your infrastructure",
      tip: "Review the error output above. You may need to fix the terraform code or resolve AWS-side issues.",
    };
  }

  // Destroy errors - check operation or content
  if (
    operation === "destroy" ||
    lowerOutput.includes("terraform destroy") ||
    lowerOutput.includes("destroy")
  ) {
    if (
      lowerOutput.includes("still in use") ||
      lowerOutput.includes("has dependencies")
    ) {
      return {
        type: "destroy",
        message: "Resource has dependencies",
        context: "Cannot destroy resource because other resources depend on it",
        tip: "Destroy dependent resources first, or use terraform destroy without targeting specific resources.",
      };
    }
    return {
      type: "destroy",
      message: "Destroy operation failed",
      context: "Terraform could not destroy the infrastructure",
      tip: "Review the error output above. Some resources might need manual cleanup in AWS console.",
    };
  }

  // Generic error
  return {
    type: "unknown",
    message: "Operation failed",
    context: "An error occurred during terraform execution",
    tip: "Review the error output above for details. If the issue persists, check terraform and AWS documentation.",
  };
}

/**
 * Get error badge color based on error type
 */
export function getErrorBadgeColor(type: ParsedError["type"]): string {
  switch (type) {
    case "init":
      return "bg-red-500/10 text-red-300 border-red-500/70";
    case "plan":
      return "bg-orange-500/10 text-orange-300 border-orange-500/70";
    case "apply":
      return "bg-red-500/10 text-red-300 border-red-500/70";
    case "destroy":
      return "bg-orange-500/10 text-orange-300 border-orange-500/70";
    case "connection":
      return "bg-amber-500/10 text-amber-300 border-amber-500/70";
    case "timeout":
      return "bg-amber-500/10 text-amber-300 border-amber-500/70";
    default:
      return "bg-slate-500/10 text-slate-300 border-slate-500/70";
  }
}

/**
 * Get error badge label
 */
export function getErrorBadgeLabel(type: ParsedError["type"]): string {
  switch (type) {
    case "init":
      return "Initialization Error";
    case "plan":
      return "Plan Error";
    case "apply":
      return "Apply Error";
    case "destroy":
      return "Destroy Error";
    case "connection":
      return "Connection Error";
    case "timeout":
      return "Timeout Error";
    default:
      return "Unknown Error";
  }
}
