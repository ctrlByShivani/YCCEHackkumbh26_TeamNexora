import React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { cn } from '../../lib/cn';

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 rounded-2xl font-semibold transition-transform duration-150 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 min-h-11 px-5 py-2.5 text-sm cursor-pointer',
  {
    variants: {
      variant: {
        primary:
          'bg-[#B43E16] text-[#FFFCF5] hover:bg-[#9C3512] shadow-sm border border-[#9C3512]',
        accent:
          'bg-[#F36B32] text-[#302218] hover:bg-[#E45C24] border border-[#D4511B]',
        secondary:
          'bg-[#FFFCF5] text-[#302218] border border-[#DED7C9] hover:border-[#302218] hover:bg-[#EFE9DA]',
        forest:
          'bg-[#19794B] text-[#FFFCF5] hover:bg-[#14633D] border border-[#14633D]',
        ghost:
          'bg-transparent text-[#302218] hover:bg-[#EAE3D4]',
        danger:
          'bg-[#9E2A2B] text-[#FFFCF5] hover:bg-[#7F2021]',
      },
    },
    defaultVariants: {
      variant: 'primary',
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, type = 'button', ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant }), className)}
      {...props}
    />
  ),
);
Button.displayName = 'Button';
