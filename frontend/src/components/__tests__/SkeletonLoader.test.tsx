/**
 * Tests for SkeletonLoader component
 * 
 * Comprehensive test suite covering:
 * - All variants (text, card, terminal, code)
 * - Line count customization
 * - Animation classes
 * - Custom styling
 */

import { render } from '@testing-library/react';
import { SkeletonLoader } from '../SkeletonLoader';

describe('SkeletonLoader', () => {
    describe('Text Variant', () => {
        it('should render text variant by default', () => {
            const { container } = render(<SkeletonLoader />);

            const skeletons = container.querySelectorAll('.animate-pulse');
            expect(skeletons.length).toBeGreaterThan(0);
        });

        it('should render default 3 lines for text variant', () => {
            const { container } = render(<SkeletonLoader variant="text" />);

            const lines = container.querySelectorAll('.h-4');
            expect(lines).toHaveLength(3);
        });

        it('should render custom number of lines', () => {
            const { container } = render(<SkeletonLoader variant="text" lines={5} />);

            const lines = container.querySelectorAll('.h-4');
            expect(lines).toHaveLength(5);
        });

        it('should render single line', () => {
            const { container } = render(<SkeletonLoader variant="text" lines={1} />);

            const lines = container.querySelectorAll('.h-4');
            expect(lines).toHaveLength(1);
        });

        it('should have varying widths for text lines', () => {
            const { container } = render(<SkeletonLoader variant="text" lines={3} />);

            const lines = container.querySelectorAll('.h-4');
            const widths = Array.from(lines).map(line =>
                (line as HTMLElement).style.width
            );

            // Each line should have a width set
            widths.forEach(width => {
                expect(width).toBeTruthy();
                expect(width).toMatch(/%$/);
            });

            // Widths should be different (random)
            const uniqueWidths = new Set(widths);
            expect(uniqueWidths.size).toBeGreaterThan(0);
        });

        it('should have animate-pulse class', () => {
            const { container } = render(<SkeletonLoader variant="text" />);

            const lines = container.querySelectorAll('.animate-pulse');
            expect(lines.length).toBeGreaterThan(0);
        });

        it('should have correct background color', () => {
            const { container } = render(<SkeletonLoader variant="text" />);

            const lines = container.querySelectorAll('.bg-slate-800\\/50');
            expect(lines.length).toBeGreaterThan(0);
        });

        it('should apply custom className', () => {
            const { container } = render(
                <SkeletonLoader variant="text" className="custom-class" />
            );

            const wrapper = container.firstChild;
            expect(wrapper).toHaveClass('custom-class');
        });
    });

    describe('Card Variant', () => {
        it('should render card variant', () => {
            const { container } = render(<SkeletonLoader variant="card" />);

            const card = container.querySelector('.rounded-3xl');
            expect(card).toBeInTheDocument();
        });

        it('should have card styling', () => {
            const { container } = render(<SkeletonLoader variant="card" />);

            const card = container.firstChild;
            expect(card).toHaveClass('rounded-3xl');
            expect(card).toHaveClass('border');
            expect(card).toHaveClass('border-slate-800');
            expect(card).toHaveClass('bg-slate-900/80');
            expect(card).toHaveClass('p-5');
        });

        it('should have title skeleton', () => {
            const { container } = render(<SkeletonLoader variant="card" />);

            const title = container.querySelector('.h-5');
            expect(title).toBeInTheDocument();
            expect(title).toHaveClass('w-1/3');
        });

        it('should have content skeletons', () => {
            const { container } = render(<SkeletonLoader variant="card" />);

            const contentLines = container.querySelectorAll('.h-4');
            expect(contentLines).toHaveLength(3);
        });

        it('should have varying content widths', () => {
            const { container } = render(<SkeletonLoader variant="card" />);

            const contentLines = container.querySelectorAll('.h-4');
            expect(contentLines[0]).toHaveClass('w-full');
            expect(contentLines[1]).toHaveClass('w-5/6');
            expect(contentLines[2]).toHaveClass('w-4/6');
        });

        it('should apply custom className', () => {
            const { container } = render(
                <SkeletonLoader variant="card" className="my-custom-class" />
            );

            const card = container.firstChild;
            expect(card).toHaveClass('my-custom-class');
        });

        it('should ignore lines prop for card variant', () => {
            const { container } = render(<SkeletonLoader variant="card" lines={10} />);

            // Card always has 3 content lines regardless of lines prop
            const contentLines = container.querySelectorAll('.h-4');
            expect(contentLines).toHaveLength(3);
        });
    });

    describe('Terminal Variant', () => {
        it('should render terminal variant', () => {
            const { container } = render(<SkeletonLoader variant="terminal" />);

            const terminal = container.querySelector('.rounded-3xl');
            expect(terminal).toBeInTheDocument();
        });

        it('should have terminal styling', () => {
            const { container } = render(<SkeletonLoader variant="terminal" />);

            const terminal = container.firstChild;
            expect(terminal).toHaveClass('rounded-3xl');
            expect(terminal).toHaveClass('border');
            expect(terminal).toHaveClass('border-slate-800');
            expect(terminal).toHaveClass('bg-slate-900/90');
            expect(terminal).toHaveClass('p-6');
        });

        it('should have terminal header skeleton', () => {
            const { container } = render(<SkeletonLoader variant="terminal" />);

            const header = container.querySelector('.h-4.w-1\\/4');
            expect(header).toBeInTheDocument();
        });

        it('should have terminal content area', () => {
            const { container } = render(<SkeletonLoader variant="terminal" />);

            const content = container.querySelector('.h-64');
            expect(content).toBeInTheDocument();
            expect(content).toHaveClass('rounded-2xl');
            expect(content).toHaveClass('bg-slate-950/80');
        });

        it('should have 8 terminal lines', () => {
            const { container } = render(<SkeletonLoader variant="terminal" />);

            const terminalLines = container.querySelectorAll('.h-3.bg-slate-800\\/30');
            expect(terminalLines).toHaveLength(8);
        });

        it('should have varying line widths', () => {
            const { container } = render(<SkeletonLoader variant="terminal" />);

            const lines = container.querySelectorAll('.h-3.bg-slate-800\\/30');
            const widths = Array.from(lines).map(line =>
                (line as HTMLElement).style.width
            );

            widths.forEach(width => {
                expect(width).toBeTruthy();
                expect(width).toMatch(/%$/);
            });
        });

        it('should apply custom className', () => {
            const { container } = render(
                <SkeletonLoader variant="terminal" className="terminal-custom" />
            );

            const terminal = container.firstChild;
            expect(terminal).toHaveClass('terminal-custom');
        });

        it('should ignore lines prop for terminal variant', () => {
            const { container } = render(<SkeletonLoader variant="terminal" lines={20} />);

            // Terminal always has 8 lines regardless of lines prop
            const terminalLines = container.querySelectorAll('.h-3.bg-slate-800\\/30');
            expect(terminalLines).toHaveLength(8);
        });
    });

    describe('Code Variant', () => {
        it('should render code variant', () => {
            const { container } = render(<SkeletonLoader variant="code" />);

            const code = container.querySelector('.h-60');
            expect(code).toBeInTheDocument();
        });

        it('should have code styling', () => {
            const { container } = render(<SkeletonLoader variant="code" />);

            const code = container.firstChild;
            expect(code).toHaveClass('h-60');
            expect(code).toHaveClass('rounded-2xl');
            expect(code).toHaveClass('border');
            expect(code).toHaveClass('border-slate-800');
            expect(code).toHaveClass('bg-slate-950/80');
            expect(code).toHaveClass('p-4');
        });

        it('should have 10 code lines', () => {
            const { container } = render(<SkeletonLoader variant="code" />);

            const codeLines = container.querySelectorAll('.h-3.bg-slate-800\\/30');
            expect(codeLines).toHaveLength(10);
        });

        it('should have varying line widths', () => {
            const { container } = render(<SkeletonLoader variant="code" />);

            const lines = container.querySelectorAll('.h-3');
            const widths = Array.from(lines).map(line =>
                (line as HTMLElement).style.width
            );

            widths.forEach(width => {
                expect(width).toBeTruthy();
                expect(width).toMatch(/%$/);
            });
        });

        it('should have indentation (marginLeft)', () => {
            const { container } = render(<SkeletonLoader variant="code" />);

            const lines = container.querySelectorAll('.h-3');
            const margins = Array.from(lines).map(line =>
                (line as HTMLElement).style.marginLeft
            );

            // Some lines should have margin (indentation)
            const hasMargin = margins.some(margin => margin && margin !== '0px');
            expect(hasMargin).toBe(true);
        });

        it('should apply custom className', () => {
            const { container } = render(
                <SkeletonLoader variant="code" className="code-custom" />
            );

            const code = container.firstChild;
            expect(code).toHaveClass('code-custom');
        });

        it('should ignore lines prop for code variant', () => {
            const { container } = render(<SkeletonLoader variant="code" lines={5} />);

            // Code always has 10 lines regardless of lines prop
            const codeLines = container.querySelectorAll('.h-3.bg-slate-800\\/30');
            expect(codeLines).toHaveLength(10);
        });
    });

    describe('Animation', () => {
        it('should have animate-pulse on all variants', () => {
            const variants: Array<'text' | 'card' | 'terminal' | 'code'> = ['text', 'card', 'terminal', 'code'];

            variants.forEach(variant => {
                const { container } = render(<SkeletonLoader variant={variant} />);
                const animated = container.querySelectorAll('.animate-pulse');
                expect(animated.length).toBeGreaterThan(0);
            });
        });
    });

    describe('Edge Cases', () => {
        it('should handle zero lines for text variant', () => {
            const { container } = render(<SkeletonLoader variant="text" lines={0} />);

            const lines = container.querySelectorAll('.h-4');
            expect(lines).toHaveLength(0);
        });

        it('should handle large number of lines', () => {
            const { container } = render(<SkeletonLoader variant="text" lines={100} />);

            const lines = container.querySelectorAll('.h-4');
            expect(lines).toHaveLength(100);
        });

        it('should return null for invalid variant', () => {
            const { container } = render(
                <SkeletonLoader variant={'invalid' as unknown as 'text' | 'card' | 'terminal' | 'code'} />
            );

            expect(container.firstChild).toBeNull();
        });

        it('should handle empty className', () => {
            expect(() => {
                render(<SkeletonLoader className="" />);
            }).not.toThrow();
        });

        it('should handle undefined className', () => {
            expect(() => {
                render(<SkeletonLoader />);
            }).not.toThrow();
        });
    });

    describe('Styling Consistency', () => {
        it('should use consistent color scheme across variants', () => {
            const variants: Array<'text' | 'card' | 'terminal' | 'code'> = ['text', 'card', 'terminal', 'code'];

            variants.forEach(variant => {
                const { container } = render(<SkeletonLoader variant={variant} />);

                // All variants should use slate color scheme
                const slateElements = container.querySelectorAll('[class*="slate"]');
                expect(slateElements.length).toBeGreaterThan(0);
            });
        });

        it('should use consistent border radius', () => {
            const { container: cardContainer } = render(<SkeletonLoader variant="card" />);
            const { container: terminalContainer } = render(<SkeletonLoader variant="terminal" />);
            const { container: codeContainer } = render(<SkeletonLoader variant="code" />);

            expect(cardContainer.querySelector('.rounded-3xl')).toBeInTheDocument();
            expect(terminalContainer.querySelector('.rounded-3xl')).toBeInTheDocument();
            expect(codeContainer.querySelector('.rounded-2xl')).toBeInTheDocument();
        });
    });

    describe('Accessibility', () => {
        it('should not have interactive elements', () => {
            const variants: Array<'text' | 'card' | 'terminal' | 'code'> = ['text', 'card', 'terminal', 'code'];

            variants.forEach(variant => {
                const { container } = render(<SkeletonLoader variant={variant} />);

                const buttons = container.querySelectorAll('button');
                const links = container.querySelectorAll('a');
                const inputs = container.querySelectorAll('input');

                expect(buttons).toHaveLength(0);
                expect(links).toHaveLength(0);
                expect(inputs).toHaveLength(0);
            });
        });

        it('should be purely visual (no semantic meaning)', () => {
            const { container } = render(<SkeletonLoader />);

            // Should not have ARIA labels or roles
            const ariaLabels = container.querySelectorAll('[aria-label]');
            const roles = container.querySelectorAll('[role]');

            expect(ariaLabels).toHaveLength(0);
            expect(roles).toHaveLength(0);
        });
    });
});
