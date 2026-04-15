/**
 * Tests for CopyButton component
 * 
 * Comprehensive test suite covering:
 * - Copy functionality with Clipboard API
 * - Fallback for older browsers
 * - Visual feedback states
 * - Size and variant props
 * - Error handling
 */

import { act, render, screen, fireEvent, waitFor } from '@testing-library/react';
import { CopyButton } from '../CopyButton';

describe('CopyButton', () => {
    const mockText = 'Text to copy';

    beforeEach(() => {
        // Mock clipboard API
        Object.assign(navigator, {
            clipboard: {
                writeText: jest.fn(() => Promise.resolve()),
            },
        });
    });

    afterEach(() => {
        jest.clearAllMocks();
        jest.useRealTimers();
    });

    describe('Basic Rendering', () => {
        it('should render with default label', () => {
            render(<CopyButton text={mockText} />);

            expect(screen.getByText('Copy')).toBeInTheDocument();
        });

        it('should render with custom label', () => {
            render(<CopyButton text={mockText} label="Copy Code" />);

            expect(screen.getByText('Copy Code')).toBeInTheDocument();
        });

        it('should render as a button element', () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            expect(button).toBeInTheDocument();
            expect(button.tagName).toBe('BUTTON');
        });

        it('should have correct title attribute', () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            expect(button).toHaveAttribute('title', 'Copy to clipboard');
        });
    });

    describe('Copy Functionality', () => {
        it('should copy text to clipboard when clicked', async () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(navigator.clipboard.writeText).toHaveBeenCalledWith(mockText);
            });
        });

        it('should show "Copied!" feedback after successful copy', async () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(screen.getByText('Copied!')).toBeInTheDocument();
            });
        });

        it('should disable button while showing copied state', async () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(button).toBeDisabled();
            });
        });

        it('should reset to initial state after 2 seconds', async () => {
            jest.useFakeTimers();
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(screen.getByText('Copied!')).toBeInTheDocument();
            });

            // Fast-forward time
            act(() => {
                jest.advanceTimersByTime(2000);
            });

            await waitFor(() => {
                expect(screen.getByText('Copy')).toBeInTheDocument();
                expect(button).not.toBeDisabled();
            });

            jest.useRealTimers();
        });
    });

    describe('Fallback for Older Browsers', () => {
        beforeEach(() => {
            // Remove clipboard API to test fallback
            Object.assign(navigator, {
                clipboard: undefined,
            });
            // Mock execCommand
            (document as typeof document & { execCommand?: jest.Mock }).execCommand = jest.fn().mockReturnValue(true);
        });

        afterEach(() => {
            delete (document as typeof document & { execCommand?: jest.Mock }).execCommand;
        });

        it('should use execCommand fallback when clipboard API is unavailable', async () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect((document as typeof document & { execCommand?: jest.Mock }).execCommand).toHaveBeenCalledWith('copy');
                expect(screen.getByText('Copied!')).toBeInTheDocument();
            });
        });

        it('should create and remove textarea for fallback', async () => {
            const appendChildSpy = jest.spyOn(document.body, 'appendChild');
            const removeChildSpy = jest.spyOn(document.body, 'removeChild');

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(appendChildSpy).toHaveBeenCalled();
                expect(removeChildSpy).toHaveBeenCalled();
            });

            appendChildSpy.mockRestore();
            removeChildSpy.mockRestore();
        });
    });

    describe('Error Handling', () => {
        it('should show error state when copy fails', async () => {
            Object.assign(navigator, {
                clipboard: {
                    writeText: jest.fn(() => Promise.reject(new Error('Copy failed'))),
                },
            });

            const consoleErrorSpy = jest.spyOn(console, 'error').mockImplementation();

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(screen.getByText('Failed')).toBeInTheDocument();
            });

            consoleErrorSpy.mockRestore();
        });

        it('should disable button during error state', async () => {
            Object.assign(navigator, {
                clipboard: {
                    writeText: jest.fn(() => Promise.reject(new Error('Copy failed'))),
                },
            });

            jest.spyOn(console, 'error').mockImplementation();

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(button).toBeDisabled();
            });
        });

        it('should reset error state after 2 seconds', async () => {
            jest.useFakeTimers();
            Object.assign(navigator, {
                clipboard: {
                    writeText: jest.fn(() => Promise.reject(new Error('Copy failed'))),
                },
            });

            jest.spyOn(console, 'error').mockImplementation();

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(screen.getByText('Failed')).toBeInTheDocument();
            });

            jest.advanceTimersByTime(2000);

            await waitFor(() => {
                expect(screen.getByText('Copy')).toBeInTheDocument();
                expect(button).not.toBeDisabled();
            });
        });

        it('should log error to console', async () => {
            const error = new Error('Copy failed');
            Object.assign(navigator, {
                clipboard: {
                    writeText: jest.fn(() => Promise.reject(error)),
                },
            });

            const consoleErrorSpy = jest.spyOn(console, 'error').mockImplementation();

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(consoleErrorSpy).toHaveBeenCalledWith('Failed to copy:', error);
            });

            consoleErrorSpy.mockRestore();
        });
    });

    describe('Size Variants', () => {
        it('should render small size', () => {
            render(<CopyButton text={mockText} size="sm" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('px-3', 'py-1', 'text-[11px]');
        });

        it('should render medium size', () => {
            render(<CopyButton text={mockText} size="md" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('px-4', 'py-2', 'text-xs');
        });

        it('should render large size', () => {
            render(<CopyButton text={mockText} size="lg" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('px-5', 'py-2.5', 'text-sm');
        });

        it('should default to small size', () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('px-3', 'py-1', 'text-[11px]');
        });
    });

    describe('Style Variants', () => {
        it('should render default variant', () => {
            render(<CopyButton text={mockText} variant="default" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('border-slate-700', 'bg-slate-900', 'text-slate-200');
        });

        it('should render ghost variant', () => {
            render(<CopyButton text={mockText} variant="ghost" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('text-slate-400');
        });

        it('should render outline variant', () => {
            render(<CopyButton text={mockText} variant="outline" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('border-slate-600', 'bg-transparent', 'text-slate-300');
        });

        it('should default to default variant', () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('border-slate-700', 'bg-slate-900', 'text-slate-200');
        });
    });

    describe('Custom Styling', () => {
        it('should apply custom className', () => {
            render(<CopyButton text={mockText} className="custom-class" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('custom-class');
        });

        it('should merge custom className with default classes', () => {
            render(<CopyButton text={mockText} className="my-custom-class" />);

            const button = screen.getByRole('button');
            expect(button).toHaveClass('my-custom-class');
            expect(button).toHaveClass('inline-flex');
            expect(button).toHaveClass('rounded-full');
        });
    });

    describe('Icons', () => {
        it('should show copy icon in default state', () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            const svg = button.querySelector('svg');
            expect(svg).toBeInTheDocument();
        });

        it('should show checkmark icon in copied state', async () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                const svg = button.querySelector('svg');
                const path = svg?.querySelector('path');
                expect(path).toHaveAttribute('d', 'M5 13l4 4L19 7');
            });
        });

        it('should show X icon in error state', async () => {
            Object.assign(navigator, {
                clipboard: {
                    writeText: jest.fn(() => Promise.reject(new Error('Failed'))),
                },
            });

            jest.spyOn(console, 'error').mockImplementation();

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                const svg = button.querySelector('svg');
                const path = svg?.querySelector('path');
                expect(path).toHaveAttribute('d', 'M6 18L18 6M6 6l12 12');
            });
        });
    });

    describe('Accessibility', () => {
        it('should have button role', () => {
            render(<CopyButton text={mockText} />);

            expect(screen.getByRole('button')).toBeInTheDocument();
        });

        it('should have type="button"', () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            expect(button).toHaveAttribute('type', 'button');
        });

        it('should update title attribute based on state', async () => {
            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            expect(button).toHaveAttribute('title', 'Copy to clipboard');

            fireEvent.click(button);

            await waitFor(() => {
                expect(button).toHaveAttribute('title', 'Copied!');
            });
        });

        it('should show error title in error state', async () => {
            Object.assign(navigator, {
                clipboard: {
                    writeText: jest.fn(() => Promise.reject(new Error('Failed'))),
                },
            });

            jest.spyOn(console, 'error').mockImplementation();

            render(<CopyButton text={mockText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(button).toHaveAttribute('title', 'Failed to copy');
            });
        });
    });

    describe('Edge Cases', () => {
        it('should handle empty text', async () => {
            render(<CopyButton text="" />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(navigator.clipboard.writeText).toHaveBeenCalledWith('');
            });
        });

        it('should handle very long text', async () => {
            const longText = 'a'.repeat(10000);
            render(<CopyButton text={longText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(navigator.clipboard.writeText).toHaveBeenCalledWith(longText);
            });
        });

        it('should handle special characters', async () => {
            const specialText = 'Text with\nnewlines\tand\ttabs\rand "quotes"';
            render(<CopyButton text={specialText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(navigator.clipboard.writeText).toHaveBeenCalledWith(specialText);
            });
        });

        it('should handle unicode characters', async () => {
            const unicodeText = '✓ Success 🚀 Rocket → Arrow';
            render(<CopyButton text={unicodeText} />);

            const button = screen.getByRole('button');
            fireEvent.click(button);

            await waitFor(() => {
                expect(navigator.clipboard.writeText).toHaveBeenCalledWith(unicodeText);
            });
        });
    });
});
