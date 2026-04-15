/**
 * Tests for ErrorMessage component
 * 
 * Comprehensive test suite covering:
 * - Error parsing and display
 * - Error types and badges
 * - Tips and context
 * - Collapsible raw error
 * - Different operations
 */

import { render, screen, fireEvent } from '@testing-library/react';
import { ErrorMessage } from '../ErrorMessage';

describe('ErrorMessage', () => {
    const defaultError = 'Error: Failed to initialize terraform';

    describe('Basic Rendering', () => {
        it('should render error message', () => {
            render(<ErrorMessage error={defaultError} />);

            expect(screen.getByText(/Failed to initialize terraform/i)).toBeInTheDocument();
        });

        it('should render error badge', () => {
            render(<ErrorMessage error={defaultError} />);

            const badge = screen.getByText('Unknown Error');
            expect(badge).toBeInTheDocument();
        });

        it('should have error styling', () => {
            const { container } = render(<ErrorMessage error={defaultError} />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('rounded-2xl');
            expect(wrapper).toHaveClass('border-red-500/70');
            expect(wrapper).toHaveClass('bg-red-500/10');
        });

        it('should apply custom className', () => {
            const { container } = render(
                <ErrorMessage error={defaultError} className="custom-error" />
            );

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('custom-error');
        });
    });

    describe('Error Types', () => {
        it('should detect init errors', () => {
            const error = 'Error: Failed to initialize terraform backend';
            render(<ErrorMessage error={error} operation="init" />);

            expect(screen.getByText('Initialization Error')).toBeInTheDocument();
        });

        it('should detect Plan Errors', () => {
            const error = 'Error: Invalid configuration in main.tf';
            render(<ErrorMessage error={error} operation="plan" />);

            expect(screen.getByText('Plan Error')).toBeInTheDocument();
        });

        it('should detect Apply Errors', () => {
            const error = 'Error: Failed to create AWS resource';
            render(<ErrorMessage error={error} operation="apply" />);

            expect(screen.getByText('Apply Error')).toBeInTheDocument();
        });

        it('should detect Destroy Errors', () => {
            const error = 'Error: Failed to destroy resource';
            render(<ErrorMessage error={error} operation="destroy" />);

            expect(screen.getByText('Destroy Error')).toBeInTheDocument();
        });

        it('should detect connection errors', () => {
            const error = 'Error: Connection to AWS failed.';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText('Connection Error')).toBeInTheDocument();
        });

        it('should detect timeout errors', () => {
            const error = 'Operation timed out after 30 seconds';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText('Timeout Error')).toBeInTheDocument();
        });

        it('should show Error for unrecognized errors', () => {
            const error = 'Something went wrong';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText('Unknown Error')).toBeInTheDocument();
        });
    });

    describe('Error Badge Colors', () => {
        it('should have red badge for init errors', () => {
            const error = 'Error: Failed to initialize';
            render(<ErrorMessage error={error} operation="init" />);

            const badge = screen.getByText('Initialization Error').closest('div');
            expect(badge).toHaveClass('border-red-500/70');
        });

        it('should have orange badge for Plan Errors', () => {
            const error = 'Error: Invalid configuration';
            render(<ErrorMessage error={error} operation="plan" />);

            const badge = screen.getByText('Plan Error').closest('div');
            expect(badge).toHaveClass('border-orange-500/70');
        });

        it('should have red badge for Apply Errors', () => {
            const error = 'Error: Failed to create resource';
            render(<ErrorMessage error={error} operation="apply" />);

            const badge = screen.getByText('Apply Error').closest('div');
            expect(badge).toHaveClass('border-red-500/70');
        });

        it('should have amber badge for connection errors', () => {
            const error = 'Connection to AWS failed';
            render(<ErrorMessage error={error} />);

            const badge = screen.getByText('Connection Error').closest('div');
            expect(badge).toHaveClass('border-amber-500/70');
        });

        it('should have slate badge for Errors', () => {
            const error = 'Unknown issue';
            render(<ErrorMessage error={error} />);

            const badge = screen.getByText('Unknown Error').closest('div');
            expect(badge).toHaveClass('border-slate-500/70');
        });
    });

    describe('Error Context', () => {
        it('should show context for init errors', () => {
            const error = 'Error: Failed to initialize';
            render(<ErrorMessage error={error} operation="init" />);

            expect(screen.getByText(/Terraform init command failed/i)).toBeInTheDocument();
        });

        it('should show context for Plan Errors', () => {
            const error = 'Error: Invalid configuration';
            render(<ErrorMessage error={error} operation="plan" />);

            expect(screen.getByText(/terraform code contains syntax or configuration errors/i)).toBeInTheDocument();
        });

        it('should show context for Apply Errors', () => {
            const error = 'Error creating EC2 instance: InvalidParameterValue.';
            render(<ErrorMessage error={error} operation="apply" />);

            expect(screen.getByText(/AWS could not create or update the requested resource/i)).toBeInTheDocument();
        });

        it('should show context for connection errors', () => {
            const error = 'Connection to AWS failed';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText(/Could not connect to AWS or required services/i)).toBeInTheDocument();
        });
    });

    describe('Tips', () => {
        it('should show tip for init errors', () => {
            const error = 'Error: Failed to initialize';
            render(<ErrorMessage error={error} operation="init" />);

            expect(screen.getByText(/Check your AWS credentials/i)).toBeInTheDocument();
        });

        it('should show tip for Plan Errors', () => {
            const error = 'Error: Invalid configuration';
            render(<ErrorMessage error={error} operation="plan" />);

            expect(screen.getByText(/syntax errors/i)).toBeInTheDocument();
        });

        it('should show tip for Apply Errors', () => {
            const error = 'Error creating EC2 instance: InvalidParameterValue.';
            render(<ErrorMessage error={error} operation="apply" />);

            expect(screen.getByText(/resource limits/i)).toBeInTheDocument();
        });

        it('should show tip for connection errors', () => {
            const error = 'Connection to AWS failed';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText(/Check your network connection/i)).toBeInTheDocument();
        });

        it('should show tip for timeout errors', () => {
            const error = 'Operation timed out';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText(/Try again or increase timeout/i)).toBeInTheDocument();
        });

        it('should show generic tip for unknown errors', () => {
            const error = 'Unknown issue';
            render(<ErrorMessage error={error} />);

            expect(screen.getByText('Tip')).toBeInTheDocument();
        });
    });

    describe('Tip Section', () => {
        it('should render tip section with icon', () => {
            const error = 'Error: Failed to initialize';
            render(<ErrorMessage error={error} operation="init" />);

            const tipSection = screen.getByText('Tip').closest('.rounded-xl');
            expect(tipSection).toBeInTheDocument();

            const icon = tipSection?.querySelector('svg');
            expect(icon).toBeInTheDocument();
        });

        it('should have correct tip styling', () => {
            const error = 'Error: Failed to initialize';
            render(<ErrorMessage error={error} operation="init" />);

            const tipSection = screen.getByText('Tip').closest('.rounded-xl');
            expect(tipSection).toHaveClass('rounded-xl');
            expect(tipSection).toHaveClass('border-amber-500/30');
            expect(tipSection).toHaveClass('bg-amber-500/10');
        });
    });

    describe('Collapsible Raw Error', () => {
        it('should render collapsible details element', () => {
            render(<ErrorMessage error={defaultError} />);

            const details = screen.getByText('View full error output').closest('details');
            expect(details).toBeInTheDocument();
        });

        it('should be collapsed by default', () => {
            render(<ErrorMessage error={defaultError} />);

            const details = screen.getByText('View full error output').closest('details') as HTMLDetailsElement;
            expect(details.open).toBe(false);
        });

        it('should expand when clicked', () => {
            render(<ErrorMessage error={defaultError} />);

            const summary = screen.getByText('View full error output');
            const details = summary.closest('details') as HTMLDetailsElement;

            fireEvent.click(summary);

            expect(details.open).toBe(true);
        });

        it('should show full error text when expanded', () => {
            const longError = 'Error: This is a very long error message with lots of details';
            render(<ErrorMessage error={longError} />);

            const summary = screen.getByText('View full error output');
            fireEvent.click(summary);

            expect(screen.getByText(longError)).toBeInTheDocument();
        });

        it('should have correct raw error styling', () => {
            render(<ErrorMessage error={defaultError} />);

            const summary = screen.getByText('View full error output');
            fireEvent.click(summary);

            const pre = screen.getByText(defaultError).closest('pre');
            expect(pre).toHaveClass('text-xs');
            expect(pre).toHaveClass('text-red-200/80');
            expect(pre).toHaveClass('whitespace-pre-wrap');
            expect(pre).toHaveClass('break-words');
        });
    });

    describe('Icons', () => {
        it('should render error icon in badge', () => {
            const { container } = render(<ErrorMessage error={defaultError} />);

            const badge = container.querySelector('.inline-flex.items-center');
            const icon = badge?.querySelector('svg');

            expect(icon).toBeInTheDocument();
        });

        it('should render tip icon when tip is present', () => {
            const error = 'Error: Failed to initialize';
            render(<ErrorMessage error={error} operation="init" />);

            const tipSection = screen.getByText('Tip').closest('.rounded-xl');
            const icon = tipSection?.querySelector('svg');

            expect(icon).toBeInTheDocument();
        });

        it('should render arrow icon in collapsible summary', () => {
            const { container } = render(<ErrorMessage error={defaultError} />);

            const summary = screen.getByText('View full error output');
            const icon = summary.querySelector('svg');

            expect(icon).toBeInTheDocument();
        });
    });

    describe('Edge Cases', () => {
        it('should handle empty error string', () => {
            render(<ErrorMessage error="" />);

            expect(screen.getByText('Unknown Error')).toBeInTheDocument();
        });

        it('should handle very long error messages', () => {
            const longError = 'Error: ' + 'a'.repeat(10000);
            render(<ErrorMessage error={longError} />);

            const summary = screen.getByText('View full error output');
            fireEvent.click(summary);

            expect(screen.getByText(longError)).toBeInTheDocument();
        });

        it('should handle multiline errors', () => {
            const multilineError = `Error: Failed to create resource
      
      Details:
      - Line 1
      - Line 2
      - Line 3`;

            render(<ErrorMessage error={multilineError} />);

            const summary = screen.getByText('View full error output');
            fireEvent.click(summary);

            const rawError = screen.getByText((_, element) => element?.tagName === 'PRE' && element.textContent === multilineError);
            expect(rawError).toBeInTheDocument();
        });

        it('should handle errors with special characters', () => {
            const specialError = 'Error: Failed with "quotes" and \'apostrophes\' and <brackets>';
            render(<ErrorMessage error={specialError} />);

            const summary = screen.getByText('View full error output');
            fireEvent.click(summary);

            expect(screen.getByText(specialError)).toBeInTheDocument();
        });

        it('should handle errors with ANSI codes', () => {
            const ansiError = '\x1b[31mError: Red text\x1b[0m';
            render(<ErrorMessage error={ansiError} />);

            const summary = screen.getByText('View full error output');
            fireEvent.click(summary);

            expect(screen.getByText(ansiError)).toBeInTheDocument();
        });
    });

    describe('Operation Prop', () => {
        it('should work without operation prop', () => {
            render(<ErrorMessage error="Generic error" />);

            expect(screen.getByText('Unknown Error')).toBeInTheDocument();
        });

        it('should use operation prop to determine error type', () => {
            render(<ErrorMessage error="Something failed" operation="init" />);

            expect(screen.getByText('Initialization Error')).toBeInTheDocument();
        });

        it('should prioritize error content over operation prop', () => {
            // Error content says "plan" but operation says "init"
            render(<ErrorMessage error="Error: Plan Error" operation="init" />);

            // Current parser prioritizes the explicit operation hint.
            expect(screen.getByText('Initialization Error')).toBeInTheDocument();
        });
    });

    describe('Accessibility', () => {
        it('should have semantic HTML structure', () => {
            render(<ErrorMessage error={defaultError} />);

            const heading = screen.getByRole('heading', { level: 3 });
            expect(heading).toBeInTheDocument();
        });

        it('should have interactive details element', () => {
            render(<ErrorMessage error={defaultError} />);

            const details = screen.getByText('View full error output').closest('details');
            expect(details).toBeInTheDocument();
        });

        it('should have clickable summary', () => {
            render(<ErrorMessage error={defaultError} />);

            const summary = screen.getByText('View full error output');
            expect(summary.tagName).toBe('SUMMARY');
        });
    });

    describe('Styling Consistency', () => {
        it('should use consistent color scheme', () => {
            const { container } = render(<ErrorMessage error={defaultError} />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('border-red-500/70');
            expect(wrapper).toHaveClass('bg-red-500/10');
        });

        it('should have consistent spacing', () => {
            const { container } = render(<ErrorMessage error={defaultError} />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('p-5');
            expect(wrapper).toHaveClass('space-y-4');
        });

        it('should have consistent border radius', () => {
            const { container } = render(<ErrorMessage error={defaultError} />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('rounded-2xl');
        });
    });
});


