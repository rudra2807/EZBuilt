/**
 * Tests for Error Parser Utility
 *
 * Tests terraform error parsing and categorization
 */

import {
  parseTerraformError,
  getErrorBadgeColor,
  getErrorBadgeLabel,
} from "../errorParser";

describe("errorParser", () => {
  describe("parseTerraformError", () => {
    describe("Init Errors", () => {
      it("should detect backend initialization errors", () => {
        const output =
          "Error: terraform init failed. Backend configuration is invalid.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("init");
        expect(result.message).toBe("Backend initialization failed");
        expect(result.context).toContain("backend configuration");
        expect(result.tip).toContain("S3 bucket");
      });

      it("should detect provider initialization errors", () => {
        const output =
          "Error: terraform init failed. Could not download provider.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("init");
        expect(result.message).toBe("Provider initialization failed");
        expect(result.context).toContain("providers");
        expect(result.tip).toContain("internet connection");
      });

      it("should detect generic init errors", () => {
        const output = "Error: terraform init failed for unknown reason.";
        const result = parseTerraformError(output, "init");

        expect(result.type).toBe("init");
        expect(result.message).toBe("Initialization failed");
      });
    });

    describe("AWS Credential Errors", () => {
      it("should detect credential errors", () => {
        const output = "Error: AWS credentials are invalid or expired.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("AWS authentication failed");
        expect(result.tip).toContain("AWS connection");
      });

      it("should detect access denied errors", () => {
        const output = "Error: AccessDenied - You do not have permission.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("AWS authentication failed");
      });

      it("should detect unauthorized errors", () => {
        const output = "Error: Unauthorized access to AWS resources.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("AWS authentication failed");
      });
    });

    describe("Permission Errors", () => {
      it("should detect insufficient permissions", () => {
        const output = "Error: Insufficient permissions to create resource.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("Insufficient AWS permissions");
        expect(result.tip).toContain("IAM role");
      });

      it("should detect forbidden errors", () => {
        const output = "Error: Forbidden - You are not authorized.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("Insufficient AWS permissions");
      });
    });

    describe("Resource Conflict Errors", () => {
      it("should detect resource already exists", () => {
        const output = "Error: Resource already exists with this name.";
        const result = parseTerraformError(output, "apply");

        expect(result.type).toBe("apply");
        expect(result.message).toBe("Resource conflict detected");
        expect(result.tip).toContain("destroy the existing resource");
      });

      it("should detect duplicate resource errors", () => {
        const output = "Error: Duplicate resource name detected.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("plan");
        expect(result.message).toBe("Resource conflict detected");
      });
    });

    describe("Timeout Errors", () => {
      it("should detect timeout errors", () => {
        const output = "Error: Operation timed out after 10 minutes.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("timeout");
        expect(result.message).toBe("Operation timed out");
        expect(result.tip).toContain("slow network");
      });

      it("should detect timed out errors", () => {
        const output = "Error: Request timed out waiting for response.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("timeout");
        expect(result.message).toBe("Operation timed out");
      });
    });

    describe("Plan Errors", () => {
      it("should detect invalid configuration", () => {
        const output =
          "Error: terraform plan failed. Invalid configuration syntax.";
        const result = parseTerraformError(output, "plan");

        expect(result.type).toBe("plan");
        expect(result.message).toBe("Invalid terraform configuration");
        expect(result.tip).toContain("syntax errors");
      });

      it("should detect syntax errors", () => {
        const output = "Error: Syntax error in terraform configuration.";
        const result = parseTerraformError(output, "plan");

        expect(result.type).toBe("plan");
        expect(result.message).toBe("Invalid terraform configuration");
      });

      it("should detect generic plan errors", () => {
        const output = "Error: terraform plan failed for unknown reason.";
        const result = parseTerraformError(output, "plan");

        expect(result.type).toBe("plan");
        expect(result.message).toBe("Plan generation failed");
      });
    });

    describe("Apply Errors", () => {
      it("should detect resource creation errors", () => {
        const output = "Error creating EC2 instance: InvalidParameterValue.";
        const result = parseTerraformError(output, "apply");

        expect(result.type).toBe("apply");
        expect(result.message).toBe("Resource creation/update failed");
        expect(result.tip).toContain("resource limits");
      });

      it("should detect resource update errors", () => {
        const output = "Error updating S3 bucket: BucketNotEmpty.";
        const result = parseTerraformError(output, "apply");

        expect(result.type).toBe("apply");
        expect(result.message).toBe("Resource creation/update failed");
      });

      it("should detect generic apply errors", () => {
        const output = "Error: terraform apply failed.";
        const result = parseTerraformError(output, "apply");

        expect(result.type).toBe("apply");
        expect(result.message).toBe("Apply operation failed");
      });
    });

    describe("Destroy Errors", () => {
      it("should detect dependency errors", () => {
        const output = "Error: Resource still in use by other resources.";
        const result = parseTerraformError(output, "destroy");

        expect(result.type).toBe("destroy");
        expect(result.message).toBe("Resource has dependencies");
        expect(result.tip).toContain("dependent resources");
      });

      it("should detect has dependencies errors", () => {
        const output = "Error: Cannot destroy - has dependencies.";
        const result = parseTerraformError(output, "destroy");

        expect(result.type).toBe("destroy");
        expect(result.message).toBe("Resource has dependencies");
      });

      it("should detect generic destroy errors", () => {
        const output = "Error: terraform destroy failed.";
        const result = parseTerraformError(output, "destroy");

        expect(result.type).toBe("destroy");
        expect(result.message).toBe("Destroy operation failed");
      });
    });

    describe("Connection Errors", () => {
      it("should detect connection errors", () => {
        const output = "Error: Connection to AWS failed.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("Connection error");
        expect(result.tip).toContain("network connection");
      });

      it("should detect network errors", () => {
        const output = "Error: Network unreachable.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("connection");
        expect(result.message).toBe("Connection error");
      });
    });

    describe("Unknown Errors", () => {
      it("should handle unknown errors", () => {
        const output = "Error: Something went wrong.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("unknown");
        expect(result.message).toBe("Operation failed");
        expect(result.tip).toContain("terraform and AWS documentation");
      });
    });

    describe("Case Insensitivity", () => {
      it("should detect errors regardless of case", () => {
        const output =
          "ERROR: TERRAFORM INIT FAILED. BACKEND CONFIGURATION IS INVALID.";
        const result = parseTerraformError(output);

        expect(result.type).toBe("init");
        expect(result.message).toBe("Backend initialization failed");
      });
    });
  });

  describe("getErrorBadgeColor", () => {
    it("should return correct color for init errors", () => {
      const color = getErrorBadgeColor("init");
      expect(color).toContain("red");
    });

    it("should return correct color for plan errors", () => {
      const color = getErrorBadgeColor("plan");
      expect(color).toContain("orange");
    });

    it("should return correct color for apply errors", () => {
      const color = getErrorBadgeColor("apply");
      expect(color).toContain("red");
    });

    it("should return correct color for destroy errors", () => {
      const color = getErrorBadgeColor("destroy");
      expect(color).toContain("orange");
    });

    it("should return correct color for connection errors", () => {
      const color = getErrorBadgeColor("connection");
      expect(color).toContain("amber");
    });

    it("should return correct color for timeout errors", () => {
      const color = getErrorBadgeColor("timeout");
      expect(color).toContain("amber");
    });

    it("should return correct color for unknown errors", () => {
      const color = getErrorBadgeColor("unknown");
      expect(color).toContain("slate");
    });
  });

  describe("getErrorBadgeLabel", () => {
    it("should return correct label for init errors", () => {
      const label = getErrorBadgeLabel("init");
      expect(label).toBe("Initialization Error");
    });

    it("should return correct label for plan errors", () => {
      const label = getErrorBadgeLabel("plan");
      expect(label).toBe("Plan Error");
    });

    it("should return correct label for apply errors", () => {
      const label = getErrorBadgeLabel("apply");
      expect(label).toBe("Apply Error");
    });

    it("should return correct label for destroy errors", () => {
      const label = getErrorBadgeLabel("destroy");
      expect(label).toBe("Destroy Error");
    });

    it("should return correct label for connection errors", () => {
      const label = getErrorBadgeLabel("connection");
      expect(label).toBe("Connection Error");
    });

    it("should return correct label for timeout errors", () => {
      const label = getErrorBadgeLabel("timeout");
      expect(label).toBe("Timeout Error");
    });

    it("should return correct label for unknown errors", () => {
      const label = getErrorBadgeLabel("unknown");
      expect(label).toBe("Unknown Error");
    });
  });
});
