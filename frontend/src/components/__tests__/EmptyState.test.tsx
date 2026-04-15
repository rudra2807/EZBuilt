/**
 * Tests for EmptyState components
 * 
 * Comprehensive test suite covering:
 * - TerminalEmptyState component
 * - ConnectionEmptyState component
 */

import { render, screen, fireEvent } from '@testing-library/react';
import { TerminalEmptyState, ConnectionEmptyState } from '../EmptyState';

describe('TerminalEmptyState', () => {
    describe('Basic Rendering', () => {
        it('should render with default message', () => {
            render(<TerminalEmptyState />);

            expect(screen.getByText('No output yet')).toBeInTheDocument();
        });

        it('should render with default hint', () => {
            render(<TerminalEmptyState />);

            expect(screen.getByText('Start a preview or deployment to see terraform output here')).toBeInTheDocument();
        });

        it('should render custom message', () => {
            render(<TerminalEmptyState message="Custom message" />);

            expect(screen.getByText('Custom message')).toBeInTheDocument();
        });

        it('should render custom hint', () => {
            render(<TerminalEmptyState hint="Custom hint text" />);

            expect(screen.getByText('Custom hint text')).toBeInTheDocument();
        });

        it('should render terminal icon', () => {
            const { container } = render(<TerminalEmptyState />);

            expect(container.textContent).toContain('💻');
        });
    });

    describe('Layout', () => {
        it('should have centered layout', () => {
            const { container } = render(<TerminalEmptyState />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('flex');
            expect(wrapper).toHaveClass('flex-col');
            expect(wrapper).toHaveClass('items-center');
            expect(wrapper).toHaveClass('justify-center');
        });

        it('should have fixed height', () => {
            const { container } = render(<TerminalEmptyState />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('h-64');
        });

        it('should apply custom className', () => {
            const { container } = render(
                <TerminalEmptyState className="custom-terminal" />
            );

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('custom-terminal');
        });
    });

    describe('Styling', () => {
        it('should have correct message styling', () => {
            render(<TerminalEmptyState />);

            const message = screen.getByText('No output yet');
            expect(message.tagName).toBe('P');
            expect(message).toHaveClass('text-sm');
            expect(message).toHaveClass('font-medium');
            expect(message).toHaveClass('text-slate-300');
        });

        it('should have correct hint styling', () => {
            render(<TerminalEmptyState />);

            const hint = screen.getByText('Start a preview or deployment to see terraform output here');
            expect(hint.tagName).toBe('P');
            expect(hint).toHaveClass('text-xs');
            expect(hint).toHaveClass('text-slate-500');
        });

        it('should have correct icon styling', () => {
            const { container } = render(<TerminalEmptyState />);

            const icon = container.querySelector('.text-4xl');
            expect(icon).toBeInTheDocument();
            expect(icon).toHaveClass('opacity-40');
        });
    });

    describe('Edge Cases', () => {
        it('should handle empty message', () => {
            render(<TerminalEmptyState message="" />);

            const message = screen.queryByText('No output yet');
            expect(message).not.toBeInTheDocument();
        });

        it('should handle empty hint', () => {
            render(<TerminalEmptyState hint="" />);

            const hint = screen.queryByText('Start a preview or deployment to see terraform output here');
            expect(hint).not.toBeInTheDocument();
        });

        it('should handle both custom message and hint', () => {
            render(
                <TerminalEmptyState
                    message="Custom message"
                    hint="Custom hint"
                />
            );

            expect(screen.getByText('Custom message')).toBeInTheDocument();
            expect(screen.getByText('Custom hint')).toBeInTheDocument();
        });
    });
});

describe('ConnectionEmptyState', () => {
    describe('Basic Rendering', () => {
        it('should render warning message', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            expect(screen.getByText('No AWS connections found')).toBeInTheDocument();
        });

        it('should render description', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            expect(screen.getByText('Connect your AWS account to preview and deploy infrastructure changes')).toBeInTheDocument();
        });

        it('should render connect button', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            expect(screen.getByText('Connect AWS Account →')).toBeInTheDocument();
        });

        it('should render warning icon', () => {
            const { container } = render(<ConnectionEmptyState onConnect={jest.fn()} />);

            expect(container.textContent).toContain('⚠️');
        });
    });

    describe('Connect Button', () => {
        it('should call onConnect when button is clicked', () => {
            const onConnect = jest.fn();
            render(<ConnectionEmptyState onConnect={onConnect} />);

            const button = screen.getByText('Connect AWS Account →');
            fireEvent.click(button);

            expect(onConnect).toHaveBeenCalledTimes(1);
        });

        it('should be a button element', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const button = screen.getByText('Connect AWS Account →');
            expect(button.tagName).toBe('BUTTON');
        });

        it('should have correct button styling', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const button = screen.getByText('Connect AWS Account →');
            expect(button).toHaveClass('text-xs');
            expect(button).toHaveClass('text-amber-400');
            expect(button).toHaveClass('underline');
            expect(button).toHaveClass('font-medium');
        });
    });

    describe('Warning Styling', () => {
        it('should have warning border and background', () => {
            const { container } = render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('rounded-lg');
            expect(wrapper).toHaveClass('border');
            expect(wrapper).toHaveClass('border-amber-500/30');
            expect(wrapper).toHaveClass('bg-amber-500/10');
        });

        it('should have correct title styling', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const title = screen.getByText('No AWS connections found');
            expect(title.tagName).toBe('P');
            expect(title).toHaveClass('text-sm');
            expect(title).toHaveClass('font-medium');
            expect(title).toHaveClass('text-amber-200');
        });

        it('should have correct description styling', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const description = screen.getByText('Connect your AWS account to preview and deploy infrastructure changes');
            expect(description.tagName).toBe('P');
            expect(description).toHaveClass('text-xs');
            expect(description).toHaveClass('text-amber-300/80');
        });
    });

    describe('Layout', () => {
        it('should have flex layout', () => {
            const { container } = render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const innerWrapper = container.querySelector('.flex.items-start');
            expect(innerWrapper).toBeInTheDocument();
        });

        it('should have icon and content side by side', () => {
            const { container } = render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const icon = container.querySelector('.text-2xl');
            const content = container.querySelector('.flex-1');

            expect(icon).toBeInTheDocument();
            expect(content).toBeInTheDocument();
        });
    });

    describe('Accessibility', () => {
        it('should have button role for connect action', () => {
            render(<ConnectionEmptyState onConnect={jest.fn()} />);

            const button = screen.getByText('Connect AWS Account →');
            expect(button.tagName).toBe('BUTTON');
        });

        it('should be keyboard accessible', () => {
            const onConnect = jest.fn();
            render(<ConnectionEmptyState onConnect={onConnect} />);

            const button = screen.getByText('Connect AWS Account →');
            button.focus();

            expect(document.activeElement).toBe(button);
        });
    });

    describe('Edge Cases', () => {
        it('should handle multiple clicks', () => {
            const onConnect = jest.fn();
            render(<ConnectionEmptyState onConnect={onConnect} />);

            const button = screen.getByText('Connect AWS Account →');
            fireEvent.click(button);
            fireEvent.click(button);
            fireEvent.click(button);

            expect(onConnect).toHaveBeenCalledTimes(3);
        });

        it('should not break with undefined onConnect', () => {
            expect(() => {
                render(<ConnectionEmptyState onConnect={undefined as unknown as () => void} />);
            }).not.toThrow();
        });
    });
});
