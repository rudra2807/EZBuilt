/**
 * Tests for export utility
 *
 * Comprehensive test suite covering:
 * - Terminal output export
 * - Terraform plan export
 * - File download functionality
 * - Content formatting
 */

import {
  exportTerminalOutput,
  exportTerraformPlan,
  downloadTextFile,
} from "../export";

describe("exportTerminalOutput", () => {
  let createElementSpy: jest.SpyInstance;
  let appendChildSpy: jest.SpyInstance;
  let removeChildSpy: jest.SpyInstance;
  let clickSpy: jest.SpyInstance;
  let mockAnchor: HTMLAnchorElement;

  beforeEach(() => {
    // Create mock anchor element
    mockAnchor = document.createElement("a");
    clickSpy = jest.spyOn(mockAnchor, "click").mockImplementation();

    createElementSpy = jest
      .spyOn(document, "createElement")
      .mockReturnValue(mockAnchor);
    appendChildSpy = jest
      .spyOn(document.body, "appendChild")
      .mockImplementation();
    removeChildSpy = jest
      .spyOn(document.body, "removeChild")
      .mockImplementation();

    // Mock URL.createObjectURL
    global.URL.createObjectURL = jest.fn(() => "blob:mock-url");
    global.URL.revokeObjectURL = jest.fn();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  describe("Basic Functionality", () => {
    it("should export terminal output with default filename", () => {
      const lines = [
        { text: "terraform plan output" },
        { text: "resource created" },
      ];

      exportTerminalOutput(lines);

      expect(createElementSpy).toHaveBeenCalledWith("a");
      expect(mockAnchor.download).toBe("terraform-output.txt");
      expect(mockAnchor.href).toBe("blob:mock-url");
      expect(clickSpy).toHaveBeenCalled();
      expect(appendChildSpy).toHaveBeenCalledWith(mockAnchor);
      expect(removeChildSpy).toHaveBeenCalledWith(mockAnchor);
    });

    it("should export terminal output with custom filename", () => {
      const lines = [{ text: "terraform apply output" }];
      const filename = "my-deployment.txt";

      exportTerminalOutput(lines, filename);

      expect(mockAnchor.download).toBe(filename);
    });

    it("should handle empty output", () => {
      exportTerminalOutput([]);

      expect(clickSpy).toHaveBeenCalled();
      expect(mockAnchor.download).toBe("terraform-output.txt");
    });

    it("should handle multiline output", () => {
      const lines = [
        { text: "Line 1" },
        { text: "Line 2" },
        { text: "Line 3" },
        { text: "Line 4" },
      ];

      exportTerminalOutput(lines);

      expect(clickSpy).toHaveBeenCalled();
    });
  });

  describe("Content Formatting", () => {
    it("should join lines with newlines", async () => {
      const lines = [
        { text: "Line 1" },
        { text: "Line 2" },
        { text: "Line 3" },
      ];

      exportTerminalOutput(lines);

      const blobArg = (global.URL.createObjectURL as jest.Mock).mock.calls[0][0];
      expect(blobArg).toBeInstanceOf(Blob);
      expect(blobArg.type).toBe("text/plain");
      const text = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result as string);
        reader.onerror = () => reject(reader.error);
        reader.readAsText(blobArg);
      });
      expect(text).toBe("Line 1\nLine 2\nLine 3");
    });

    it("should handle ANSI color codes", () => {
      const lines = [
        { text: "\x1b[32mGreen text\x1b[0m" },
        { text: "\x1b[31mRed text\x1b[0m" },
      ];

      exportTerminalOutput(lines);

      expect(clickSpy).toHaveBeenCalled();
    });

    it("should handle unicode characters", () => {
      const lines = [
        { text: "✓ Success" },
        { text: "✗ Error" },
        { text: "→ Arrow" },
        { text: "🚀 Rocket" },
      ];

      exportTerminalOutput(lines);

      expect(clickSpy).toHaveBeenCalled();
    });
  });

  describe("Blob Creation", () => {
    it("should create blob with correct content type", () => {
      const lines = [{ text: "test output" }];

      exportTerminalOutput(lines);

      const blobArg = (global.URL.createObjectURL as jest.Mock).mock.calls[0][0];
      expect(blobArg).toBeInstanceOf(Blob);
      expect(blobArg.type).toBe("text/plain");
    });

    it("should create object URL from blob", () => {
      const lines = [{ text: "test output" }];
      exportTerminalOutput(lines);

      expect(global.URL.createObjectURL).toHaveBeenCalled();
      expect(mockAnchor.href).toBe("blob:mock-url");
    });

    it("should revoke object URL after download", () => {
      const lines = [{ text: "test output" }];
      exportTerminalOutput(lines);

      expect(global.URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
    });
  });
});

describe("exportTerraformPlan", () => {
  let createElementSpy: jest.SpyInstance;
  let appendChildSpy: jest.SpyInstance;
  let removeChildSpy: jest.SpyInstance;
  let clickSpy: jest.SpyInstance;
  let mockAnchor: HTMLAnchorElement;

  beforeEach(() => {
    mockAnchor = document.createElement("a");
    clickSpy = jest.spyOn(mockAnchor, "click").mockImplementation();

    createElementSpy = jest
      .spyOn(document, "createElement")
      .mockReturnValue(mockAnchor);
    appendChildSpy = jest
      .spyOn(document.body, "appendChild")
      .mockImplementation();
    removeChildSpy = jest
      .spyOn(document.body, "removeChild")
      .mockImplementation();

    global.URL.createObjectURL = jest.fn(() => "blob:mock-url");
    global.URL.revokeObjectURL = jest.fn();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  describe("Basic Functionality", () => {
    it("should export code with default filename", () => {
      const code = 'resource "aws_instance" "example" {}';

      exportTerraformPlan(code);

      expect(createElementSpy).toHaveBeenCalledWith("a");
      expect(mockAnchor.download).toBe("main.tf");
      expect(mockAnchor.href).toBe("blob:mock-url");
      expect(clickSpy).toHaveBeenCalled();
    });

    it("should export code with custom filename", () => {
      const code = 'resource "aws_s3_bucket" "bucket" {}';
      const filename = "variables.tf";

      exportTerraformPlan(code, filename);

      expect(mockAnchor.download).toBe(filename);
    });

    it("should handle empty code", () => {
      exportTerraformPlan("");

      expect(clickSpy).toHaveBeenCalled();
      expect(mockAnchor.download).toBe("main.tf");
    });

    it("should handle multiline code", () => {
      const code = `resource "aws_instance" "web" {
  ami           = "ami-12345678"
  instance_type = "t2.micro"
  
  tags = {
    Name = "WebServer"
  }
}`;

      exportTerraformPlan(code);

      expect(clickSpy).toHaveBeenCalled();
    });
  });

  describe("Terraform Code Formats", () => {
    it("should handle HCL syntax", () => {
      const code = `
terraform {
  required_version = ">= 1.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}`;

      exportTerraformPlan(code);

      expect(clickSpy).toHaveBeenCalled();
    });

    it("should handle variables", () => {
      const code = `
variable "region" {
  type        = string
  default     = "us-east-1"
  description = "AWS region"
}`;

      exportTerraformPlan(code);

      expect(clickSpy).toHaveBeenCalled();
    });

    it("should handle outputs", () => {
      const code = `
output "instance_id" {
  value       = aws_instance.web.id
  description = "EC2 instance ID"
}`;

      exportTerraformPlan(code);

      expect(clickSpy).toHaveBeenCalled();
    });
  });

  describe("Blob Creation", () => {
    it("should create blob with correct content type", () => {
      exportTerraformPlan('resource "aws_vpc" "main" {}');

      const blobArg = (global.URL.createObjectURL as jest.Mock).mock.calls[0][0];
      expect(blobArg).toBeInstanceOf(Blob);
      expect(blobArg.type).toBe("text/plain");
    });
  });
});

describe("downloadTextFile", () => {
  let createElementSpy: jest.SpyInstance;
  let appendChildSpy: jest.SpyInstance;
  let removeChildSpy: jest.SpyInstance;
  let clickSpy: jest.SpyInstance;
  let mockAnchor: HTMLAnchorElement;

  beforeEach(() => {
    mockAnchor = document.createElement("a");
    clickSpy = jest.spyOn(mockAnchor, "click").mockImplementation();

    createElementSpy = jest
      .spyOn(document, "createElement")
      .mockReturnValue(mockAnchor);
    appendChildSpy = jest
      .spyOn(document.body, "appendChild")
      .mockImplementation();
    removeChildSpy = jest
      .spyOn(document.body, "removeChild")
      .mockImplementation();

    global.URL.createObjectURL = jest.fn(() => "blob:mock-url");
    global.URL.revokeObjectURL = jest.fn();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("should download text file", () => {
    downloadTextFile("test content", "test.txt");

    expect(createElementSpy).toHaveBeenCalledWith("a");
    expect(mockAnchor.download).toBe("test.txt");
    expect(clickSpy).toHaveBeenCalled();
  });

  it("should use custom mime type", () => {
    downloadTextFile('{"key": "value"}', "data.json", "application/json");

    const blobArg = (global.URL.createObjectURL as jest.Mock).mock.calls[0][0];
    expect(blobArg).toBeInstanceOf(Blob);
    expect(blobArg.type).toBe("application/json");
  });

  it("should default to text/plain mime type", () => {
    downloadTextFile("plain text", "file.txt");

    const blobArg = (global.URL.createObjectURL as jest.Mock).mock.calls[0][0];
    expect(blobArg).toBeInstanceOf(Blob);
    expect(blobArg.type).toBe("text/plain");
  });
});
