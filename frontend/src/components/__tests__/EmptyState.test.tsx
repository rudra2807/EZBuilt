/**
 * Tests for EmptyState components
 * 
 * Comprehensive test suite covering:
 * - EmptyState component
 * - TerminalEmptyState component
 * - ConnectionEmptyState component
 * - Props and customization
 * - Action buttons
 */

import { render, screen, fireEvent } from '@testing-library/react';
import { EmptyState, TerminalEmptyState, ConnectionEmptyState } from '../EmptyState';

describe('EmptyState', () => {
    const defaultProps = {
        title: 'No Data',
        description: 'There is no data to display',
    };

    describe('Basic Rendering', () => {
        it('should render title and description', () => {
            render(<EmptyState {...defaultProps} />);

            expect(screen.getByText('No Data')).toBeInTheDocument();
            expect(screen.getByText('There is no data to display')).toBeInTheDocument();
        });

        it('should render default icon', () => {
            const { container } = render(<EmptyState {...defaultProps} />);

            expect(container.textContent).toContain('📋');
        });

        it('should render custom icon', () => {
            const { container } = render(
                <EmptyState {...defaultProps} icon="🚀" />
            );

            expect(container.textContent).toContain('🚀');
        });

        it('should have centered layout', () => {
            const { container } = render(<EmptyState {...defaultProps} />);

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('flex');
            expect(wrapper).toHaveClass('flex-col');
            expect(wrapper).toHaveClass('items-center');
            expect(wrapper).toHaveClass('justify-center');
            expect(wrapper).toHaveClass('text-center');
        });
    });

    describe('Action Button', () => {
        it('should not render action button when not provided', () => {
            render(<EmptyState {...defaultProps} />);

            expect(screen.queryByRole('button')).not.toBeInTheDocument();
        });

        it('should render action button when provided', () => {
            const action = {
                label: 'Create New',
                onClick: jest.fn(),
            };

            render(<EmptyState {...defaultProps} action={action} />);

            expect(screen.getByRole('button', { name: 'Create New' })).toBeInTheDocument();
        });

        it('should call onClick when action button is clicked', () => {
            const onClick = jest.fn();
            const action = {
                label: 'Create New',
                onClick,
            };

            render(<EmptyState {...defaultProps} action={action} />);

            const button = screen.getByRole('button', { name: 'Create New' });
            fireEvent.click(button);

            expect(onClick).toHaveBeenCalledTimes(1);
        });

        it('should have correct button styling', () => {
            const action = {
                label: 'Create New',
                onClick: jest.fn(),
            };

            render(<EmptyState {...defaultProps} action={action} />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('rounded-xl');
            expect(button).toHaveClass('bg-indigo-500');
            expect(button).toHaveClass('text-white');
        });
    });

    describe('Custom Styling', () => {
        it('should apply custom className', () => {
            const { container } = render(
                <EmptyState {...defaultProps} className="custom-class" />
            );

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('custom-class');
        });

        it('should merge custom className with default classes', () => {
            const { container } = render(
                <EmptyState {...defaultProps} className="my-custom" />
            );

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('my-custom');
            expect(wrapper).toHaveClass('flex');
            expect(wrapper).toHaveClass('flex-col');
        });
    });

    describe('Content Styling', () => {
        it('should have correct title styling', () => {
            render(<EmptyState {...defaultProps} />);

            const title = screen.getByText('No Data');
            expect(title.tagName).toBe('H3');
            expect(title).toHaveClass('text-lg');
            expect(title).toHaveClass('font-semibold');
            expect(title).toHaveClass('text-slate-200');
        });

        it('should have correct description styling', () => {
            render(<EmptyState {...defaultProps} />);

            const description = screen.getByText('There is no data to display');
            expect(description.tagName).toBe('P');
            expect(description).toHaveClass('text-sm');
            expect(description).toHaveClass('text-slate-400');
            expect(description).toHaveClass('max-w-md');
        });

        it('should have correct icon styling', () => {
            const { container } = render(<EmptyState {...defaultProps} />);

            const icon = container.querySelector('.text-5xl');
            expect(icon).toBeInTheDocument();
            expect(icon).toHaveClass('opacity-50');
        });
    });

    describe('Edge Cases', () => {
        it('should handle long title', () => {
            const longTitle = 'This is a very long title that might wrap to multiple lines';
            render(<EmptyState title={longTitle} description="Description" />);

            expect(screen.getByText(longTitle)).toBeInTheDocument();
        });

        it('should handle long description', () => {
            const longDescription = 'This is a very long description that provides detailed information about why there is no data and what the user should do next to resolve this situation.';
            render(<EmptyState title="Title" description={longDescription} />);

            expect(screen.getByText(longDescription)).toBeInTheDocument();
        });

        it('should handle empty strings', () => {
            render(<EmptyState title="" description="" />);

            expect(screen.queryByRole('heading')).toBeInTheDocument();
        });
    });
});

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
                render(<ConnectionEmptyState onConnect={undefined as any} />);
            }).not.toThrow();
        });
    });
});

describe('Empty State Components Integration', () => {
    it('should render all three components without conflicts', () => {
        const { container } = render(
            <>
                <EmptyState title="Empty" description="No data" />
                <TerminalEmptyState />
                <ConnectionEmptyState onConnect={jest.fn()} />
            </>
        );

        expect(screen.getByText('Empty')).toBeInTheDocument();
        expect(screen.getByText('No output yet')).toBeInTheDocument();
        expect(screen.getByText('No AWS connections found')).toBeInTheDocument();
    });

    it('should have distinct styling for each component', () => {
        const { container } = render(
            <>
                <EmptyState title="Empty" description="No data" />
                <TerminalEmptyState />
                <ConnectionEmptyState onConnect={jest.fn()} />
            </>
        );

        // EmptyState has general styling
        expect(screen.getByText('Empty')).toHaveClass('text-slate-200');

        // TerminalEmptyState has terminal-specific styling
        expect(screen.getByText('No output yet')).toHaveClass('text-slate-300');

        // ConnectionEmptyState has warning styling
        expect(screen.getByText('No AWS connections found')).toHaveClass('text-amber-200');
    });
});
